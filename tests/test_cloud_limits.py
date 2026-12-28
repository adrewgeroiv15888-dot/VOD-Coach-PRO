from concurrent.futures import ThreadPoolExecutor
from queue import Queue

from fastapi.testclient import TestClient
from test_service import identity

from vodcoach.cloud import create_cloud
from vodcoach.jobs import JobManager


def test_slots_retry(tmp_path, monkeypatch):
    monkeypatch.setenv("ZEQUANT_JOB_SLOTS", "1")
    monkeypatch.setenv("ZEQUANT_SCANS_30D", "2")
    monkeypatch.setenv("ZEQUANT_GLOBAL_SCANS_30D", "3")
    monkeypatch.setenv("ZEQUANT_GLOBAL_ANALYSES_30D", "1")
    pending = Queue()
    monkeypatch.setattr(JobManager, "_run", lambda w, j: pending.put((w, j)))

    def finish(*terminal):
        w, j = pending.get(timeout=2)
        w._finish(j, terminal, 0)

    with TestClient(create_cloud(tmp_path)) as c:
        users = [identity(c, name) for name in ("first", "second")]
        for h in users:
            assert c.get("/history", headers=h).json() == []
            demo = c.post("/demos", headers=h, content=b"PBDEMS2\0x").json()["demo"]
        assert not list(tmp_path.glob("*/history.db"))

        def submit(h, key="original", **extra):
            return c.post(
                "/jobs",
                headers={**h, "Idempotency-Key": key},
                json={"demo": demo, **extra},
            )

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(submit, users))
        codes = [r.status_code for r in results]
        assert sorted(codes) == [200, 429]
        a, b = users[codes.index(200)], users[codes.index(429)]
        original = results[codes.index(200)].json()
        assert submit(a).json() == original
        path = "/jobs/" + original["job_id"]
        assert c.delete(path, headers=a).json()["cancelled"]
        assert submit(b).status_code == 429
        finish("cancelled")

        def retry(_):
            return c.post(
                path + "/retry", headers={**a, "Idempotency-Key": "retry-key"}
            ).json()["job_id"]

        with ThreadPoolExecutor(2) as pool:
            ids = list(pool.map(retry, range(2)))
        assert ids[0] == ids[1] != original["job_id"]
        finish("error", "test", "")
        assert "аккаунта" in submit(a, "new-scan").json()["detail"]
        assert submit(b).is_success
        finish("done", {}, {})
        assert "общий" in submit(b, "next-scan").json()["detail"]
        assert submit(b, "analysis", player="1").is_success
        finish("error", "test", "")
        assert submit(a, "analysis", player="1").status_code == 429
        assert pending.empty()
    with TestClient(create_cloud(tmp_path)) as c:
        left = c.get("/limits", headers=a).json()
        assert left["slots"] == 1 and left["global_scan"] == left["global_analyze"] == 0
        assert retry(None) == ids[0]
        assert submit(a).json() == original


def test_rejected_start(tmp_path, monkeypatch):
    def cannot_start(worker, kind, spec):
        raise RuntimeError("no threads")

    monkeypatch.setattr(JobManager, "submit", cannot_start)
    monkeypatch.setenv("ZEQUANT_JOB_SLOTS", "1")
    with TestClient(create_cloud(tmp_path)) as c:
        h = identity(c, "account")
        demo = c.post("/demos", headers=h, content=b"PBDEMS2\0x").json()["demo"]
        before = c.get("/limits", headers=h).json()
        assert c.post("/jobs", headers=h, json={"demo": demo}).status_code == 503
        assert c.get("/limits", headers=h).json() == before
        # The same request never attempts a second dispatch.
        original = c.post("/jobs", headers=h, json={"demo": demo}).json()["job_id"]
        state = c.get("/jobs/" + original, headers=h).json()
        assert state["can_retry"] and state["stage"] == "Не запущено"


def test_insert_fault_never_dispatches(tmp_path, monkeypatch):
    import sqlite3

    launched = []
    monkeypatch.setattr(
        JobManager,
        "_run",
        lambda w, j: (launched.append(j.id), w._finish(j, ("done", {}, {}), 0)),
    )
    with TestClient(create_cloud(tmp_path), raise_server_exceptions=False) as c:
        h = identity(c, "fault")
        demo = c.post("/demos", headers=h, content=b"PBDEMS2\0x").json()["demo"]
        before = c.get("/limits", headers=h).json()
        with sqlite3.connect(tmp_path / "accounts.sqlite") as db:
            db.execute(
                "CREATE TRIGGER fail BEFORE INSERT ON tasks BEGIN SELECT RAISE(ABORT,'disk fault'); END"
            )
        response = c.post("/jobs", headers=h, json={"demo": demo})
        assert not launched
        assert response.status_code == 503
        assert c.get("/limits", headers=h).json() == before


def test_single_writer_and_owned_partial_cleanup(tmp_path):
    import sqlite3
    import pytest

    with TestClient(create_cloud(tmp_path)) as c:
        h = identity(c, "account")
        demo = c.post("/demos", headers=h, content=b"PBDEMS2\0x").json()["demo"]
        folder = next(tmp_path.glob("*/demos"))
        partial = folder / (".upload-" + "a" * 32 + ".part")
        private = folder / "mine.part"
        partial.write_bytes(b"partial")
        private.write_bytes(b"mine")
        with (
            pytest.raises(sqlite3.OperationalError),
            TestClient(create_cloud(tmp_path)),
        ):
            pass
        assert partial.exists()
    with TestClient(create_cloud(tmp_path)) as c:
        assert not partial.exists()
        assert private.read_bytes() == b"mine"
        assert c.get("/demos/" + demo, headers=h).content == b"PBDEMS2\0x"


def test_hard_exit_after_claim_is_not_replayed(tmp_path, monkeypatch):
    import json
    import sqlite3
    import subprocess
    import sys
    from contextlib import closing

    monkeypatch.setenv("ZEQUANT_STORAGE", "local")
    monkeypatch.setenv("ZEQUANT_JOB_SLOTS", "1")
    with TestClient(create_cloud(tmp_path)) as c:
        h = identity(c, "abrupt")
        body = {
            "demo": c.post("/demos", headers=h, content=b"PBDEMS2\0x").json()["demo"]
        }
    child = """
import json, os, sys, time
from fastapi.testclient import TestClient
from vodcoach.cloud import create_cloud
from vodcoach.jobs import JobManager
root,h,body=json.load(sys.stdin)
JobManager._run=lambda worker,job:os._exit(23)
with TestClient(create_cloud(root)) as c:
    c.post('/jobs',json=body,headers=h).raise_for_status()
    time.sleep(5)
"""
    stopped = subprocess.run(
        [sys.executable, "-c", child],
        input=json.dumps([str(tmp_path), h, body]),
        text=True,
        timeout=20,
        check=False,
    )
    assert stopped.returncode == 23
    with closing(sqlite3.connect(tmp_path / "accounts.sqlite")) as db:
        [(job, phase)] = db.execute("SELECT job,phase FROM tasks").fetchall()
        assert phase == "running"
    with TestClient(create_cloud(tmp_path)) as c:
        assert c.post("/jobs", headers=h, json=body).json() == {"job_id": job}
        state = c.get("/jobs/" + job, headers=h).json()
        assert state["status"] == "expired" and "историю" in state["error"]
        assert c.get("/usage", headers=h).json()["jobs"] == 1
        assert c.get("/limits", headers=h).json()["slots"] == 1
