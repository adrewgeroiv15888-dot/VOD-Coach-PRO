import io
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from vodcoach import object_storage
from vodcoach.cloud import create_cloud
from vodcoach.store import Store
from test_service import identity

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
