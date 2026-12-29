import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from vodcoach import profile_storage as storage
from vodcoach import server
from vodcoach.store import Store


def tree(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    return data


def test_metadata_only_separate_database_volume_and_fixed_scope(tmp_path, monkeypatch):
    data = tree(tmp_path)
    db = tmp_path / "custom" / "active.sqlite"
    for path, size in [
        (db, 10),
        (db.with_name("active.sqlite-wal"), 3),
        (db.parent / "active.sqlite.telemetry/a.gz", 12),
        (db.parent / "other.dem", 123),
        (data / "vodcoach.sqlite", 800),
        (data / "ai_cache.sqlite3", 15),
        (data / "3d_agents/a/b/c", 42),
        (data / "3d_maps/secret/a", 43),
        (data / "3d_voice/76561198000000000.wav", 9),
        (data / "3d_replay/demo.pb", 99),
        (tmp_path / "backups/revision/file", 33),
    ]:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(bytes(size))
    monkeypatch.setattr(Path, "open", lambda *a, **k: pytest.fail("opened content"))
    monkeypatch.setattr(
        storage.shutil,
        "disk_usage",
        lambda path: SimpleNamespace(
            free=22 if db.parent in (path, *path.parents) else 11
        ),
    )
    report = storage.snapshot(tmp_path, data, str(db))
    for k, n in {
        "history": 13,
        "telemetry": 12,
        "aux": 15,
        "agents": 42,
        "maps": 43,
        "voice": 9,
        "replay": 99,
        "backups": 33,
    }.items():
        assert report["groups"][k] == {
            "state": "ok",
            "bytes": n,
            "free": 22 if k in ("history", "telemetry") else 11,
        }
    assert report["limits"]["reserve"] == 128 << 20
    assert report["limits"]["maps"] == 16 << 30
    assert report["limits"]["replay"] == 256 << 20
    for secret in ("76561198000000000", "secret", "custom", "demo.pb", str(tmp_path)):
        assert secret not in json.dumps(report)


def test_absent_empty_bounded_and_deadline(tmp_path, monkeypatch):
    data = tree(tmp_path)
    root = data / "3d_replay"
    root.mkdir()

    def read():
        return storage.snapshot(tmp_path, data, ":memory:")["groups"]

    assert read()["maps"]["state"] == "missing"
    assert read()["replay"]["bytes"] == 0
    for i in range(10):
        (root / str(i)).write_bytes(b"xx")
    monkeypatch.setattr(storage, "MAX_GROUP", 4)
    assert read()["replay"]["state"] == "partial"
    assert read()["replay"]["bytes"] == 6
    monkeypatch.setattr(storage, "MAX_ENTRIES", 1)
    assert read()["maps"]["state"] == "unknown"
    monkeypatch.setattr(storage, "MAX_ENTRIES", 1000)
    monkeypatch.setattr(storage, "SECONDS", 0)
    assert all(r["state"] == "unknown" for r in read().values())


def test_denial_depth_link_and_unsupported_objects(tmp_path, monkeypatch):
    data = tree(tmp_path)
    root = data / "3d_agents"
    (root / "deep").mkdir(parents=True)
    (root / "deep" / "hidden").write_bytes(b"large")
    (root / "ok").write_bytes(b"x")
    other = tmp_path / "outside"
    other.write_bytes(b"do not count")
    os.link(other, root / "hard")
    (data / "3d_maps").mkdir()
    original = storage._entries

    def denied(path, before):
        if path.name == "3d_maps":
            raise PermissionError("private message")
        return original(path, before)

    monkeypatch.setattr(storage, "_entries", denied)
    monkeypatch.setattr(storage, "MAX_DEPTH", 0)
    result = storage.snapshot(tmp_path, data, ":memory:")["groups"]
    assert result["maps"]["state"] == "unknown"
    assert result["agents"]["state"] == "partial" and result["agents"]["bytes"] == 1
    assert not storage._safe(
        SimpleNamespace(st_mode=0o040755, st_file_attributes=0x400)
    )
    assert "private" not in json.dumps(result)


def test_redirect_cannot_expose_size_or_free_space(tmp_path):
    data = tree(tmp_path)
    try:
        (data / "3d_voice").symlink_to(tmp_path, target_is_directory=True)
    except OSError:
        pytest.skip("symlink unavailable")
    assert storage.snapshot(tmp_path, data, ":memory:")["groups"]["voice"] == {
        "state": "unknown",
        "free": None,
        "bytes": None,
    }


def test_explicit_one_at_a_time_and_retry(tmp_path, monkeypatch):
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path))
    gate = threading.Event()
    entered = threading.Event()
    original = server.storage_snapshot

    def blocked(*args):
        entered.set()
        assert gate.wait(5)
        return original(*args)

    monkeypatch.setattr(server, "storage_snapshot", blocked)
    with (
        TestClient(server.create_app(Store(tmp_path / "local.db"))) as client,
        ThreadPoolExecutor(1) as pool,
    ):
        url = "/api/settings/storage"
        client.get("/api/settings")
        assert not entered.is_set()
        first = pool.submit(client.post, url)
        try:
            assert entered.wait(3)
            assert client.post(url).status_code == 409
        finally:
            gate.set()
        response = first.result()
        assert response.headers["cache-control"] == "no-store"
        assert response.json()["groups"]["history"]["bytes"] > 0
        assert client.post(url).status_code == 200


def test_changed_directory_and_missing_free_space_are_not_complete(
    tmp_path, monkeypatch
):
    from contextlib import contextmanager

    data = tree(tmp_path)
    root = data / "3d_voice"
    root.mkdir()
    (root / "present").write_bytes(b"aaa")
    original = storage._entries

    @contextmanager
    def changed(path, info):
        with original(path, info) as entries:
            yield entries
        if path == root:
            os.utime(path, (info.st_mtime - 10, info.st_mtime - 10))

    def unavailable(path):
        raise OSError("private reason")

    monkeypatch.setattr(storage, "_entries", changed)
    monkeypatch.setattr(storage.shutil, "disk_usage", unavailable)
    result = storage.snapshot(tmp_path, data, ":memory:")["groups"]["voice"]
    assert result == {"state": "partial", "bytes": 3, "free": None}
