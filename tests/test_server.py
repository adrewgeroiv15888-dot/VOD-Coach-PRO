import time

from fastapi.testclient import TestClient
from test_core import weak_opening_match

from vodcoach.server import create_app
from vodcoach.store import Store


def wait(c, jid):
    for _ in range(100):
        j = c.get(f"/api/jobs/{jid}").json()
        if j["status"] == "done":
            # Status polling intentionally omits the potentially large result payload.
            # Fetch it once, after completion, through the dedicated result endpoint.
            result = c.get(f"/api/jobs/{jid}/result")
            assert result.status_code == 200
            j["result"] = result.json()["result"]
            return j
        if j["status"] != "running":
            return j
        time.sleep(0.05)
    raise AssertionError("job timeout")


def client(tmp_path, match):
    return TestClient(create_app(Store(tmp_path / "s.sqlite"), loader=lambda p: match))


def test_full_api_flow(tmp_path):
    f = tmp_path / "x.dem"; f.write_bytes(b"x")
    c = client(tmp_path, weak_opening_match())
    assert c.get("/").status_code == 200 and "<title>Aqviro" in c.get("/").text
    library = c.get("/api/grenade-lineups")
    assert library.status_code == 200
    lineups = library.json()["lineups"]
    assert len(lineups) >= 400
    assert {x["map"] for x in lineups} >= {"de_mirage", "de_anubis", "de_nuke"}
    assert all(len(x["start"]) == 3 and len(x["target"]) == 3 and len(x["landing"]) == 3 for x in lineups)
    scan = wait(c, c.post("/api/scan", json={"path": str(f)}).json()["job_id"])
    assert scan["status"] == "done" and len(scan["result"]["players"]) == 10
    job = wait(c, c.post("/api/analyze", json={"path": str(f), "steamid": "1", "role": "rifler", "team": True}).json()["job_id"])
    assert job["status"] == "done" and job["result"]["team_analysis"] is True
    mid = job["result"]["match_id"]
    assert c.get(f"/api/analyses/{mid}/1").json()["steamid"] == "1"
    assert len(c.get("/api/analyses").json()) == 1
    assert c.get("/api/plan/1").json()["items"] == []  # one match -> no recurring pattern, honestly empty
    assert c.get("/api/system").json()["version"]
    assert c.delete(f"/api/analyses/{mid}/1").json()["ok"]
    assert c.get(f"/api/analyses/{mid}/1").status_code == 404


def test_errors_are_reported_not_swallowed(tmp_path):
    f = tmp_path / "x.dem"; f.write_bytes(b"x")
    c = client(tmp_path, weak_opening_match())
    j = wait(c, c.post("/api/analyze", json={"path": str(f), "steamid": "nope"}).json()["job_id"])
    assert j["status"] == "error" and "nope" in j["error"]
    assert c.post("/api/explain", json={"finding": {}, "url": "http://127.0.0.1:9"}).status_code == 503



def test_3d_map_extraction_runs_in_background_and_is_cached(tmp_path, monkeypatch):
    from pathlib import Path

    from vodcoach import server

    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path / "app-data"))
    bundle = tmp_path / "bundle"
    extractor = bundle / "tools" / "source2viewer" / "Source2Viewer-CLI.exe"
    extractor.parent.mkdir(parents=True)
    extractor.write_bytes(b"test executable")
    monkeypatch.setattr(server.sys, "_MEIPASS", str(bundle), raising=False)

    game_root = tmp_path / "Counter-Strike Global Offensive"
    vpk = game_root / "game" / "csgo" / "maps" / "de_mirage.vpk"
    vpk.parent.mkdir(parents=True)
    vpk.write_bytes(b"map-vpk")
    (game_root / "game" / "csgo" / "gameinfo.gi").write_text("test gameinfo", encoding="utf-8")

    calls = []

    class FakeProcess:
        def __init__(self, args, **kwargs):
            import io
            self.stdout, self.stderr = io.BytesIO(), io.BytesIO()
            calls.append(args)
            cache = Path(args[args.index("-o") + 1])
            scene = cache / "maps" / "de_mirage.gltf"
            scene.parent.mkdir(parents=True, exist_ok=True)
            scene.write_text('{"asset":{"version":"2.0"},"scenes":[{"nodes":[0]}],"nodes":[{"mesh":0}],"meshes":[{"primitives":[{"attributes":{"POSITION":0,"TEXCOORD_0":1},"material":0}]}],"materials":[{"pbrMetallicRoughness":{"baseColorTexture":{"index":0}}}],"textures":[{"source":0}],"images":[{"uri":"data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="}]}', encoding="utf-8")
            self.returncode = 0

        def poll(self):
            return self.returncode

    monkeypatch.setattr(server.subprocess, "Popen", FakeProcess)
    c = TestClient(server.create_app(Store(tmp_path / "s.sqlite"), loader=lambda p: weak_opening_match()))
    response = c.post("/api/3d-viewer/map", json={
        "map_name": "de_mirage", "game_path": str(game_root)
    })
    assert response.status_code == 200
    started = response.json()
    assert started["status"] == "preparing"
    cache_key = started["job_id"]

    status = {}
    for _ in range(100):
        status = c.get(f"/api/3d-viewer/map/de_mirage/{cache_key}").json()
        if status["status"] in {"ready", "error"}:
            break
        time.sleep(0.02)
    assert status["status"] == "ready"
    assert status["url"].endswith("/maps/de_mirage.gltf")
    assert len(calls) == 1

    cached = c.post("/api/3d-viewer/map", json={
        "map_name": "de_mirage", "game_path": str(game_root)
    })
    assert cached.status_code == 200
    assert cached.json()["status"] == "ready"
    assert len(calls) == 1
    scene = tmp_path / "app-data/data/3d_maps/de_mirage" / cache_key / "maps/de_mirage.gltf"
    scene.write_text("{}", encoding="utf-8")
    assert c.get(f"/api/3d-viewer/map/de_mirage/{cache_key}").json()["status"] == "error"
    body = {"map_name": "de_mirage", "game_path": str(game_root)}
    assert c.post("/api/3d-viewer/map?status_only=true", json=body).json()["status"] == "error"
    assert c.post("/api/3d-viewer/map", json=body).json()["status"] == "preparing"
    for _ in range(100):
        if c.get(f"/api/3d-viewer/map/de_mirage/{cache_key}").json()["status"] == "ready":
            break
        time.sleep(0.02)
    assert len(calls) == 2
    repaired = c.get(f"/api/3d-viewer/map/de_mirage/{cache_key}").json()
    assert repaired["status"] == "ready" and repaired["cache_key"] != cache_key
    assert scene.read_text() == "{}"
    assert c.get(repaired["url"]).status_code == 200
    assert c.post("/api/3d-viewer/map?status_only=true", json=body).json() == repaired




def test_3d_map_status_reports_missing_job_instead_of_stalling(tmp_path):
    c = client(tmp_path, weak_opening_match())
    response = c.get("/api/3d-viewer/map/de_mirage/123-456")
    assert response.status_code == 200
    assert response.json()["status"] == "error"
    assert "Запросите карту повторно" in response.json()["error"]


def test_faceit_lookup_without_key_is_optional(tmp_path):
    c = client(tmp_path, weak_opening_match())
    response = c.post("/api/faceit/resolve", json={"steamids": ["76561198000000000"]})
    assert response.status_code == 200
    assert response.json() == {"configured": False, "players": {}}


def test_ollama_model_discovery_ignores_untrusted_request_url(tmp_path, monkeypatch):
    from vodcoach import server

    requested = {}
    monkeypatch.setattr(server.llm, "list_models", lambda url: requested.update(url=url) or {"available": True, "models": [], "error": None})
    response = client(tmp_path, weak_opening_match()).get(
        "/api/ollama/models?url=http://169.254.169.254/latest/meta-data/"
    )

    assert response.status_code == 200
    assert requested["url"] == "http://127.0.0.1:11434"


def test_3d_diagnostics_creates_temp_folder_for_compressed_demo(tmp_path, monkeypatch):
    import gzip
    from pathlib import Path

    from vodcoach import server

    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path / "home"))
    demo = tmp_path / "compressed.dem.gz"
    with gzip.open(demo, "wb") as stream:
        stream.write(b"valid demo bytes")

    observed = {}
    def fake_diagnose(path):
        observed["path"] = Path(path)
        observed["bytes"] = Path(path).read_bytes()
        return {"engine": "test", "frames": 0}

    monkeypatch.setattr(server, "diagnose_demo", fake_diagnose)
    response = client(tmp_path, weak_opening_match()).post(
        "/api/3d-viewer/diagnostics", json={"path": str(demo)}
    )

    assert response.status_code == 200
    assert observed["bytes"] == b"valid demo bytes"
    assert not observed["path"].exists()
    assert not list((tmp_path / "home" / "data" / "3d_replay").glob("crosscheck-*.dem"))

def test_3d_replay_is_persisted_by_analysis_match_id_and_reopens_without_demo(tmp_path, monkeypatch):
    import hashlib
    from pathlib import Path

    from vodcoach import server

    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path / "app-data"))
    bundle = tmp_path / "bundle"
    parser = bundle / "tools" / "cs2-replay-viewer" / ("cs2-parser.exe" if server.os.name == "nt" else "cs2-parser")
    parser.parent.mkdir(parents=True)
    parser.write_bytes(b"fake parser")
    monkeypatch.setattr(server.sys, "_MEIPASS", str(bundle), raising=False)

    demo = tmp_path / "match.dem"
    demo_bytes = b"stable demo content for replay identity"
    demo.write_bytes(demo_bytes)
    expected_match_id = hashlib.sha1(demo_bytes).hexdigest()[:16]

    other = tmp_path / "other.dem"
    other.write_bytes(b"second demo")
    concurrent = []

    class FakePopen:
        def __init__(self, args, **kwargs):
            import io
            import json

            self.args = args
            self.returncode = 0
            if str(other) in self.args:
                assert not concurrent, "A second parser started while one was active"
                # The worker holds the parser lock for another file. Cache reads
                # by source path must still succeed without releasing that lock.
                for path in (demo, other, other):
                    response = c.post("/api/3d-viewer/parse", json={"path": str(path)})
                    concurrent.append((response.status_code, response.headers.get("X-VOD-Replay-Cache")))
            output = Path(self.args[self.args.index("--output") + 1])
            output.write_bytes(b"protobuf replay bytes")
            self.stdout = io.BytesIO(json.dumps({
                "success": True, "path": str(output), "format": "v14",
                "dem_sha256": hashlib.sha256(Path(args[1]).read_bytes()).hexdigest(),
                "pb_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
            }).encode())
            self.stderr = io.BytesIO()

        def poll(self):
            return self.returncode

        def terminate(self):
            self.returncode = -1

        def kill(self):
            self.returncode = -9

        def wait(self, timeout=None):
            return self.returncode

    # _run_external_process is intentionally scoped inside create_app().
    # Exercise that real wrapper by replacing only its subprocess boundary.
    monkeypatch.setattr(server.subprocess, "Popen", FakePopen)
    history = Store(tmp_path / "store.sqlite")
    c = TestClient(server.create_app(history, loader=lambda p: weak_opening_match()))

    assert c.get("/api/3d-viewer/status").json()["parser"] is True
    parsed = c.post("/api/3d-viewer/parse", json={"path": str(demo)})
    assert parsed.status_code == 200
    assert parsed.content == b"protobuf replay bytes"
    assert parsed.headers["X-VOD-Match-ID"] == expected_match_id
    assert parsed.headers["X-VOD-Replay-Cache"] == "MISS"

    assert c.post("/api/3d-viewer/parse", json={"path": str(other)}).status_code == 200
    assert concurrent == [(200, "HIT"), (409, None), (409, None)]

    # First-time deep links carry both match_id and source path. If no cache
    # exists yet, the server must parse and verify the source instead of 404.
    cache_file = tmp_path / "app-data" / "data" / "3d_replay" / f"replay-{expected_match_id}-v14.bound.pb"
    legacy = cache_file.with_name(f"replay-{expected_match_id}-v7.pb")
    assert parsed.headers["X-VOD-Replay-Origin"] == "source-only"
    cache_file.rename(legacy)
    v8 = cache_file.with_name(f"replay-{expected_match_id}-v8.pb")
    v8.write_bytes(b"v8")
    assert c.get(f"/api/3d-viewer/replay/{expected_match_id}").content == b"v8"
    v8.unlink()
    offline = c.post("/api/3d-viewer/parse", json={"match_id": expected_match_id})
    assert offline.headers["X-VOD-Replay-Origin"] == "unverified"
    assert offline.content == parsed.content
    assert c.get(f"/api/3d-viewer/replay/{expected_match_id}").content == parsed.content
    history.db.execute("INSERT INTO analyses(match_id,steamid,source_path,payload) VALUES(?,?,?,?)",
                       (expected_match_id, "one", str(demo), "{}"))
    from_history = c.post("/api/3d-viewer/parse", json={"match_id": expected_match_id})
    assert from_history.status_code == 200 and from_history.headers["X-VOD-Replay-Cache"] == "MISS"
    cache_file.unlink()
    refreshed = c.get(f"/api/3d-viewer/replay/{expected_match_id}")
    assert refreshed.headers["X-VOD-Replay-Cache"] == "MISS"
    assert refreshed.headers["X-VOD-Replay-Version"] == "v14"
    assert refreshed.headers["X-VOD-Replay-Stale"] == "false"
    assert legacy.read_bytes() == parsed.content
    cache_file.unlink()
    first_deep_link = c.post("/api/3d-viewer/parse",
                             json={"match_id": expected_match_id, "path": str(demo)})
    assert first_deep_link.status_code == 200
    assert first_deep_link.headers["X-VOD-Match-ID"] == expected_match_id
    assert first_deep_link.headers["X-VOD-Replay-Cache"] == "MISS"

    mismatch = c.post("/api/3d-viewer/parse",
                      json={"match_id": "0" * 16, "path": str(demo)})
    assert mismatch.status_code == 409

    demo.unlink()
    reopened = c.get(f"/api/3d-viewer/replay/{expected_match_id}")
    assert reopened.status_code == 200
    assert reopened.headers["X-VOD-Replay-Origin"] == "report-set"
    assert reopened.content == b"protobuf replay bytes"
    assert reopened.headers["X-VOD-Replay-Cache"] == "HIT"

    reopened_via_post = c.post("/api/3d-viewer/parse", json={"match_id": expected_match_id})
    assert reopened_via_post.status_code == 200
    assert reopened_via_post.content == b"protobuf replay bytes"




def test_database_location_copies_sqlite_and_telemetry_and_requires_restart(tmp_path, monkeypatch):
    import sqlite3

    from vodcoach import server

    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path / "home"))
    app = server.create_app(Store(tmp_path / "current.sqlite"), loader=lambda p: weak_opening_match())
    c = TestClient(app)
    destination = tmp_path / "chosen-folder"
    response = c.post("/api/database/location", json={"path": str(destination)})
    assert response.status_code == 200
    payload = response.json()
    assert payload["restart_required"] is True
    target = destination / "vodcoach.sqlite"
    assert target.is_file()
    with sqlite3.connect(target) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert (destination / "vodcoach.sqlite.telemetry").is_dir()
    assert c.get("/api/settings").json()["database_path"] == str(target)



def test_demo_ai_cache_identity_requires_verified_match_id():
    from vodcoach.server import _demo_ai_cache_identity

    base = {"steamid": "76561198000000000", "map_name": "de_mirage"}
    assert _demo_ai_cache_identity(base, "deepseek", "deepseek-flash") is None
    assert _demo_ai_cache_identity(
        {**base, "match_id": "match-a"}, "deepseek", "deepseek-flash"
    ) != _demo_ai_cache_identity(
        {**base, "match_id": "match-b"}, "deepseek", "deepseek-flash"
    )
    match = {**base, "match_id": "match-a"}
    assert _demo_ai_cache_identity(match, "deepseek", "deepseek-flash") != _demo_ai_cache_identity(
        {**match, "round_roles": {"1": "anchor"}}, "deepseek", "deepseek-flash"
    )


def test_3d_voice_cache_reopens_without_source_or_extractor(tmp_path, monkeypatch):
    import json
    from pathlib import Path

    from vodcoach import server

    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path / "app-data"))
    match_id = "0123456789abcdef"
    steam_id = "76561198000000000"
    app = server.create_app(Store(tmp_path / "store.sqlite"), loader=lambda p: weak_opening_match())
    root = Path(server.ensure_dirs()["data"]) / "3d_voice" / match_id
    root.mkdir(parents=True)
    import wave
    with wave.open(str(root / f"{steam_id}.wav"), "wb") as stream:
        stream.setparams((1, 1, 8000, 0, "NONE", "NONE"))
        stream.writeframes(b"0" * 64)
    (root / "complete.json").write_text(json.dumps([steam_id]), encoding="utf-8")

    response = TestClient(app).post("/api/3d-viewer/voice", json={"match_id": match_id})

    assert response.status_code == 200
    assert response.json() == {
        "match_id": match_id,
        "status": "ready",
        "tracks": [{"steam_id": steam_id, "url": f"/api/3d-viewer/voice/{match_id}/{steam_id}"}],
    }
    audio = TestClient(app).get(f"/api/3d-viewer/voice/{match_id}/{steam_id}")
    assert audio.status_code == 200
    assert audio.content.startswith(b"RIFF")


def test_3d_voice_cache_reports_empty_completed_extraction_without_source(tmp_path, monkeypatch):
    import json

    from vodcoach import server

    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path / "app-data"))
    match_id = "0123456789abcdef"
    app = server.create_app(Store(tmp_path / "store.sqlite"), loader=lambda p: weak_opening_match())
    root = server.ensure_dirs()["data"] / "3d_voice" / match_id
    root.mkdir(parents=True)
    (root / "complete.json").write_text(json.dumps([]), encoding="utf-8")

    response = TestClient(app).post("/api/3d-viewer/voice", json={"match_id": match_id})

    assert response.status_code == 200
    assert response.json() == {"match_id": match_id, "status": "no_voice", "tracks": []}


def test_3d_voice_without_cache_requires_source_demo(tmp_path, monkeypatch):
    from vodcoach import server

    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path / "app-data"))
    app = server.create_app(Store(tmp_path / "store.sqlite"), loader=lambda p: weak_opening_match())

    response = TestClient(app).post(
        "/api/3d-viewer/voice", json={"match_id": "0123456789abcdef"}
    )

    assert response.status_code == 200
    assert response.json() == {"match_id": "0123456789abcdef", "status": "source_missing", "tracks": []}




def test_voice_rejects_uncommitted_and_corrupt_generations(tmp_path, monkeypatch):
    from vodcoach import server

    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path))
    mid, sid = "0123456789abcdef", "76561198000000000"
    with TestClient(create_app(Store(tmp_path / "s.sqlite"))) as client:
        root = server.ensure_dirs()["data"] / "3d_voice" / mid
        root.mkdir(parents=True)
        (root / f"{sid}.wav").write_bytes(b"RIFF" + b"0" * 64)
        for marker in (None, "", "[", "{}", "[1]", '["bad"]', f'["{sid}"]'):
            if marker is not None:
                (root / "complete.json").write_text(marker, encoding="utf-8")
            assert client.post("/api/3d-viewer/voice", json={"match_id": mid}).status_code == 409
            assert client.get(f"/api/3d-viewer/voice/{mid}/{sid}").status_code == 404


def test_voice_publication_barrier_and_retry(tmp_path, monkeypatch):
    import hashlib
    import threading
    import wave
    from concurrent.futures import ThreadPoolExecutor
    from pathlib import Path

    from vodcoach import server

    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path))
    demo = tmp_path / "sample.dem"
    demo.write_bytes(b"fixture")
    mid = hashlib.sha1(demo.read_bytes()).hexdigest()[:16]
    sid = "76561198000000000"
    data = server.ensure_dirs()["data"]
    root = data / "3d_voice" / mid

    extractor = data / "voice-extractor" / "csgove.exe"
    extractor.parent.mkdir()
    extractor.touch()
    publishing, resume = threading.Event(), threading.Event()

    def extract(args):
        path = Path(args[args.index("-output") + 1]) / f"{sid}.wav"
        with wave.open(str(path), "wb") as stream:
            stream.setparams((1, 1, 8000, 0, "NONE", "NONE"))
            stream.writeframes(b"0" * 64)


    original = Path.rename

    def publish(path, dest):
        if dest == root:
            assert (path / "complete.json").exists()
            publishing.set()
            assert resume.wait(10)
        return original(path, dest)

    monkeypatch.setattr(Path, "rename", publish)
    class Process:
        def __init__(self, args, **kwargs):
            import io
            self.stdout, self.stderr = io.BytesIO(), io.BytesIO()
            extract(args)
            self.returncode = 0

        def poll(self):
            return self.returncode

    monkeypatch.setattr(server.subprocess, "Popen", Process)
    with TestClient(create_app(Store(tmp_path / "s.sqlite"))) as client, ThreadPoolExecutor(1) as pool:
        url = "/api/3d-viewer/voice"
        request = pool.submit(client.post, url, json={"match_id": mid, "path": str(demo)})
        try:
            assert publishing.wait(5)
            assert client.post(url, json={"match_id": mid, "path": str(demo)}).status_code == 409
            assert client.get(f"{url}/{mid}/{sid}").status_code == 404
            assert client.post(url, json={"match_id": mid}).json()["status"] == "source_missing"
        finally:
            resume.set()
        assert request.result().json()["status"] == "ready"
        assert client.get(f"{url}/{mid}/{sid}").status_code == 200
        assert client.post(url, json={"match_id": mid}).json()["status"] == "ready"


def test_shutdown_stops_coach_workers_and_game_path_is_explicit(tmp_path, monkeypatch):
    from vodcoach import server

    closed = []
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path))
    monkeypatch.setattr(server.CoachLibrary, "shutdown", lambda self: closed.append(True))
    with TestClient(create_app(Store(tmp_path / "s.sqlite"))) as client:
        response = client.post("/api/3d-viewer/map", json={"map_name": "de_missing_fixture"})
        assert response.status_code == 404 and response.headers["X-Map-Error"] == "game-path"
        invalid = client.post("/api/3d-viewer/map", json={"map_name": ""})
        assert "X-Map-Error" not in invalid.headers
    assert closed == [True]

def test_offline_replay_versions(tmp_path, monkeypatch):
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path / "home"))
    client = TestClient(create_app(Store(tmp_path / "store.sqlite")))
    directory = tmp_path / "home" / "data" / "3d_replay"
    directory.mkdir(parents=True, exist_ok=True)
    mid = "1234567890abcdef"

    def path(v):
        return directory / f"replay-{mid}-v{v}.pb"

    def verify(expected):
        for response in (
            client.get(f"/api/3d-viewer/replay/{mid}"),
            client.post("/api/3d-viewer/parse", json={"match_id": mid}),
            client.post("/api/3d-viewer/parse", json={"match_id": mid, "path": str(tmp_path / "gone.dem")}),
        ):
            if expected is None:
                assert response.status_code == 404
                continue
            assert response.status_code == 200 and response.content == str(expected).encode()
            assert response.headers["X-VOD-Replay-Version"] == f"v{expected}"
            assert response.headers["X-VOD-Replay-Stale"] == str(expected < 14).lower()
            assert response.headers["X-VOD-Replay-Cache"] == "HIT"
            assert response.headers["X-VOD-Match-ID"] == mid

    verify(None)
    path(14).touch()
    path(6).write_bytes(b"unsupported")
    verify(None)
    for version in range(7, 15):
        path(version).write_bytes(str(version).encode())
        verify(version)
        path(version).unlink()
    for version in range(7, 15):
        path(version).write_bytes(str(version).encode())
        verify(version)
    path(14).write_bytes(b"")
    verify(13)
    assert all(path(v).read_bytes() == str(v).encode() for v in range(7, 14))


def test_statistics_revision_reimport(tmp_path):
    from vodcoach.engine import ANALYSIS_VERSION, analyze

    store = Store(tmp_path / "history.sqlite")
    match = weak_opening_match()
    old = analyze(match, "1").to_dict()
    mid = old["match_id"]
    demo = tmp_path / "match.dem"
    old.update(analysis_version=2, personal_stats={"adr": 999, "kd": 99})
    store.save(old, str(demo))
    store.save(analyze(match, "2").to_dict())
    with store.db:
        store.db.execute("CREATE TABLE private_notes(match_id TEXT, note TEXT)")
        store.db.execute("INSERT INTO private_notes VALUES(?, 'keep')", (mid,))
    c = TestClient(create_app(store, loader=lambda p: match))

    def history():
        rows = c.get("/api/analyses").json()
        assert len(rows) == 2
        return next(r for r in rows if r["steamid"] == "1")

    url = f"/api/analyses/{mid}/1"
    assert history()["version"] == 2 and not history()["source_available"]
    assert c.get(url).json()["personal_stats"]["adr"] == 999
    demo.write_bytes(b"fixture")
    assert history()["source_available"]
    req = {"path": str(demo), "steamid": "1", "role": "rifler", "team": False}
    assert wait(c, c.post("/api/analyze", json=req).json()["job_id"])["status"] == "done"
    row = history()
    report = c.get(url).json()
    assert row["version"] == report["analysis_version"] == ANALYSIS_VERSION == 5
    assert row["adr"] == report["personal_stats"]["adr"] != 999
    assert row["kd"] == report["personal_stats"]["kd"] != 99
    assert store.db.execute("SELECT note FROM private_notes WHERE match_id=?", (mid,)).fetchone()[0] == "keep"


def test_ai_cache_tracks_revision_and_statistics(tmp_path):
    from unittest.mock import Mock

    from vodcoach.ai_cache import AICache
    from vodcoach.server import _demo_ai_cache_identity

    cache = AICache(tmp_path / "ai.sqlite")
    compute = Mock(return_value={"text": "test"})
    data = {"match_id": "m", "steamid": "1", "analysis_version": 2, "personal_stats": {"adr": 80}}

    def cached():
        key = _demo_ai_cache_identity(data, "mock", "mock")
        return cache.get_or_compute("demo", key, compute)[1]

    assert not cached() and cached()
    data["analysis_version"] = 3
    assert not cached()
    data["personal_stats"]["adr"] = 81
    assert not cached()
    data["player_stats"] = {"1": {"kast": 75.5}}
    assert not cached() and cached()
    assert compute.call_count == 4


def test_job_overview_stream_is_one_verified_revision_and_full_response(tmp_path, monkeypatch):
    import gzip
    import json

    from fake_loaders import _match

    from vodcoach import server

    demo = tmp_path / "stream.dem"
    demo.write_bytes(b"test")
    match = _match()
    match.players["1"]["name"] = "Игрок 🎮"
    match.raw_events = [{"tick": 1500, "fields": {"id": 2**64 - 1}}]
    match.map_snapshots = [
        {"steamid": "1", "round": r, "tick": tick, "side": side, "x": 1.5, "y": 2.0}
        for r, tick, side in [(1, 1400, "T"), (1, 1200, "CT"), (1, 1200, "T"), (2, 11100, "CT")]
    ]
    store = Store(tmp_path / "s.sqlite")
    c = TestClient(create_app(store, loader=lambda _: match))
    stream = {"Accept": server.OVERVIEW_STREAM}

    def run(sid):
        job = c.post("/api/analyze", json={"path": str(demo), "steamid": sid}).json()["job_id"]
        assert wait(c, job)["status"] == "done"
        return f"/api/jobs/{job}/result"

    a = run("1")
    original = c.get(a)
    assert original.headers["content-type"] == "application/json"
    reads = []
    hydrate = store._hydrate

    def audited(*args, **kwargs):
        reads.append(1)
        return hydrate(*args, **kwargs)

    monkeypatch.setattr(store, "_hydrate", audited)
    for i, encoding in enumerate(("gzip", "identity"), 1):
        response = c.get(a, headers={**stream, "Accept-Encoding": encoding})
        assert len(reads) == i and response.headers["content-type"] == server.OVERVIEW_STREAM
        context = response.headers["X-VOD-Report-Context"]
        assert context != original.headers["X-VOD-Report-Context"]
        assert context.encode() not in response.content
        check = c.get(f"/api/analyses/{match.match_id}/1", headers={"X-VOD-Report-Context": context})
        assert check.json() == {"context": "unverified"} and len(reads) == i
        assert response.headers.get("content-encoding", "identity") == encoding
        assert "no-store" in response.headers["cache-control"]
        first, full = response.content.split(b"\n", 1)
        assert full == original.content and json.loads(full)["result"]["raw_events"] == match.raw_events
        data = json.loads(first)
        assert data["job_id"] == a.split("/")[3]
        assert [(v["round"], v["tick"], v["side"], v["count"]) for v in data["votes"]] == [
            (1, 1200, "CT", 1), (1, 1200, "T", 2), (2, 11100, "CT", 1)]
        overview = data["overview"]
        assert overview["players"]["1"]["name"] == "Игрок 🎮"
        assert not {"map_snapshots", "raw_events", "local_coach", "source_path"} & overview.keys()
        for key in ("players", "rounds", "kills", "player_stats", "item_events"):
            assert overview[key] == original.json()["result"][key]
    b = run("2")
    new_a = run("1")
    assert c.get(a, headers=stream).status_code == 409
    for url, sid in [(b, "2"), (new_a, "1")]:
        first, full = c.get(url, headers=stream).content.split(b"\n", 1)
        assert json.loads(first)["overview"]["steamid"] == sid == json.loads(full)["result"]["steamid"]

    row = store.db.execute("SELECT payload FROM analyses WHERE steamid='1'").fetchone()
    path = store.telemetry_dir / json.loads(row["payload"])["_telemetry_file"]
    good = path.read_bytes()
    changed = json.loads(gzip.decompress(good))
    changed["map_snapshots"][0]["tick"] += 1
    for damaged in (good[:-5], gzip.compress(json.dumps(changed).encode())):
        path.write_bytes(damaged)
        r = c.get(new_a, headers=stream)
        assert r.status_code == 409 and set(r.json()) == {"detail"}
        assert c.get(new_a).json()["result"]["timeline"]["unavailable"] == "telemetry_sidecar"
    path.write_bytes(good)
    assert c.get(new_a, headers=stream).status_code == 200
    store.delete("m1", "1")
    assert c.get(new_a, headers=stream).status_code == 409


def test_overview_falls_back_for_incomplete_or_oversized_projection():
    from vodcoach.server import ANALYSIS_VERSION, _overview_line

    sample = {"steamid": "1", "round": 1, "tick": 1, "side": "T"}
    report = {"analysis_version": ANALYSIS_VERSION, "map_snapshots": [sample],
              "rounds": [{"round": 1}], "players": {"1": {}}, "kills": []}
    assert _overview_line(report, "job")
    for change in ({"analysis_version": 0}, {"timeline": {"status": "partial"}},
                   {"map_snapshots": []}, {"map_snapshots": [{**sample, "tick": None}]},
                   {"map_snapshots": [{**sample, "round": r} for r in range(4097)]},
                   {"warnings": ["x" * 1024 * 1024]}):
        assert _overview_line({**report, **change}, "job") is None


def test_verified_report_stream_roundtrip_and_strict_fallback(monkeypatch):
    import json

    import pytest

    from vodcoach import server

    report = {"player_name": "Игрок 🎮\n台", "frames": [
        {"id": 2**100 + 5, "x": -0.0, "y": 1e-7, "z": 1.2345678901234567},
        {"tick": 0, "active": False, "missing": None},
    ]}
    first = b'{"job_id":"one"}\n'
    expected = server.JSONResponse({"result": report}).body
    for encoder in (server._to_json, None):
        monkeypatch.setattr(server, "_to_json", encoder)
        header, full = server._report_stream(first, report)
        assert header == first and b"\n" not in full
        assert server.JSONResponse(json.loads(full)).body == expected
        for value in (float("nan"), float("inf"), -float("inf")):
            with pytest.raises(ValueError):
                server._report_bytes({"frame": [value]})
        assert json.loads(server._report_bytes({"name": "Infinity NaN"})) == {"result": {"name": "Infinity NaN"}}


def test_history_keeps_exact_board_damage_separate_from_rounded_adr(tmp_path):
    from vodcoach.engine import analyze

    store = Store(tmp_path / "history.sqlite")
    report = analyze(weak_opening_match(), "1").to_dict()
    stats = report["personal_stats"]
    stats.update(adr=94.0, adr_source="scoreboard", damage_total=1881, rounds_played=20)
    store.save(report)
    row, = store.list_analyses()
    assert (row["adr"], row["adr_damage"], row["adr_rounds"]) == (94, 1881, 20)
    stats["adr_source"] = "parser_stats"
    store.save(report)
    assert store.list_analyses()[0]["adr_damage"] is None


def test_history_revision_pins_player_and_payload_even_same_timestamp(tmp_path, monkeypatch):
    from vodcoach.engine import analyze

    store = Store(tmp_path / "history.sqlite")
    match = weak_opening_match()
    first = analyze(match, "1").to_dict()
    first["analysis_version"] = 2
    store.save(first)
    store.save(analyze(match, "2").to_dict())
    client = TestClient(create_app(store))
    listing = client.get("/api/analyses")
    assert "no-store" in listing.headers["cache-control"]
    rows = {row["steamid"]: row for row in listing.json()}
    url = f"/api/analyses/{match.match_id}/"
    tag = '"' + rows["1"]["revision"] + '"'
    headers = {"If-Match": tag}
    old = client.get(url + "1", headers=headers)
    assert old.json()["analysis_version"] == 2 and old.headers["etag"] == tag
    assert old.headers["X-VOD-Report-Context"]
    assert client.get(url + "2", headers=headers).status_code == 412
    assert client.get(url + "1", headers={"If-Match": "*"}).status_code == 412
    with store.db:
        store.db.execute("UPDATE analyses SET payload=json_set(payload,'$.analysis_version',3) WHERE steamid='1'")
    assert client.get(url + "1").json()["analysis_version"] == 3
    new = {row["steamid"]: row for row in client.get("/api/analyses").json()}
    assert new["1"]["analyzed_at"] == rows["1"]["analyzed_at"]
    assert new["2"]["revision"] == rows["2"]["revision"]
    assert new["1"]["revision"] != rows["1"]["revision"]
    with monkeypatch.context() as patch:
        patch.setattr(store, "_hydrate", lambda _: (_ for _ in ()).throw(AssertionError("stale read")))
        assert client.get(url + "1", headers=headers).status_code == 412
        assert client.delete(url + "1", headers=headers).status_code == 412
    fresh = {"If-Match": '"' + new["1"]["revision"] + '"'}
    assert client.get(url + "1", headers=fresh).json()["steamid"] == "1"
    assert client.delete(url + "1", headers=fresh).status_code == 200
    assert client.get(url + "1", headers=fresh).status_code == 412
    assert client.get(url + "2").json()["steamid"] == "2"
