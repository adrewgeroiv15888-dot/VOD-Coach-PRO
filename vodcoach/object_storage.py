"""Private, single-server R2 storage. SQLite reservations survive uncertain PUTs."""

import hashlib
import os
import re
import threading
import time
from collections import deque
from contextlib import closing
from datetime import UTC, datetime

from fastapi import HTTPException

GIB = 1 << 30


class Budget:
    def __init__(self):
        self.lock = threading.Lock()
        self.events = deque()

    def traffic(self, uid, size):
        self.charge(uid, size, operation=False)

    def charge(self, uid, size=0, operation=True):
        with self.lock:
            now = time.monotonic()
            while self.events and self.events[0][0] <= now - 60:
                self.events.popleft()
            own = [e for e in self.events if e[1] == uid]
            if (
                sum(e[3] for e in own) + operation > 60
                or sum(e[3] for e in self.events) + operation > 300
                or sum(e[2] for e in own) + size > 2 * GIB
                or sum(e[2] for e in self.events) + size > 8 * GIB
            ):
                raise HTTPException(429, "Превышен минутный лимит операций или трафика")
            self.events.append((now, uid, size, operation))


def client():
    import boto3
    from botocore.config import Config

    account = os.environ["ZEQUANT_R2_ACCOUNT_ID"]
    if not re.fullmatch("[a-f0-9]{32}", account):
        raise ValueError
    key, secret = (
        os.environ["ZEQUANT_R2_ACCESS_KEY_ID"],
        os.environ["ZEQUANT_R2_SECRET_ACCESS_KEY"],
    )
    if not key or not secret:
        raise ValueError
    return boto3.client(
        "s3",
        endpoint_url=f"https://{account}.r2.cloudflarestorage.com",
        aws_access_key_id=key,
        aws_secret_access_key=secret,
        region_name="auto",
        config=Config(
            signature_version="s3v4",
            retries={"total_max_attempts": 1},
            connect_timeout=4,
            read_timeout=30,
            request_checksum_calculation="when_required",
            s3={"addressing_style": "path"},
        ),
    )


def utc_month():
    return datetime.now(UTC).strftime("%Y-%m")


def positive(name, default):
    value = int(os.getenv("ZEQUANT_" + name, str(default)))
    if not 0 < value <= 2**63 - 1:
        raise ValueError(f"Invalid ZEQUANT_{name}")
    return value


class R2:
    bucket = "zequant-private"

    def __init__(self, connect, quota, total, budget):
        self.connect, self.quota, self.total, self.budget = (
            connect,
            quota,
            total,
            budget,
        )
        self.monthly = {
            k: positive("R2_MONTHLY_" + k, n)
            for k, n in {"A": 100_000, "B": 1_000_000, "OTHER": 10_000}.items()
        }
        self.s3 = None
        self.lock = threading.RLock()
        with connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS r2_calls(
                month TEXT, category TEXT, used INTEGER NOT NULL,
                PRIMARY KEY(month,category))""")
            db.execute("""CREATE TABLE IF NOT EXISTS objects(
            owner TEXT, kind TEXT, id TEXT, bytes INTEGER, uploaded REAL, ready INTEGER,
            PRIMARY KEY(owner,kind,id))""")

    def remaining(self, db):
        month = utc_month()
        used = dict(
            db.execute("SELECT category,used FROM r2_calls WHERE month=?", (month,))
        )
        return {
            "month": month,
            **{k: max(0, n - used.get(k, 0)) for k, n in self.monthly.items()},
        }

    def reserve(self, db, uid, method):
        self.budget.charge(uid)
        category = {"list_objects_v2": "A", "put_object": "A", "get_object": "B"}.get(
            method, "OTHER"
        )
        month = utc_month()
        result = db.execute(
            """INSERT INTO r2_calls VALUES(?,?,1)
            ON CONFLICT(month,category) DO UPDATE SET used=used+1 WHERE used<?""",
            (month, category, self.monthly[category]),
        )
        if not result.rowcount:
            raise HTTPException(
                429, f"Исчерпан общий лимит R2 {category} за {month} UTC"
            )

    def call(self, uid, method, **kw):
        with self.connect() as db:
            self.reserve(db, uid, method)
        return self._invoke(method, **kw)

    def _invoke(self, method, **kw):
        try:
            if self.s3 is None:
                self.s3 = client()
            return getattr(self.s3, method)(Bucket=self.bucket, **kw)
        except Exception:  # noqa: BLE001 - never expose SDK details
            raise HTTPException(503, "R2 unavailable") from None

    def status(self, uid):
        with self.lock, self.connect() as db:
            # Dedicated bucket. Refuse drift or incomplete inventory before writes.
            expected = {
                f"{owner}/{kind}/{key}": size
                for owner, kind, key, size in db.execute(
                    "SELECT owner,kind,id,bytes FROM objects WHERE ready=1"
                )
            }
            params = {}
            while True:
                result = self.call(uid, "list_objects_v2", **params)
                entries = result.get("Contents", [])
                if result.get("KeyCount") != len(entries):
                    raise HTTPException(503, "Incomplete R2 inventory")
                for entry in entries:
                    if expected.pop(entry.get("Key"), -1) != entry.get("Size"):
                        raise HTTPException(503, "R2 requires reconciliation")
                if not result.get("IsTruncated"):
                    break
                token = result.get("NextContinuationToken")
                if not token:
                    raise HTTPException(503, "Incomplete R2 inventory")
                params["ContinuationToken"] = token
            if expected:
                raise HTTPException(503, "R2 requires reconciliation")
            rows = db.execute(
                "SELECT id,bytes,uploaded,kind,ready FROM objects WHERE owner=?", (uid,)
            ).fetchall()
            return {
                "files": [dict(r) for r in rows if r["ready"] and r["kind"] == "dem"],
                "reports": [
                    dict(r) for r in rows if r["ready"] and r["kind"] == "report"
                ],
                "used": sum(r["bytes"] for r in rows),
                "global_used": db.execute(
                    "SELECT coalesce(sum(bytes),0) FROM objects"
                ).fetchone()[0],
            }

    def lookup(self, uid, kind, key):
        with self.connect() as db:
            row = db.execute(
                "SELECT bytes FROM objects WHERE owner=? AND kind=? AND id=? AND ready=1",
                (uid, kind, key),
            ).fetchone()
        if not row:
            raise HTTPException(404, "Unknown object")
        return row[0]

    def put(self, uid, kind, key, stream, size):
        with self.lock:
            info = self.status(uid)
            with self.connect() as db:
                row = db.execute(
                    "SELECT ready,bytes FROM objects WHERE owner=? AND kind=? AND id=?",
                    (uid, kind, key),
                ).fetchone()
                if row:
                    if not row[0] or row[1] != size:
                        raise HTTPException(503, "Pending reconciliation")
                    return
                if (
                    info["used"] + size > self.quota
                    or info["global_used"] + size > self.total
                ):
                    raise HTTPException(429, "Storage quota exceeded")
                # Commit the call and byte reservations together before PUT.
                self.reserve(db, uid, "put_object")
                db.execute(
                    "INSERT INTO objects VALUES(?,?,?,?,?,0)",
                    (uid, kind, key, size, time.time()),
                )
            self._invoke(
                "put_object",
                Key=f"{uid}/{kind}/{key}",
                Body=stream,
                ContentLength=size,
                Metadata={"sha256": key},
                IfNoneMatch="*",
            )
            with self.connect() as db:
                db.execute(
                    "UPDATE objects SET ready=1 WHERE owner=? AND kind=? AND id=?",
                    (uid, kind, key),
                )

    def download(self, uid, kind, key, out):
        with self.lock:
            size = self.lookup(uid, kind, key)
            self.budget.charge(uid, size)
            response = self.call(uid, "get_object", Key=f"{uid}/{kind}/{key}")
            try:
                with closing(response["Body"]) as body:
                    if (
                        response["ContentLength"] != size
                        or response["Metadata"]["sha256"] != key
                    ):
                        raise ValueError
                    digest = hashlib.sha256()
                    while chunk := body.read(1024 * 1024):
                        size -= len(chunk)
                        if size < 0:
                            raise ValueError
                        digest.update(chunk)
                        out.write(chunk)
                    if size or digest.hexdigest() != key:
                        raise ValueError
            except Exception:  # noqa: BLE001 - never expose SDK details
                raise HTTPException(503, "R2 verification failed") from None

    def delete(self, uid, key):
        with self.lock:
            self.lookup(uid, "dem", key)
            self.call(uid, "delete_object", Key=f"{uid}/dem/{key}")
            with self.connect() as db:
                db.execute(
                    "DELETE FROM objects WHERE owner=? AND kind='dem' AND id=?",
                    (uid, key),
                )
