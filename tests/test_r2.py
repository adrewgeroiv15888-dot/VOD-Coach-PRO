import gzip
import io
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from test_service import identity

from vodcoach import object_storage
from vodcoach.cloud import create_cloud
from vodcoach.store import Store

DEM = b"PBDEMS2\0x"


class Fake:
    down = False

    def __init__(self):
        self.data = {}

    def list_objects_v2(self, **kw):

        if self.down:
            raise OSError("private detail")
        return {
            "KeyCount": len(self.data),
            "Contents": [{"Key": k, "Size": len(v)} for k, v in self.data.items()],
        }

    def put_object(self, Key, Body, Metadata, ContentLength, **kw):
        data = Body.read()
        assert len(data) == ContentLength and Key.endswith(Metadata["sha256"])
        self.data[Key] = data

    def get_object(self, Key, **kw):
        data = self.data[Key]
        return dict(
            Body=io.BytesIO(data),
            ContentLength=len(data),
            Metadata={"sha256": Key.split("/")[-1]},
        )

    def delete_object(self, Key, **kw):
        del self.data[Key]


@pytest.fixture
def fake(monkeypatch):
    s3 = Fake()
    monkeypatch.setenv("ZEQUANT_STORAGE", "r2")
    monkeypatch.setattr(object_storage, "client", lambda: s3)
    return s3


def test_private(fake, tmp_path):
    with TestClient(create_cloud(tmp_path)) as c:
        a, b = identity(c, "first"), identity(c, "second")
        assert c.post("/demos", content=DEM).status_code in (401, 403)
        key = c.post("/demos?uid=second", headers=a, content=DEM).json()["demo"]
        path = "/demos/" + key
        assert c.get(path, headers=b).status_code == 404
        assert c.delete(path, headers=b).status_code == 404
        assert not c.get("/demos", headers=b).json()["files"]
        assert c.get(path, headers=a).content == DEM
        obj = next(iter(fake.data))
        fake.data[obj] = DEM[:-1] + b"z"
        assert c.get(path, headers=a).status_code == 503
        fake.down = True
        failure = c.post("/demos", headers=a, content=DEM + b"b")
        assert failure.status_code == 503 and "private detail" not in failure.text
        assert c.get("/history", headers=a).json() == []
        fake.down = False
        assert c.delete(path, headers=a).is_success and not fake.data


@pytest.mark.parametrize("per_user", [True, False])
def test_race(fake, tmp_path, monkeypatch, per_user):
    monkeypatch.setenv(
        "VOD_UPLOAD_QUOTA_BYTES" if per_user else "ZEQUANT_GLOBAL_BYTES", str(len(DEM))
    )
    with TestClient(create_cloud(tmp_path)) as c:
        a = identity(c, "first")
        b = a if per_user else identity(c, "second")
        with ThreadPoolExecutor(2) as pool:
            codes = list(
                pool.map(
                    lambda i: (
                        c.post(
                            "/demos", headers=[a, b][i], content=DEM[:-1] + bytes([i])
                        ).status_code
                    ),
                    range(2),
                )
            )
        assert sorted(codes) == [200, 429]
        assert c.post("/demos", headers=a, content=DEM).status_code == 429
        assert len(fake.data) == 1
        assert len(list(tmp_path.glob("*/r2-cache/*"))) == 1


def test_snapshot(fake, tmp_path, monkeypatch):
    with TestClient(create_cloud(tmp_path)) as c:
        a = identity(c, "first")
        with sqlite3.connect(tmp_path / "accounts.sqlite") as db:
            uid = db.execute("select id from users").fetchone()[0]
        home = tmp_path / uid
        home.mkdir()
        store = Store(home / "history.db")
        store.save(
            dict(
                match_id="m",
                steamid="1",
                player_name="p",
                map_name="map",
                role_used="auto",
                team_analysis=False,
                findings=[],
                shot_events=[{"tick": 1}],
            )
        )
        store.close()
        path = next(store.telemetry_dir.glob("*.json.gz"))
        original = path.read_bytes()
        path.write_bytes(gzip.compress(b'{"chat_events":[]}'))
        assert c.post("/snapshots/m/1", headers=a).status_code == 409
        assert not fake.data
        assert (
            c.get("/history/m/1", headers=a).json()["timeline"]["status"]
            == "unavailable"
        )
        path.write_bytes(original)
        key = c.post("/snapshots/m/1", headers=a).json()["id"]
        assert c.get("/snapshots/" + key, headers=a).json()["shot_events"] == [
            {"tick": 1}
        ]
        assert c.get("/history/m/1", headers=a).json()["shot_events"]

        from vodcoach import cloud_sync

        class Adapter:
            def open(self, request, timeout):
                return io.BytesIO(c.get("/snapshots/" + key, headers=a).content)

        monkeypatch.setattr(cloud_sync, "build_opener", lambda *args: Adapter())
        local = Store(tmp_path / "local.db")
        try:
            assert cloud_sync.download("http://localhost", "session", local, key) == 1
            assert cloud_sync.download("http://localhost", "session", local, key) == 0
            assert local.get("m", "1")["shot_events"] == [{"tick": 1}]
        finally:
            local.close()


def test_local(tmp_path, monkeypatch):
    monkeypatch.setattr(object_storage, "client", lambda: pytest.fail("unexpected R2"))
    with TestClient(create_cloud(tmp_path)) as c:
        a = identity(c, "localuser")
        c.put("/profile", headers=a, json={"display_name": "local"})
        key = c.post("/demos", headers=a, content=DEM).json()["demo"]
        assert c.get("/demos/" + key, headers=a).content == DEM
        assert c.get("/profile", headers=a).json()["display_name"] == "local"
        assert c.post("/snapshots/m/1", headers=a).status_code == 404


def test_pending_and_rate(fake, tmp_path, monkeypatch):
    def uncertain(**kw):
        raise TimeoutError

    monkeypatch.setattr(fake, "put_object", uncertain)
    monkeypatch.setenv("VOD_UPLOAD_QUOTA_BYTES", str(len(DEM)))
    with TestClient(create_cloud(tmp_path)) as c:
        a = identity(c, "first")
        assert c.post("/demos", headers=a, content=DEM).status_code == 503
        assert not list(tmp_path.glob("*/r2-cache/*"))
        assert c.post("/demos", headers=a, content=DEM[:-1] + b"z").status_code == 429
        fake.data["unknown"] = b"x"
        assert c.get("/demos", headers=a).status_code == 503
        fake.data.clear()
        for _ in range(31):
            response = c.get("/demos", headers=a)
        assert response.status_code == 429


def test_month_pages_restart(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("ZEQUANT_R2_MONTHLY_A", "2")
    monkeypatch.setattr(object_storage, "utc_month", lambda: "2026-12")
    calls = []

    def pages(**kw):
        calls.append(kw)
        if "ContinuationToken" in kw:
            raise TimeoutError
        return dict(KeyCount=0, IsTruncated=True, NextContinuationToken="next")

    monkeypatch.setattr(fake, "list_objects_v2", pages)
    with TestClient(create_cloud(tmp_path)) as c:
        a, b = identity(c, "first"), identity(c, "second")
        assert c.get("/demos", headers=a).status_code == 503
        assert c.get("/limits", headers=b).json()["r2"]["A"] == 0
    with TestClient(create_cloud(tmp_path)) as c:
        assert c.get("/demos", headers=b).status_code == 429
        assert len(calls) == 2
        monkeypatch.setattr(object_storage, "utc_month", lambda: "2027-01")
        with ThreadPoolExecutor(2) as pool:
            codes = list(
                pool.map(lambda h: c.get("/demos", headers=h).status_code, [a, b])
            )
        assert sorted(codes) == [429, 503] and len(calls) == 4


def test_operation_classes(fake, tmp_path, monkeypatch):
    from unittest.mock import Mock

    for category, limit in [("A", 8), ("B", 1), ("OTHER", 1)]:
        monkeypatch.setenv("ZEQUANT_R2_MONTHLY_" + category, str(limit))
    spy = Mock(wraps=fake)
    monkeypatch.setattr(object_storage, "client", lambda: spy)
    with TestClient(create_cloud(tmp_path)) as c:
        a, b = identity(c, "first"), identity(c, "second")

        def upload(h):
            return c.post("/demos", headers=h, content=DEM)

        path = "/demos/" + upload(a).json()["demo"]
        assert upload(b).is_success
        assert c.get(path, headers=a).content == DEM
        assert c.get(path, headers=b).status_code == 429
        assert spy.get_object.call_count == 1
        assert c.delete(path, headers=a).is_success
        assert c.delete(path, headers=b).status_code == 429
        assert spy.delete_object.call_count == 1
        assert upload(a).status_code == 429
        assert spy.put_object.call_count == 2
        assert spy.list_objects_v2.call_count == 8 - 2
        assert c.get("/limits", headers=a).json()["r2"]["A"] == 0


def test_job_reservation_restart_and_retry_without_sdk(fake, tmp_path, monkeypatch):
    from contextlib import closing
    from unittest.mock import Mock

    from vodcoach.jobs import JobManager

    for name in ("list_objects_v2", "put_object", "get_object", "delete_object"):
        monkeypatch.setattr(fake, name, Mock(wraps=getattr(fake, name)))

    def calls():
        return [
            getattr(fake, name).call_count
            for name in ("list_objects_v2", "put_object", "get_object", "delete_object")
        ]

    def phase():
        with closing(sqlite3.connect(tmp_path / "accounts.sqlite")) as db:
            return db.execute("SELECT job,phase FROM tasks ORDER BY rowid").fetchall()

    dispatched = []
    real_submit = JobManager.submit

    def stop_after_commit(worker, kind, spec):
        assert phase() == [(spec["_reserved_id"], "reserved")]
        # Simulate the server vanishing before a thread was created.
        dispatched.append(spec["_reserved_id"])

    monkeypatch.setenv("ZEQUANT_JOB_SLOTS", "1")
    monkeypatch.setenv("ZEQUANT_SCANS_30D", "2")
    monkeypatch.setattr(JobManager, "submit", stop_after_commit)
    with TestClient(create_cloud(tmp_path)) as c:
        a, b = identity(c, "first"), identity(c, "second")
        body = {"demo": c.post("/demos", headers=a, content=DEM).json()["demo"]}
        initial = calls()
        assert initial[1:] == [1, 0, 0]
        with ThreadPoolExecutor(4) as pool:
            jobs = list(
                pool.map(
                    lambda _: c.post("/jobs", json=body, headers=a).json()["job_id"],
                    range(4),
                )
            )
        assert dispatched == [jobs[0]] and len(set(jobs)) == 1
        assert (
            c.post("/jobs", headers=a, json={**body, "player": "1"}).status_code == 409
        )

    def fail_completion(worker, job):
        assert phase()[-1] == (job.id, "running")
        worker._finish(job, ("crashed", 42), 0)

    monkeypatch.setattr(JobManager, "submit", real_submit)
    monkeypatch.setattr(JobManager, "_run", fail_completion)
    with TestClient(create_cloud(tmp_path)) as c:
        path = "/jobs/" + jobs[0]
        assert c.get(path, headers=b).status_code == 404
        assert c.get(path, headers=a).json()["status"] == "expired"
        assert c.post("/jobs", headers=a, json=body).json()["job_id"] == jobs[0]
        assert c.get("/limits", headers=a).json()["scans"] == 1
        with closing(sqlite3.connect(tmp_path / "accounts.sqlite")) as db:
            db.execute(
                "CREATE TRIGGER fail BEFORE INSERT ON completed_jobs BEGIN SELECT RAISE(ABORT,'disk fault'); END"
            )
        retry = c.post(
            path + "/retry", headers={**a, "Idempotency-Key": "retry-job"}
        ).json()["job_id"]
    assert phase() == [(jobs[0], "interrupted"), (retry, "running")]
    with TestClient(create_cloud(tmp_path)) as c:
        assert c.get("/jobs/" + retry, headers=a).json()["can_retry"]
        assert (
            c.post(
                path + "/retry", headers={**a, "Idempotency-Key": "retry-job"}
            ).json()["job_id"]
            == retry
        )
        assert (
            c.post(
                "/jobs", headers={**a, "Idempotency-Key": "third-key"}, json=body
            ).status_code
            == 429
        )
        assert c.get("/limits", headers=a).json()["slots"] == 1
    assert calls() == initial


def test_low_disk_blocks_transfer_and_job_before_sdk(fake, tmp_path, monkeypatch):
    from vodcoach import demo_files

    with TestClient(create_cloud(tmp_path)) as c:
        a, b = identity(c, "first"), identity(c, "second")
        demo = c.post("/demos", headers=a, content=DEM).json()["demo"]
        before = c.get("/limits", headers=a).json()
        with monkeypatch.context() as mp:
            mp.setattr(demo_files, "DISK_RESERVE", 2**62)
            assert c.get("/demos/" + demo, headers=a).status_code == 507
            assert c.post("/demos", headers=b, content=DEM).status_code == 507
            assert c.post("/jobs", headers=a, json={"demo": demo}).status_code == 507
            assert c.get("/limits", headers=a).json() == before
            assert not list(tmp_path.glob("*/history.db"))
        assert c.get("/demos/" + demo, headers=a).content == DEM
        assert c.get("/demos/" + demo, headers=b).status_code == 404
