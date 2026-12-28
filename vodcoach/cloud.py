"""Opt-in single-instance account and analysis service. Never mounted by desktop."""

import asyncio
import atexit
import errno
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import tempfile
import threading
import time
from contextlib import asynccontextmanager, contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from . import billing, llm
from .ai_cache import AICache
from .demo_files import DemoSizeLimitError, check_input, require_disk
from .jobs import JobBusy, JobManager
from .models import Role
from .object_storage import GIB, R2, Budget, positive
from .store import Store


class ServerJobs(JobManager):
    def _run(self, job):
        try:
            if not self.claim(job.id):
                raise RuntimeError("Reservation no longer active")
        except sqlite3.Error:
            self._finish(
                job,
                (
                    "error",
                    "Не удалось подтвердить резерв задания. Проверьте диск и повторите.",
                    "",
                ),
                None,
            )
            return
        super()._run(job)


class Credentials(BaseModel):
    username: str = Field(pattern=r"^[a-zA-Z0-9._-]{3,48}$")
    password: str = Field(min_length=12, max_length=256)


class Profile(BaseModel):
    display_name: str = Field(max_length=60)
    role: Role = Role.AUTO
    speed: float = Field(default=1, ge=0.5, le=8)


class Team(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    members: list[str] = Field(max_length=32)


class Task(BaseModel):
    demo: str = Field(pattern="^[a-f0-9]{64}$")
    player: str | None = Field(default=None, pattern=r"^[0-9]{1,20}$")
    role: Role = Role.AUTO
    team: bool = False


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def derive(password, salt):
    return hashlib.scrypt(
        password.encode(), salt=salt, n=32768, r=8, p=1, maxmem=67108864
    )


def create_cloud(root=None):
    base = Path(root or os.environ.get("VOD_CLOUD_DATA", Path.home() / ".vod-cloud"))
    base.mkdir(exist_ok=True, parents=True, mode=0o700)
    workers = {}
    concurrency = positive("JOB_SLOTS", 2)
    scan_limit = positive("SCANS_30D", 30)
    global_limits = {
        "scan": positive("GLOBAL_SCANS_30D", 1000),
        "analyze": positive("GLOBAL_ANALYSES_30D", 300),
    }

    @lru_cache(maxsize=16)
    def coach_cache(uid):
        return AICache(base / uid / "coach.db")

    lock = threading.RLock()

    @contextmanager
    def connect():
        db = sqlite3.connect(base / "accounts.sqlite", timeout=15)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS teams(owner TEXT PRIMARY KEY, name TEXT);
        CREATE TABLE IF NOT EXISTS members(owner TEXT, member TEXT, PRIMARY KEY(owner, member));
        CREATE TABLE IF NOT EXISTS shares(owner TEXT, match TEXT, player TEXT, payload TEXT,
           PRIMARY KEY(owner,match,player));
        CREATE TABLE IF NOT EXISTS billing_events(event TEXT PRIMARY KEY, received REAL);
        CREATE TABLE IF NOT EXISTS billing(owner TEXT PRIMARY KEY, customer TEXT UNIQUE,
          tier TEXT DEFAULT 'free',status TEXT DEFAULT 'none',ending INTEGER DEFAULT 0,updated REAL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS usage(owner TEXT,created REAL,input INTEGER,output INTEGER,cost REAL);
        CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, name TEXT UNIQUE, salt BLOB,
          verifier BLOB, profile TEXT DEFAULT '{}');
        CREATE TABLE IF NOT EXISTS sessions(hash TEXT PRIMARY KEY, owner TEXT, expires REAL);
        CREATE TABLE IF NOT EXISTS completed_jobs(owner TEXT, job TEXT, state TEXT NOT NULL,
          elapsed REAL NOT NULL, PRIMARY KEY(owner,job));
        CREATE TABLE IF NOT EXISTS tasks(owner TEXT, key TEXT, payload TEXT, job TEXT UNIQUE,
          created REAL, PRIMARY KEY(owner,key));
        """)

        if "phase" not in {
            row["name"] for row in db.execute("PRAGMA table_info(tasks)")
        }:
            db.execute(
                "ALTER TABLE tasks ADD COLUMN phase TEXT NOT NULL DEFAULT 'legacy'"
            )

    def claim(job_id):
        with connect() as db:
            return (
                db.execute(
                    "UPDATE tasks SET phase='running' WHERE job=? AND phase='reserved'",
                    (job_id,),
                ).rowcount
                == 1
            )

    @asynccontextmanager
    async def lifespan(app):
        # Recovery must never mistake another live instance for a crashed one.
        guard = sqlite3.connect(base / "jobs.lock.sqlite", timeout=0)
        try:
            guard.execute("BEGIN EXCLUSIVE")
            with connect() as db:
                db.execute("""UPDATE tasks SET phase='interrupted'
                    WHERE phase IN ('reserved','running','legacy')
                    AND NOT EXISTS (SELECT 1 FROM completed_jobs c
                    WHERE c.job=tasks.job AND c.owner=tasks.owner)""")
            for folder in ("demos", "r2-cache"):
                for part in base.glob(f"*/{folder}/.upload-*.part"):
                    if (
                        re.fullmatch(r"[a-f0-9]{32}", part.parent.parent.name)
                        and re.fullmatch(r"\.upload-[a-f0-9]{32}\.part", part.name)
                        and not part.is_symlink()
                        and part.resolve().is_relative_to(base.resolve())
                    ):
                        part.unlink(missing_ok=True)
            yield
        finally:
            for worker in workers.values():
                worker.shutdown()
                atexit.unregister(worker.shutdown)
                worker.store.close()
            workers.clear()
            guard.close()

    app = FastAPI(lifespan=lifespan)

    @app.exception_handler(OSError)
    async def disk_error(request, exc):
        return JSONResponse(
            status_code=507 if exc.errno == errno.ENOSPC else 503,
            content={
                "detail": "Ошибка ввода-вывода. Проверьте свободное место и права доступа, затем повторите."
            },
        )

    @app.get("/", include_in_schema=False)
    def portal():
        return FileResponse(
            Path(__file__).with_name("account.html"),
            headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY"},
        )

    def public_state(state):
        state = dict(state)
        state.pop("path", None)
        if state["kind"] == "analyze":
            result = state.pop("result", None)
            state["match_id"] = result and result["match_id"]
        return state

    def completed(uid, state):
        with connect() as db:
            if not db.execute(
                "UPDATE tasks SET phase='finished' WHERE owner=? AND job=? AND phase IN ('running','reserved')",
                (uid, state["job_id"]),
            ).rowcount:
                return
            db.execute(
                "INSERT INTO completed_jobs VALUES(?,?,?,?)",
                (
                    uid,
                    state["job_id"],
                    json.dumps(public_state(state)),
                    state["elapsed_s"],
                ),
            )

    def manager(uid):
        with lock:
            if uid not in workers:
                home = base / uid
                home.mkdir(exist_ok=True)
                for other, worker in list(workers.items()):
                    if not worker.active_job():
                        atexit.unregister(worker.shutdown)
                        worker.store.close()
                        del workers[other]
                workers[uid] = ServerJobs(
                    Store(home / "history.db"),
                    {"home": home, "data": home},
                    on_finished=lambda state: completed(uid, state),
                )
                workers[uid].claim = claim
            return workers[uid]

    def account(auth: Annotated[HTTPAuthorizationCredentials, Depends(HTTPBearer())]):
        with connect() as db:
            row = db.execute(
                "SELECT owner FROM sessions WHERE hash=? AND expires>?",
                (digest(auth.credentials), time.time()),
            ).fetchone()
        if not row:
            raise HTTPException(401, "Session expired")
        return row[0]

    User = Annotated[str, Depends(account)]

    @app.post("/accounts", status_code=201)
    def register(body: Credentials):
        uid, salt = secrets.token_hex(16), secrets.token_bytes(16)
        try:
            with connect() as db:
                db.execute(
                    "INSERT INTO users(id,name,salt,verifier) VALUES(?,?,?,?)",
                    (uid, body.username.lower(), salt, derive(body.password, salt)),
                )
        except sqlite3.IntegrityError:
            raise HTTPException(409, "Name taken")
        return {"id": uid}

    @app.post("/sessions")
    def login(body: Credentials):
        with connect() as db:
            row = db.execute(
                "SELECT * FROM users WHERE name=?", (body.username.lower(),)
            ).fetchone()
            proof = derive(
                body.password, row["salt"] if row else secrets.token_bytes(16)
            )
            if not row or not hmac.compare_digest(proof, row["verifier"]):
                raise HTTPException(401, "Invalid login")
            token = secrets.token_urlsafe(32)
            db.execute("DELETE FROM sessions WHERE expires<=?", (time.time(),))
            db.execute(
                "INSERT INTO sessions VALUES(?,?,?)",
                (digest(token), row["id"], time.time() + 86400),
            )
        return {"token": token}

    @app.delete("/sessions/current")
    def logout(
        uid: User, auth: Annotated[HTTPAuthorizationCredentials, Depends(HTTPBearer())]
    ):
        with connect() as db:
            db.execute(
                "DELETE FROM sessions WHERE hash=? AND owner=?",
                (digest(auth.credentials), uid),
            )
        return {"ok": True}

    @app.put("/profile")
    def save_profile(uid: User, body: Profile):
        with connect() as db:
            db.execute(
                "UPDATE users SET profile=? WHERE id=?", (body.model_dump_json(), uid)
            )
        return body

    @app.get("/profile")
    def profile(uid: User):
        with connect() as db:
            return json.loads(
                db.execute("SELECT profile FROM users WHERE id=?", (uid,)).fetchone()[0]
            )

    mode = os.getenv("ZEQUANT_STORAGE", "local")
    quota = int(os.getenv("VOD_UPLOAD_QUOTA_BYTES", str(2 * GIB)))
    total = min(8 * GIB, int(os.getenv("ZEQUANT_GLOBAL_BYTES", str(8 * GIB))))
    if mode not in ("local", "r2") or min(quota, total) <= 0:
        raise ValueError("Invalid storage configuration")
    quota = min(quota, total)
    budget = Budget()
    remote = R2(connect, quota, total, budget) if mode == "r2" else None
    slots = threading.BoundedSemaphore(2)

    @contextmanager
    def transfer(uid):
        budget.charge(uid)
        if not slots.acquire(False):
            raise HTTPException(429, "Оба канала передачи заняты")
        try:
            yield
        finally:
            slots.release()

    def folder_for(uid):
        return base / uid / ("r2-cache" if remote else "demos")

    def local_total():
        return sum(p.stat().st_size for p in base.glob("*/demos/*.dem"))

    def uploaded(uid):
        items = []
        for path in (base / uid / "demos").glob("*.dem"):
            try:
                info = path.stat()
            except FileNotFoundError:
                continue
            items.append(
                {"id": path.stem, "bytes": info.st_size, "uploaded": info.st_mtime}
            )
        return sorted(items, key=lambda item: item["uploaded"], reverse=True)

    @app.get("/demos")
    def uploads(uid: User):
        budget.charge(uid)
        if remote:
            info = remote.status(uid)
        else:
            with lock:
                files = uploaded(uid)
                info = {
                    "files": files,
                    "used": sum(f["bytes"] for f in files),
                    "global_used": local_total(),
                }
        return dict(info, quota=quota, global_quota=total, backend=mode)

    class Download(StreamingResponse):
        async def __call__(self, scope, receive, send):
            try:
                await super().__call__(scope, receive, send)
            finally:
                self.stream.close()
                slots.release()

    def fetch_object(uid, kind, key):
        if len(key) != 64 or any(c not in "0123456789abcdef" for c in key):
            raise HTTPException(404, "Unknown object")
        budget.charge(uid)
        if not slots.acquire(False):
            raise HTTPException(429, "Оба канала передачи заняты")
        stream = None
        try:
            if remote:
                require_disk(base, remote.lookup(uid, kind, key))
                stream = tempfile.TemporaryFile(dir=base)  # noqa: SIM115 - ownership passes to Download
                remote.download(uid, kind, key, stream)
            else:
                path = folder_for(uid) / (key + ".dem")
                if kind != "dem" or not path.is_file():
                    raise HTTPException(404, "Unknown object")
                stream = path.open("rb")
                budget.charge(uid, path.stat().st_size)
                if hashlib.file_digest(stream, "sha256").hexdigest() != key:
                    raise HTTPException(503, "Invalid DEM")
            size = stream.seek(0, 2)
            stream.seek(0)
            ext = "json" if kind == "report" else "dem"
            response = Download(
                iter(lambda: stream.read(1024 * 1024), b""),
                media_type="application/octet-stream",
                headers={
                    "Content-Length": str(size),
                    "Content-Disposition": f'attachment; filename="{key}.{ext}"',
                    "Cache-Control": "no-store",
                },
            )
            response.stream = stream
            return response
        except BaseException:
            slots.release()
            if stream is not None:
                stream.close()
            raise

    @app.get("/demos/{demo}")
    def download_demo(uid: User, demo: str):
        return fetch_object(uid, "dem", demo)

    @app.get("/snapshots/{key}")
    def download_report(uid: User, key: str):
        return fetch_object(uid, "report", key)

    @app.post("/snapshots/{match}/{player}")
    def snapshot(uid: User, match: str, player: str):
        if not remote:
            raise HTTPException(404, "R2 disabled")
        with transfer(uid), tempfile.TemporaryFile(dir=base) as stream:
            require_disk(base)
            info = remote.status(uid)
            available = min(quota - info["used"], total - info["global_used"])
            data = report(uid, match, player)
            if any(
                str(w).startswith("Не удалось загрузить телеметрию")
                for w in data.get("warnings", [])
            ):
                raise HTTPException(409, "Telemetry unavailable")
            digest = hashlib.sha256()
            for chunk in json.JSONEncoder(ensure_ascii=False).iterencode(data):
                raw = chunk.encode()
                if stream.tell() + len(raw) > GIB:
                    raise HTTPException(413, "Maximum 1 GiB")
                if stream.tell() + len(raw) > available:
                    raise HTTPException(
                        429, "Недостаточно места в квоте аккаунта или сервера"
                    )
                if (stream.tell() + len(raw)) // 1048576 != stream.tell() // 1048576:
                    require_disk(base, len(raw))
                digest.update(raw)
                stream.write(raw)
            size = stream.tell()
            budget.charge(uid, size)
            stream.seek(0)
            remote.put(uid, "report", digest.hexdigest(), stream, size)
            return {"id": digest.hexdigest(), "bytes": size}

    @app.delete("/demos/{demo}")
    def delete_upload(uid: User, demo: str):
        if len(demo) != 64 or any(ch not in "0123456789abcdef" for ch in demo):
            raise HTTPException(404, "Unknown demo")
        budget.charge(uid)
        target = folder_for(uid) / (demo + ".dem")
        with lock:
            active = workers[uid].active_job() if uid in workers else None
            if active and active["path"] == str(target):
                raise HTTPException(409, "Этот файл сейчас обрабатывается")
            if remote:
                remote.delete(uid, demo)
            elif not target.is_file():
                raise HTTPException(404, "Unknown demo")
            target.unlink(missing_ok=True)
        return {"deleted": True}

    def commit_upload(uid, tmp, target, size):
        with lock:
            if remote:
                with tmp.open("rb") as stream:
                    remote.put(uid, "dem", target.stem, stream, size)
            elif target.exists():
                return
            elif (
                sum(f["bytes"] for f in uploaded(uid)) + size > quota
                or local_total() + size > total
            ):
                raise HTTPException(
                    429, "Недостаточно места в квоте аккаунта или сервера"
                )
            tmp.replace(target)

    @app.post("/demos")
    async def upload(uid: User, request: Request):
        with transfer(uid):
            try:
                return await asyncio.wait_for(receive_demo(uid, request), timeout=300)
            except TimeoutError:
                raise HTTPException(408, "Upload timeout") from None

    async def receive_demo(uid, request):
        folder = folder_for(uid)
        folder.mkdir(parents=True, exist_ok=True)
        require_disk(folder)
        tmp = folder / (".upload-" + secrets.token_hex(16) + ".part")
        info = await run_in_threadpool(uploads, uid)
        available = min(quota - info["used"], total - info["global_used"])
        header = bytearray()
        charged = 0
        size, fingerprint = 0, hashlib.sha256()
        created = False
        try:
            with tmp.open("xb") as out:
                created = True
                async for part in request.stream():
                    size += len(part)
                    if size > GIB:
                        raise HTTPException(413, "Maximum 1 GiB")
                    if size > charged:
                        increment = ((size - charged + 1048575) // 1048576) * 1048576
                        require_disk(folder, increment)
                        budget.traffic(uid, increment)
                        charged += increment
                    header.extend(part[: 8 - len(header)])
                    fingerprint.update(part)
                    if size <= available:
                        out.write(part)
            if header != b"PBDEMS2\0":
                raise HTTPException(422, "Expected uncompressed CS2 DEM")
            key = fingerprint.hexdigest()
            target = folder / (key + ".dem")
            if size > available:
                if not any(
                    f["id"] == key and f["bytes"] == size for f in info["files"]
                ):
                    raise HTTPException(
                        429, "Недостаточно места в квоте аккаунта или сервера"
                    )
                if remote:
                    remote.lookup(uid, "dem", key)
                elif not target.exists():
                    raise HTTPException(
                        429, "Недостаточно места в квоте аккаунта или сервера"
                    )
            else:
                await run_in_threadpool(commit_upload, uid, tmp, target, size)
            return {"demo": key, "bytes": size}
        finally:
            if created:
                tmp.unlink(missing_ok=True)

    def remaining_jobs(db, uid):
        counts = db.execute(
            """SELECT count(*) FILTER(WHERE owner=? AND player IS NULL),
            count(*) FILTER(WHERE player IS NULL),count(player),
            count(player) FILTER(WHERE owner=?) FROM
            (SELECT owner,json_extract(payload,'$.player') player FROM tasks WHERE phase!='rejected' AND created>=?)""",
            (uid, uid, time.time() - 30 * 86400),
        ).fetchone()
        return {
            "scans": max(0, scan_limit - counts[0]),
            "global_scan": max(0, global_limits["scan"] - counts[1]),
            "global_analyze": max(0, global_limits["analyze"] - counts[2]),
            "analyses_used": counts[3],
            "slots": concurrency - sum(bool(w.active_job()) for w in workers.values()),
        }

    @app.get("/limits")
    def remaining(uid: User):
        with lock, connect() as db:
            return {
                **remaining_jobs(db, uid),
                "r2": remote.remaining(db) if remote else None,
            }

    def reserve(uid, body, key, path, kind):
        payload = body.model_dump_json()
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute(
                "SELECT payload,job FROM tasks WHERE owner=? AND key=?", (uid, key)
            ).fetchone()
            if prior:
                if prior[0] != payload:
                    raise HTTPException(409, "Different request for this key")
                return prior[1], False
            if remote:
                remote.lookup(uid, "dem", body.demo)
            if not path.is_file():
                raise HTTPException(404, "Upload demo first")
            try:
                require_disk(base, check_input(path, GIB))
            except DemoSizeLimitError as exc:
                raise HTTPException(413, str(exc)) from exc
            limits = billing.subscription(db, uid, cached_only=True)
            if body.team and "team" not in limits["features"]:
                raise HTTPException(403, "Team subscription required")
            left = remaining_jobs(db, uid)
            if body.player and left["analyses_used"] >= limits["analyses"]:
                raise HTTPException(429, "Исчерпан лимит анализов аккаунта за 30 дней")
            if not body.player and not left["scans"]:
                raise HTTPException(
                    429, "Исчерпан лимит сканирований аккаунта за 30 дней"
                )
            if not left["global_" + kind]:
                action = "анализов" if body.player else "сканирований"
                raise HTTPException(429, f"Исчерпан общий лимит {action} за 30 дней")
            if not left["slots"]:
                raise HTTPException(
                    429, "Все места для заданий заняты. Повторите позже."
                )
            if uid in workers and workers[uid].active_job():
                raise HTTPException(409, "Worker busy")
            job_id = secrets.token_hex(16)
            db.execute(
                "INSERT INTO tasks(owner,key,payload,job,created,phase) VALUES(?,?,?,?,?,'reserved')",
                (uid, key, payload, job_id, time.time()),
            )
            return job_id, True

    def launch(uid, body, key):
        path = folder_for(uid) / (body.demo + ".dem")
        kind = "analyze" if body.player else "scan"
        with lock:
            try:
                job_id, fresh = reserve(uid, body, key, path, kind)
            except sqlite3.Error as exc:
                raise HTTPException(
                    503,
                    "Ошибка записи задания. Проверьте место на диске и повторите с тем же ключом.",
                ) from exc
            if fresh:
                try:
                    manager(uid).submit(
                        kind,
                        {
                            "_reserved_id": job_id,
                            "path": str(path),
                            "role": body.role.value,
                            "steamid": body.player,
                            "team": body.team,
                        },
                    )
                except (JobBusy, RuntimeError, OSError, sqlite3.Error) as exc:
                    # Only an unclaimed reservation can be released. A racing
                    # thread must win the SQLite claim before doing any work.
                    with connect() as db:
                        rejected = db.execute(
                            "UPDATE tasks SET phase='rejected' WHERE job=? AND phase='reserved'",
                            (job_id,),
                        ).rowcount
                    if rejected:
                        raise HTTPException(
                            503, "Задание не запущено. Проверьте ресурсы и повторите."
                        ) from exc
            return {"job_id": job_id}

    Key = Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)]

    @app.post("/jobs")
    def submit(uid: User, body: Task, key: Key):
        return launch(uid, body, key)

    def owned(uid, job):
        with connect() as db:
            row = db.execute(
                "SELECT payload FROM tasks WHERE owner=? AND job=?", (uid, job)
            ).fetchone()
        if not row:
            raise HTTPException(404, "Unknown job")
        return Task.model_validate_json(row[0])

    @app.get("/jobs/{job}")
    def status(uid: User, job: str):
        task = owned(uid, job)
        with lock:
            state = workers[uid].get(job) if uid in workers else None
        if state:
            return public_state(state)
        with connect() as db:
            saved = db.execute(
                "SELECT state FROM completed_jobs WHERE owner=? AND job=?", (uid, job)
            ).fetchone()
        if saved:
            return json.loads(saved["state"])
        with connect() as db:
            phase = db.execute(
                "SELECT phase FROM tasks WHERE owner=? AND job=?", (uid, job)
            ).fetchone()[0]
        rejected = phase == "rejected"
        return {
            "job_id": job,
            "kind": "analyze" if task.player else "scan",
            "status": "error" if rejected else "expired",
            "can_retry": True,
            "can_cancel": False,
            "stage": "Не запущено" if rejected else "Прервано",
            "error": "Не удалось запустить задание. Повторите вручную."
            if rejected
            else "Выполнение прервано или итог не записан. Проверьте историю перед повтором.",
        }

    @app.delete("/jobs/{job}")
    def cancel(uid: User, job: str):
        owned(uid, job)
        with lock:
            return {"cancelled": uid in workers and workers[uid].cancel(job)}

    @app.post("/jobs/{job}/retry")
    def retry(uid: User, job: str, key: Key):
        if not status(uid, job)["can_retry"]:
            raise HTTPException(409, "Job not retryable")
        return launch(uid, owned(uid, job), key)

    @contextmanager
    def read_history(uid):
        with lock:
            if uid in workers:
                yield workers[uid].store
                return
            path = base / uid / "history.db"
            if not path.is_file():
                yield None
                return
            store = Store(path)
            try:
                yield store
            finally:
                store.close()

    @app.get("/history")
    def history(uid: User):
        with read_history(uid) as store:
            return (
                [
                    {k: v for k, v in row.items() if k != "source_path"}
                    for row in store.list_analyses()
                ]
                if store
                else []
            )

    @app.get("/history/{match}/{player}")
    def read_report(uid: User, match: str, player: str):
        return JSONResponse(report(uid, match, player))

    def report(uid, match, player):
        with read_history(uid) as store:
            data = store.get(match, player) if store else None
        if not data:
            raise HTTPException(404, "Missing report")
        return data

    @app.post("/webhooks/stripe")
    async def stripe_notice(request: Request):
        raw = bytearray()
        async for part in request.stream():
            if len(raw) + len(part) > 1024 * 1024:
                raise HTTPException(413, "Webhook payload too large")
            raw.extend(part)
        notice = billing.sandbox_event(
            bytes(raw), request.headers.get("Stripe-Signature", "")
        )
        if notice:
            await run_in_threadpool(invalidate_subscription, *notice)
        return {"received": True}

    def invalidate_subscription(event_id, customer):
        # A late or duplicated notice cannot revert a more recent subscription.
        # The next entitlement check pulls current state from Stripe.
        with lock, connect() as db:
            db.execute(
                "DELETE FROM billing_events WHERE received < ?",
                (time.time() - 30 * 86400,),
            )
            if db.execute(
                "INSERT OR IGNORE INTO billing_events VALUES(?,?)",
                (event_id, time.time()),
            ).rowcount:
                db.execute("UPDATE billing SET updated=0 WHERE customer=?", (customer,))

    @app.get("/subscription")
    def subscription(uid: User, refresh: bool = False):
        with connect() as db:
            return billing.subscription(db, uid, refresh)

    @app.post("/billing/{tier}")
    def checkout(uid: User, tier: str, key: Key):
        with lock, connect() as db:
            return {"url": billing.checkout(db, uid, tier, digest(key))}

    @app.get("/team")
    def current_team(uid: User):
        # Keep revocation available even after a subscription expires.
        with connect() as db:
            team = db.execute("SELECT name FROM teams WHERE owner=?", (uid,)).fetchone()
            members = db.execute(
                """
                SELECT u.name FROM members m JOIN users u ON m.member=u.id
                WHERE m.owner=? ORDER BY u.name""",
                (uid,),
            ).fetchall()
            shares = db.execute(
                "SELECT match,player FROM shares WHERE owner=?", (uid,)
            ).fetchall()
        return {
            "name": team[0] if team else "",
            "members": [m[0] for m in members],
            "published": [{"match": r[0], "player": r[1]} for r in shares],
        }

    @app.put("/team")
    def update_team(uid: User, body: Team):
        if "team" not in subscription(uid)["features"]:
            raise HTTPException(403, "Team subscription required")
        with connect() as db:
            if not body.name.strip():
                raise HTTPException(422, "Team name required")
            members = set()
            for username in body.members:
                row = db.execute(
                    "SELECT id FROM users WHERE name=?", (username.lower(),)
                ).fetchone()
                if not row:
                    raise HTTPException(422, "Unknown team member")
                if row[0] != uid:
                    members.add(row[0])
            db.execute("INSERT OR REPLACE INTO teams VALUES(?,?)", (uid, body.name))
            db.execute("DELETE FROM members WHERE owner=?", (uid,))
            db.executemany(
                "INSERT INTO members VALUES(?,?)", [(uid, member) for member in members]
            )
        return body

    @app.put("/team/reports/{match}/{player}")
    def publish(uid: User, match: str, player: str):
        if "team" not in subscription(uid)["features"]:
            raise HTTPException(403, "Team subscription required")
        data = report(uid, match, player)
        snapshot = {
            name: data.get(name)
            for name in (
                "match_id",
                "player_name",
                "map_name",
                "role_used",
                "decisions",
            )
        }
        snapshot["statistics"] = {
            name: data["personal_stats"].get(name)
            for name in ("kd", "adr", "opening", "kills", "deaths", "by_side")
        }
        with connect() as db:
            if not db.execute("SELECT 1 FROM teams WHERE owner=?", (uid,)).fetchone():
                raise HTTPException(409, "Create team first")
            db.execute(
                "INSERT OR REPLACE INTO shares VALUES(?,?,?,?)",
                (uid, match, player, json.dumps(snapshot)),
            )
        return {"ok": True}

    @app.delete("/team/reports/{match}/{player}")
    def revoke(uid: User, match: str, player: str):
        with connect() as db:
            db.execute(
                "DELETE FROM shares WHERE owner=? AND match=? AND player=?",
                (uid, match, player),
            )
        return {"ok": True}

    @app.get("/team/reports")
    def shared(uid: User):
        with connect() as db:
            rows = db.execute(
                """SELECT s.owner,t.name,s.payload FROM shares s JOIN teams t ON t.owner=s.owner
                WHERE s.owner=? OR EXISTS (SELECT 1 FROM members m WHERE m.owner=s.owner AND m.member=?)""",
                (uid, uid),
            ).fetchall()
        allowed = {
            owner
            for owner in {r[0] for r in rows}
            if "team" in subscription(owner)["features"]
        }
        return [
            {"team": r[1], "report": json.loads(r[2])} for r in rows if r[0] in allowed
        ]

    def usage_bytes(home):
        total = 0
        for path in home.rglob("*"):
            try:
                if path.is_file():
                    total += path.stat().st_size
            except FileNotFoundError:
                continue  # transient worker files can vanish during the walk
        return total

    @app.get("/usage")
    def usage(uid: User):
        with connect() as db:
            counts = db.execute(
                """SELECT count(*) jobs,
              count(json_extract(payload,'$.player')) analyses, count(distinct json_extract(payload,'$.demo')) demos
              FROM tasks WHERE phase!='rejected' AND owner=? AND created>=?""",
                (uid, time.time() - 30 * 86400),
            ).fetchone()
            ai = db.execute(
                """SELECT count(*) requests, sum(input) input_tokens, sum(output) output_tokens,
              sum(cost) estimated_cost,count(cost) priced_requests FROM usage WHERE owner=? AND created>=?""",
                (uid, time.time() - 30 * 86400),
            ).fetchone()
            elapsed = db.execute(
                """
                SELECT coalesce(sum(c.elapsed),0) FROM tasks t JOIN completed_jobs c
                  ON t.owner=c.owner AND t.job=c.job WHERE t.owner=? AND t.created>=?
            """,
                (uid, time.time() - 30 * 86400),
            ).fetchone()[0]
        home = base / uid
        return {
            **dict(counts),
            "ai": dict(ai),
            "period_days": 30,
            "storage_bytes": usage_bytes(home),
            "processing_seconds": round(elapsed, 1),
        }

    @app.post("/coach/{match}/{player}")
    def coach(uid: User, match: str, player: str):
        policy = subscription(uid)
        if "ai" not in policy["features"]:
            raise HTTPException(403, "AI requires Pro or Team")
        secret = os.getenv("VOD_DEEPSEEK_KEY")
        if not secret:
            raise HTTPException(503, "DeepSeek not configured")
        data = report(uid, match, player)
        model = os.getenv("VOD_DEEPSEEK_MODEL", "deepseek-chat")
        data["structured_review"] = True
        identity = {
            "model": model,
            "match": match,
            "player": player,
            "role": data.get("role_used"),
            "version": data.get("analysis_version"),
            "prompt": 1,
            "decisions": data.get("decisions", [])[:24],
        }

        def compute():
            with connect() as db:
                count = db.execute(
                    "SELECT count(*) FROM usage WHERE owner=? AND created>=?",
                    (uid, time.time() - 30 * 86400),
                ).fetchone()[0]
                if count >= policy["ai"]:
                    raise HTTPException(429, "AI request budget exhausted")
                row = db.execute(
                    "INSERT INTO usage(owner,created) VALUES(?,?)", (uid, time.time())
                ).lastrowid
            llm.usage_data.set({})
            try:
                return llm.explain_demo(
                    data, model=model, api_key=secret, provider="deepseek"
                )
            except (RuntimeError, ValueError, OSError) as exc:
                raise HTTPException(502, "Unable to obtain validated review") from exc
            finally:
                tokens = llm.usage_data.get()
                a, b = tokens.get("prompt_tokens"), tokens.get("completion_tokens")
                with connect() as db:
                    db.execute(
                        "UPDATE usage SET input=?,output=?,cost=? WHERE rowid=?",
                        (a, b, billing.cost(a, b), row),
                    )

        result, cached = coach_cache(uid).get_or_compute("review", identity, compute)
        return {**result, "cache_hit": cached}

    return app
