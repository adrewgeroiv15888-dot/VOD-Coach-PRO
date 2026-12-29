import gzip
import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vodcoach import asset_limits, replay_cache, server
from vodcoach.store import Store

API = "/api/3d-viewer/parse"
RAW = b"small synthetic demo"
MID = hashlib.sha1(RAW).hexdigest()[:16]
GET = f"/api/3d-viewer/replay/{MID}"


@pytest.fixture
def local(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("VODCOACH_HOME", str(home))
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    exe = (
        tmp_path
        / "tools/cs2-replay-viewer"
        / ("cs2-parser.exe" if os.name == "nt" else "cs2-parser")
    )
    exe.parent.mkdir(parents=True)
    exe.touch()
    demo = tmp_path / "demo.dem.gz"
    demo.write_bytes(gzip.compress(RAW))
    monkeypatch.setattr(replay_cache, "REPLAY_BYTES", 64)
    monkeypatch.setattr(asset_limits, "LOG_BYTES", 2048)
    root = home / "data/3d_replay"
    root.mkdir(parents=True)
    with TestClient(server.create_app(Store(tmp_path / "store.sqlite"))) as client:
        yield client, root / f"replay-{MID}-v14.pb", demo


# Exercise the real collector and pipe shutdown with tiny, local subprocesses.
SCRIPT = """
import os, sys, json, time
mode, path = sys.argv[1:]
if mode in ('stdout','stderr'):
    os.write(1 if mode == 'stdout' else 2, bytes(4096))
with open(path, 'wb') as out:
    out.write(bytes(0 if mode=='empty' else 65 if mode=='overflow' else 64))
print(json.dumps(dict(success=True, path='other' if mode=='receipt' else path)),flush=True)
if mode=='error': sys.exit(1)
if mode in ('stdout','stderr','overflow','disk','timeout','shutdown'): time.sleep(6)
"""


@pytest.mark.parametrize(
    "mode,code,reason",
    [
        ("stdout", 422, "stdout"),
        ("stderr", 422, "stderr"),
        ("overflow", 413, "256"),
        ("timeout", 504, "времени"),
        ("shutdown", 503, "закрытии"),
        ("disk", 507, "места"),
        ("preflight", 507, "места"),
        ("late_disk", 507, "места"),
        ("late_size", 413, "256"),
        ("receipt", 422, "подтвердил"),
        ("empty", 422, "не создал"),
        ("error", 422, "парсер"),
        ("race", 409, "уже создан"),
    ],
)
def test_failure_cleanup_and_retry(local, monkeypatch, mode, code, reason):
    client, cache, demo = local
    legacy = cache.with_name(f"replay-{MID}-v12.pb")
    legacy.write_bytes(b"old")
    foreign = cache.parent / "demo-foreign.dem"
    foreign.write_bytes(b"keep")
    popen = subprocess.Popen
    collect = asset_limits.collect
    children = []
    reservations = []

    def launch(args, **kw):
        output = Path(args[-1])
        assert output.parent.parent == cache.parent and not output.exists()
        assert Path(args[1]).read_bytes() == RAW
        if mode == "race":
            cache.write_bytes(b"concurrent")
        child = popen([sys.executable, "-c", SCRIPT, mode, str(output)], **kw)
        children.append(child)
        return child

    finished = False

    def disk(folder, incoming):
        reservations.append(incoming)
        if (
            mode == "preflight"
            or (mode == "disk" and incoming == 0)
            or (mode == "late_disk" and finished)
        ):
            raise OSError("disk full")

    stops = []

    def bounded(proc, args, timeout, shutdown, check):
        nonlocal finished
        assert timeout == 900
        if mode == "shutdown":
            shutdown.set()
            stops.append(shutdown)
        result = collect(proc, args, 0.05 if mode == "timeout" else 3, shutdown, check)
        finished = True
        if mode == "late_size":
            Path(args[-1]).write_bytes(bytes(65))
        return result

    monkeypatch.setattr(server.subprocess, "Popen", launch)
    monkeypatch.setattr(server, "require_disk", disk)
    monkeypatch.setattr(asset_limits, "collect", bounded)
    body = {"path": str(demo), "match_id": MID}
    response = client.post(API, json=body)
    for stop in stops:
        stop.clear()  # simulate a restart only after the request handled shutdown
    assert response.status_code == code, response.text
    assert reason in response.json()["detail"] and "Source2Viewer" not in response.text
    assert reservations[0] == 64
    assert len(children) == int(mode != "preflight")
    assert all(
        c.poll() is not None and c.stdout.closed and c.stderr.closed for c in children
    )
    assert not list(cache.parent.glob(".parse-*"))
    assert foreign.read_bytes() == b"keep" and gzip.decompress(demo.read_bytes()) == RAW
    assert legacy.read_bytes() == b"old"
    if mode == "race":
        assert client.get(GET).content == b"concurrent"
        return
    assert not cache.exists()
    assert client.get(GET).content == b"old"
    mode = "ok"
    response = client.post(API, json=body)
    assert response.status_code == 200 and response.content == bytes(64)
    assert response.headers["X-VOD-Replay-Cache"] == "MISS"
    assert client.get(GET).content == bytes(64)
    assert legacy.read_bytes() == b"old" and not list(cache.parent.glob(".parse-*"))


def test_oversized_never_launched_or_served(local, monkeypatch):
    client, cache, demo = local
    monkeypatch.setattr(
        server.subprocess, "Popen", lambda *a, **k: pytest.fail("unexpected parser")
    )
    cache.write_bytes(bytes(65))
    for _ in range(2):
        assert client.get(GET).status_code == 413
        for request in ({"path": str(demo)}, {"path": str(demo), "match_id": MID}):
            assert client.post(API, json=request).status_code == 413
    legacy = cache.with_name(f"replay-{MID}-v13.pb")
    legacy.write_bytes(bytes(70))
    assert client.get(GET).status_code == 413
    old = cache.with_name(f"replay-{MID}-v7.pb")
    old.write_bytes(b"offline")
    response = client.get(GET)
    assert response.content == b"offline"
    assert response.headers["X-VOD-Replay-Stale"] == "true"
    assert cache.stat().st_size == 65 and legacy.stat().st_size == 70


def test_redirected_cache_and_occupied_destination(local, monkeypatch):
    client, cache, demo = local
    monkeypatch.setattr(
        server.subprocess, "Popen", lambda *a, **k: pytest.fail("unexpected parser")
    )
    cache.touch()
    assert client.post(API, json={"path": str(demo)}).status_code == 409
    assert cache.stat().st_size == 0
    cache.unlink()
    try:
        cache.symlink_to(demo)
    except OSError:
        pytest.skip("symlinks unavailable")
    assert client.get(GET).status_code == 409
    assert gzip.decompress(demo.read_bytes()) == RAW
