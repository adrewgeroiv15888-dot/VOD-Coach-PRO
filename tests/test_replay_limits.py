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
import os, sys, json, time, hashlib
mode, path = sys.argv[1:]
if mode in ('stdout','stderr'):
    os.write(1 if mode == 'stdout' else 2, bytes(4096))
with open(path, 'wb') as out:
    out.write(bytes(0 if mode=='empty' else 65 if mode=='overflow' else 64))
print(json.dumps(dict(success=True, path='other' if mode=='receipt' else path,
    format='v13' if mode=='version' else 'v14',
    dem_sha256=hashlib.sha256(b'changed' if mode=='source' else b'small synthetic demo').hexdigest(),
    pb_sha256=hashlib.sha256(bytes(63 if mode=='tamper' else 64)).hexdigest())),flush=True)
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
        ("source", 409, "демку"),
        ("version", 409, "версию"),
        ("tamper", 409, "содержимое"),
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
    assert not cache.with_suffix(".bound.pb").exists()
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


def test_bound_stream_rechecks_bytes_before_yield(tmp_path):
    path = tmp_path / "one.pb"
    block = bytes(1 << 20)
    path.write_bytes(block + b"a")
    size = len(block) + 1
    digest, chunks = replay_cache.inspect_pb(path, size)
    assert digest == hashlib.sha256(block + b"a").hexdigest()
    path.write_bytes(block + b"b")
    stream = replay_cache.checked_stream(path, size, chunks)
    assert next(stream) == block
    with pytest.raises(ValueError):
        next(stream)


def test_origin_follows_only_generated_bytes_and_original_reports(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from subprocess import CompletedProcess

    import json

    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path))
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    exe = tmp_path / "tools/cs2-replay-viewer" / ("cs2-parser.exe" if os.name == "nt" else "cs2-parser")
    exe.parent.mkdir(parents=True)
    exe.touch()
    store = Store(tmp_path / "store.db")
    other = hashlib.sha1(b"other").hexdigest()[:16]
    raw = {MID: RAW, other: b"other"}
    for mid, data in raw.items():
        demo = tmp_path / f"{mid}.dem"
        demo.write_bytes(data)
        store.db.execute("INSERT INTO analyses(match_id,steamid,source_path,payload) VALUES(?,?,?,?)",
                         (mid, "one", str(demo), "{}"))
    store.db.commit()

    def run(args, **kwargs):
        data = Path(args[1]).read_bytes()
        output = Path(args[-1])
        pb = b"PB" + data
        output.write_bytes(pb)
        receipt = dict(success=True, path=str(output), format="v14",
                       dem_sha256=hashlib.sha256(data).hexdigest(), pb_sha256=hashlib.sha256(pb).hexdigest())
        return CompletedProcess(args, returncode=0, stdout=json.dumps(receipt), stderr=b"")

    monkeypatch.setattr(server.subprocess, "Popen", run)
    monkeypatch.setattr(asset_limits, "collect", lambda proc, *a: (proc.stdout, proc.stderr))
    root = tmp_path / "data/3d_replay"
    pb = root / f"replay-{MID}-v14.bound.pb"
    with TestClient(server.create_app(store)) as client:
        def read(mid):
            result = client.get("/api/3d-viewer/replay/" + mid)
            assert result.status_code == 200
            assert result.content == b"PB" + raw[mid]
            assert hashlib.sha256(raw[mid]).hexdigest() not in str(result.headers)
            return result.headers["X-VOD-Replay-Origin"]

        assert read(MID) == read(other) == "report-set"
        with ThreadPoolExecutor(max_workers=4) as pool:
            assert list(pool.map(read, [MID, other] * 4)) == ["report-set"] * 8
        original = pb.read_bytes()
        proof = store.replay_origin(MID)
        with pytest.raises(ValueError):
            replay_cache.verify_origin(proof, MID, len(original), hashlib.sha256(original).hexdigest(),
                                       hashlib.sha256(raw[other]).hexdigest())
        assert len(proof) <= 512 and str(tmp_path) not in proof
        for damaged in (b"", original[:-1], original[::-1], b"PBother"):
            pb.write_bytes(damaged)
            assert client.get(GET).status_code == 409
        pb.write_bytes(original)
        for record in (store.replay_origin(other), proof[:-1], ""):
            store.db.execute("UPDATE replay_origins SET record=? WHERE match_id=?", (record, MID))
            assert client.get(GET).status_code == 409
        store.db.execute("DELETE FROM replay_origins WHERE match_id=?", (MID,))
        assert client.get(GET).status_code == 409
        store.db.execute("INSERT INTO replay_origins VALUES(?,?)", (MID, proof))
        store.db.execute("UPDATE analyses SET analyzed_at=2 WHERE match_id=?", (MID,))
        assert read(MID) == "source-only"
        assert read(other) == "report-set"
        assert store.replay_origin(MID) == proof


def test_publish_rolls_back_when_report_changes_or_destination_taken(tmp_path):
    store = Store(tmp_path / "store.db")
    with store.db:
        store.db.execute("INSERT INTO analyses(match_id,steamid,payload) VALUES(?,?,?)", (MID, "one", "{}"))
        store.db.execute("INSERT INTO replay_origins VALUES(?,?)", (MID, "previous"))
    revision = store.replay_revision(MID)
    with store.db:
        store.db.execute("UPDATE analyses SET analyzed_at=1 WHERE match_id=?", (MID,))
    with pytest.raises(ValueError):
        store.publish_replay(MID, revision, "changed", lambda: pytest.fail("obsolete publisher"))
    assert store.replay_origin(MID) == "previous"

    def occupied():
        raise FileExistsError

    with pytest.raises(FileExistsError):
        store.publish_replay(MID, store.replay_revision(MID), "changed", occupied)
    assert store.replay_origin(MID) == "previous"
