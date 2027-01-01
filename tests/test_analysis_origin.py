"""Synthetic native receipts only. Never depend on installed game data."""

import gzip
import hashlib
import json
import subprocess
from pathlib import Path

import pytest
from fake_loaders import _match
from test_go_parser import _sample

from vodcoach import cache, go_parser, jobs
from vodcoach.demo_files import source_stamp
from vodcoach.paths import ensure_dirs
from vodcoach.store import Store

SOURCE = hashlib.sha256(b"unpacked").hexdigest()


def test_native_receipt_checks_unpacked_stream_and_exact_json(tmp_path, monkeypatch):
    source = tmp_path / "one.dem.gz"
    source.write_bytes(gzip.compress(b"unpacked"))
    raw = json.dumps(_sample()).encode()
    monkeypatch.setattr(go_parser, "_parser_executable", lambda: tmp_path / "parser")

    def run(args, **kwargs):
        assert Path(args[1]).read_bytes() == b"unpacked"
        Path(args[-1]).write_bytes(raw + (b" " if mode == "json" else b""))
        receipt = {
            "success": True,
            "path": args[-1],
            "format": "analysis-json-1",
            "dem_sha256": "0" * 64 if mode == "demo" else SOURCE,
            "json_sha256": hashlib.sha256(raw).hexdigest(),
        }
        if mode == "legacy":
            receipt = {"success": True, "path": args[-1]}
        return subprocess.CompletedProcess(args, 0, json.dumps(receipt))

    monkeypatch.setattr(go_parser, "_run_parser_process", run)
    mode = "valid"
    parsed = go_parser.load_demo_go(source)
    assert parsed._analysis_source == SOURCE
    assert SOURCE not in json.dumps(cache._encode(parsed))
    mode = "legacy"
    assert not hasattr(go_parser.load_demo_go(source), "_analysis_source")
    for mode in ("json", "demo"):
        with pytest.raises(go_parser.GoParserError):
            go_parser.load_demo_go(source)


def report(mid, sid="1"):
    return {
        "match_id": mid,
        "steamid": sid,
        "map_name": "test",
        "player_name": "test",
        "role_used": "auto",
        "team_analysis": False,
        "findings": [],
    }


def test_origin_is_private_exact_and_transactional(tmp_path):
    path = tmp_path / "test.dem"
    path.write_bytes(b"unpacked")
    folder = tmp_path / "cache"
    match = _match()
    mid = match.match_id
    fresh = {"source": SOURCE, "mid": mid, "stamp": source_stamp(path)}
    assert cache.load(folder, str(path), origin=fresh) is None
    cache.save(folder, str(path), match, origin=fresh)
    store = Store(tmp_path / "db")
    hit = {"mid": mid, "stamp": source_stamp(path)}
    assert cache.load(folder, str(path), origin=hit).match_id == mid
    assert hit["cache"] == fresh["cache"] and "source" not in hit
    store.save_analysis(report(mid), str(path), hit)
    revision = store.replay_revision(mid)
    assert store.replay_link(mid, revision, SOURCE) == "report-set"
    store.record_scan(fresh, path)
    assert store.replay_link(mid, revision, SOURCE) == "report-set"
    store.save_analysis(report(mid), str(path), hit)
    revision = store.replay_revision(mid)
    assert store.replay_link(mid, revision, SOURCE) == "analysis-set"
    assert store.replay_link(mid, revision, "0" * 64) == "report-set"
    assert SOURCE not in str(store.get(mid, "1"))
    with pytest.raises(ValueError):
        store.save_analysis(report("other"), str(path), hit)
    with pytest.raises(KeyError):
        store.save_analysis(dict(report(mid), findings=[{}]), str(path), hit)
    assert store.replay_link(mid, revision, SOURCE) == "analysis-set"
    # Valid JSON and an intact damage ledger do not prove the cache bytes.
    with next(folder.glob("*.json")).open("ab") as stream:
        stream.write(b" ")
    altered = {"mid": mid, "stamp": source_stamp(path)}
    assert cache.load(folder, str(path), origin=altered)
    with pytest.raises(ValueError):
        store.save_analysis(report(mid), str(path), altered)
    assert store.replay_link(mid, revision, SOURCE) == "analysis-set"
    store.save(report(mid, "2"))
    assert store.replay_link(mid, revision, SOURCE) == "source-only"
    assert store.replay_link(mid, store.replay_revision(mid), SOURCE) == "report-set"
    store.save_analysis(report(mid, "2"), str(path), hit)
    assert store.replay_link(mid, store.replay_revision(mid), SOURCE) == "analysis-set"
    revision = store.replay_revision(mid)
    path.write_bytes(b"replaced")
    with pytest.raises(ValueError):
        store.save_analysis(report(mid), str(path), hit)
    assert store.replay_link(mid, revision, SOURCE) == "analysis-set"
    store.save(report(mid))
    assert store.replay_link(mid, store.replay_revision(mid), SOURCE) == "report-set"
    store.delete(mid, "2")
    assert not store.db.execute("SELECT 1 FROM analysis_origins").fetchone()


def test_cancel_and_changed_input_never_publish(tmp_path):
    store = Store(tmp_path / "db")
    manager = jobs.JobManager(store, ensure_dirs())
    path = tmp_path / "demo.dem"
    path.write_bytes(b"one")
    origin = {"mid": "mid", "source": SOURCE}
    assert cache.load(tmp_path / "cache", str(path), origin=origin) is None
    path.write_bytes(b"two")
    with pytest.raises(OSError):
        cache.save(tmp_path / "cache", str(path), _match(), origin=origin)
    for kind in ("scan", "analyze"):
        job = jobs.Job(kind, {"path": str(path), "steamid": "1"})
        job.cancel_requested = True
        manager._finish(
            job, ("done", report("mid"), {}, dict(origin, cache="a" * 64)), None
        )
        assert job.status == "cancelled"
    assert not store.db.execute("SELECT 1 FROM parsed_origins").fetchone()
    assert not store.db.execute("SELECT 1 FROM analyses").fetchone()


def test_bound_api_requires_independent_analysis_source(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from vodcoach import replay_cache, server

    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path))
    store = Store(tmp_path / "test.db")
    path = tmp_path / "local.dem"
    path.write_bytes(b"unpacked")
    mid = hashlib.sha1(path.read_bytes()).hexdigest()[:16]
    store.save_analysis(
        report(mid),
        str(path),
        {"mid": mid, "source": SOURCE, "stamp": source_stamp(path)},
    )
    revision = store.replay_revision(mid)
    root = tmp_path / "data/3d_replay"
    root.mkdir(parents=True)
    pb = root / f"replay-{mid}-v14.bound.pb"
    body = b"test"
    pb.write_bytes(body)
    with TestClient(server.create_app(store)) as client:
        for source, status in [(SOURCE, "analysis-set"), ("1" * 64, "report-set")]:
            record = replay_cache.origin_record(
                mid, revision, source, len(body), hashlib.sha256(body).hexdigest()
            )
            store.publish_replay(mid, revision, record, lambda: None)
            response = client.get("/api/3d-viewer/replay/" + mid)
            assert response.content == body
            assert response.headers["X-VOD-Replay-Origin"] == status
            assert source not in str(response.headers)
        pb.write_bytes(b"swap")
        assert client.get("/api/3d-viewer/replay/" + mid).status_code == 409


def test_report_context_scoped_to_process_owner_revision_and_bound_response(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from vodcoach import replay_cache, server

    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path))
    path = tmp_path / "input.dem"
    path.write_bytes(b"unpacked")
    mid = hashlib.sha1(path.read_bytes()).hexdigest()[:16]
    store = Store(tmp_path / "profile.db")
    origin = {"mid": mid, "source": SOURCE, "stamp": source_stamp(path)}
    for sid in ("1", "2"):
        store.save_analysis(report(mid, sid), str(path), origin)
    revision = store.replay_revision(mid)
    root = tmp_path / "data/3d_replay"
    root.mkdir(parents=True)
    pb = root / f"replay-{mid}-v14.bound.pb"
    body = b"synthetic"
    record = replay_cache.origin_record(mid, revision, SOURCE, len(body), hashlib.sha256(body).hexdigest())
    store.publish_replay(mid, revision, record, lambda: pb.write_bytes(body))
    history = "/api/analyses/" + mid + "/"
    rh, ph = "X-VOD-Report-Context", "X-VOD-Replay-Context"

    def check(client, headers, sid="1"):
        reply = client.get(history + sid, headers=headers)
        assert reply.headers["cache-control"] == "private, no-store"
        assert set(reply.json()) == {"context"}
        return reply.json()["context"]

    with TestClient(server.create_app(store)) as client:
        first = client.get(history + "1")
        assert first.headers[rh] not in first.text and SOURCE not in first.text
        tags = {rh: first.headers[rh], ph: client.get("/api/3d-viewer/replay/" + mid).headers[ph]}
        assert check(client, tags) == "matched"
        assert check(client, tags, "2") == "stale"
        assert check(client, {rh: client.get(history + "2").headers[rh], ph: tags[ph]}, "2") == "matched"
        assert check(client, {rh: tags[rh]}) == "unverified"
        assert check(client, {rh: tags[ph], ph: tags[rh]}) == "stale"
        assert check(client, {rh: tags[rh], ph: "foreign"}) == "stale"
        with TestClient(server.create_app(Store(tmp_path / "profile.db"))) as other:
            assert check(other, tags) == "stale"
        pb.unlink()
        assert check(client, tags) == "stale"
        pb.write_bytes(body)
        tags[ph] = client.get("/api/3d-viewer/replay/" + mid).headers[ph]
        assert check(client, tags) == "matched"
        store.save_analysis({**report(mid), "player_name": "changed"}, str(path), origin)
        assert check(client, tags) == "stale"
        assert check(client, {rh: client.get(history + "1").headers[rh], ph: tags[ph]}) == "stale"
        store.delete(mid, "1")
        assert check(client, tags) == "stale"
