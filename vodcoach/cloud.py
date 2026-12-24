"""Opt-in single-instance account and analysis service. Never mounted by desktop."""
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import time
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from .jobs import JobBusy, JobManager
from .models import Role
from .store import Store


class Credentials(BaseModel):
    username: str = Field(pattern=r"^[a-zA-Z0-9._-]{3,48}$")
    password: str = Field(min_length=12, max_length=256)


class Profile(BaseModel):
    display_name: str = Field(max_length=60)
    role: Role = Role.AUTO
    speed: float = Field(default=1, ge=.5, le=8)


class Task(BaseModel):
    demo: str = Field(pattern="^[a-f0-9]{64}$")
    player: str | None = Field(default=None, pattern=r"^[0-9]{1,20}$")
    role: Role = Role.AUTO
    team: bool = False


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def derive(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=32768, r=8, p=1, maxmem=67108864)


def create_cloud(root=None):
    base = Path(root or os.environ.get("VOD_CLOUD_DATA", Path.home()/".vod-cloud"))
    base.mkdir(exist_ok=True, parents=True, mode=0o700)
    workers = {}
    lock = threading.RLock()

    @contextmanager
    def connect():
        db = sqlite3.connect(base/"accounts.sqlite", timeout=15)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, name TEXT UNIQUE, salt BLOB,
          verifier BLOB, profile TEXT DEFAULT '{}');
        CREATE TABLE IF NOT EXISTS sessions(hash TEXT PRIMARY KEY, owner TEXT, expires REAL);
        CREATE TABLE IF NOT EXISTS tasks(owner TEXT, key TEXT, payload TEXT, job TEXT UNIQUE,
          created REAL, PRIMARY KEY(owner,key));
        """)

    @asynccontextmanager
    async def lifespan(app):
        yield
        for worker in workers.values():
            worker.shutdown()
            worker.store.close()

    app = FastAPI(lifespan=lifespan)

    def manager(uid):
        with lock:
            if uid not in workers:
                home = base/uid
                home.mkdir(exist_ok=True)
                workers[uid] = JobManager(Store(home/"history.db"), {"home": home, "data": home})
            return workers[uid]

    def account(auth: Annotated[HTTPAuthorizationCredentials, Depends(HTTPBearer())]):
        with connect() as db:
            row = db.execute("SELECT owner FROM sessions WHERE hash=? AND expires>?",
                             (digest(auth.credentials), time.time())).fetchone()
        if not row:
            raise HTTPException(401, "Session expired")
        return row[0]

    User = Annotated[str, Depends(account)]

    @app.post("/accounts", status_code=201)
    def register(body: Credentials):
        uid, salt = secrets.token_hex(16), secrets.token_bytes(16)
        try:
            with connect() as db:
                db.execute("INSERT INTO users(id,name,salt,verifier) VALUES(?,?,?,?)",
                           (uid, body.username.lower(), salt, derive(body.password, salt)))
        except sqlite3.IntegrityError:
            raise HTTPException(409, "Name taken")
        return {"id": uid}

    @app.post("/sessions")
    def login(body: Credentials):
        with connect() as db:
            row = db.execute("SELECT * FROM users WHERE name=?", (body.username.lower(),)).fetchone()
            proof = derive(body.password, row["salt"] if row else secrets.token_bytes(16))
            if not row or not hmac.compare_digest(proof, row["verifier"]):
                raise HTTPException(401, "Invalid login")
            token = secrets.token_urlsafe(32)
            db.execute("DELETE FROM sessions WHERE expires<=?", (time.time(),))
            db.execute("INSERT INTO sessions VALUES(?,?,?)", (digest(token), row["id"], time.time()+86400))
        return {"token": token}

    @app.delete("/sessions/current")
    def logout(uid: User, auth: Annotated[HTTPAuthorizationCredentials, Depends(HTTPBearer())]):
        with connect() as db:
            db.execute("DELETE FROM sessions WHERE hash=? AND owner=?", (digest(auth.credentials), uid))
        return {"ok": True}

    @app.put("/profile")
    def save_profile(uid: User, body: Profile):
        with connect() as db:
            db.execute("UPDATE users SET profile=? WHERE id=?", (body.model_dump_json(), uid))
        return body

    @app.get("/profile")
    def profile(uid: User):
        with connect() as db:
            return json.loads(db.execute("SELECT profile FROM users WHERE id=?", (uid,)).fetchone()[0])

    @app.post("/demos")
    async def upload(uid: User, request: Request):
        folder = base/uid/"demos"
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder/secrets.token_hex(16)
        size, fingerprint = 0, hashlib.sha256()
        try:
            with tmp.open("xb") as out:
                async for part in request.stream():
                    size += len(part)
                    if size > 2**30:
                        raise HTTPException(413, "Maximum 1 GiB")
                    fingerprint.update(part)
                    out.write(part)
            with tmp.open("rb") as stream:
                if stream.read(8) != b"PBDEMS2\0":
                    raise HTTPException(422, "Expected uncompressed CS2 DEM")
            key = fingerprint.hexdigest()
            target = folder/(key+".dem")
            if not target.exists():
                tmp.replace(target)
            return {"demo": key, "bytes": size}
        finally:
            tmp.unlink(missing_ok=True)

    def launch(uid, body, key):
        path = base/uid/"demos"/(body.demo+".dem")
        if not path.is_file():
            raise HTTPException(404, "Upload demo first")
        payload = body.model_dump_json()
        with lock, connect() as db:
            prior = db.execute("SELECT payload,job FROM tasks WHERE owner=? AND key=?", (uid,key)).fetchone()
            if prior:
                if prior[0] != payload:
                    raise HTTPException(409, "Different request for this key")
                return {"job_id": prior[1]}
            try:
                job = manager(uid).submit("analyze" if body.player else "scan", {
                    "path": str(path), "role": body.role.value, "steamid": body.player, "team": body.team})
            except JobBusy as exc:
                raise HTTPException(409, "Worker busy") from exc
            db.execute("INSERT INTO tasks VALUES(?,?,?,?,?)", (uid,key,payload,job.id,time.time()))
        return {"job_id": job.id}

    Key = Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)]

    @app.post("/jobs")
    def submit(uid: User, body: Task, key: Key):
        return launch(uid, body, key)

    def owned(uid, job):
        with connect() as db:
            row = db.execute("SELECT payload FROM tasks WHERE owner=? AND job=?", (uid,job)).fetchone()
        if not row:
            raise HTTPException(404, "Unknown job")
        return Task.model_validate_json(row[0])

    @app.get("/jobs/{job}")
    def status(uid: User, job: str):
        owned(uid, job)
        state = manager(uid).get(job)
        if not state:
            return {"status": "expired", "can_retry": True}
        state.pop("path", None)
        if state["kind"] == "analyze":
            result = state.pop("result", None)
            state["match_id"] = result and result["match_id"]
        return state

    @app.delete("/jobs/{job}")
    def cancel(uid: User, job: str):
        owned(uid, job)
        return {"cancelled": manager(uid).cancel(job)}

    @app.post("/jobs/{job}/retry")
    def retry(uid: User, job: str, key: Key):
        if not status(uid,job)["can_retry"]:
            raise HTTPException(409, "Job not retryable")
        return launch(uid, owned(uid,job), key)

    @app.get("/history")
    def history(uid: User):
        return [{k: v for k,v in row.items() if k != "source_path"} for row in manager(uid).store.list_analyses()]

    @app.get("/history/{match}/{player}")
    def report(uid: User, match: str, player: str):
        data = manager(uid).store.get(match, player)
        if not data:
            raise HTTPException(404, "Missing report")
        return data

    return app
