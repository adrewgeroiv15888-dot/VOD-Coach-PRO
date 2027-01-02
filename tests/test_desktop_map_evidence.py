import hashlib
import json
import subprocess
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vodcoach import map_diagnostics, map_instances, replay_cache, server
from vodcoach.store import Store


def sample():
    return {
        "Revision": "a" * 64,
        "Headers": 10,
        "PhysBlocks": 1,
        "EntityData": 1,
        "NodeData": 2,
        "Problems": 0,
        "TextureLines": 2,
        "Matched": 1,
        "Unresolved": 1,
        "WorldStatus": "observed_lines",
        "Fields": {"m_worldLightingInfo": 1},
        "extra": "private",
    }


def installation(tmp_path, monkeypatch):
    root = tmp_path / "private"
    maps = root / "game/csgo/maps"
    maps.mkdir(parents=True)
    (maps.parent / "gameinfo.gi").touch()
    (maps.parents[1] / "cs2.sh").touch()
    for name in ("de_mirage", "de_private", "de_split_001", "other"):
        (maps / (name + ".vpk")).write_bytes(b"fixture")
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path))
    monkeypatch.setattr(server.sys, "_MEIPASS", str(tmp_path), raising=False)
    tool = replay_cache.source2viewer_executable()
    tool.parent.mkdir(parents=True)
    tool.write_bytes(b"fixture")
    tool.with_name("aq-map-probe.exe").write_bytes(b"fixture")
    return root, tool


def test_saved_installation_only(tmp_path, monkeypatch):
    root, tool = installation(tmp_path, monkeypatch)
    calls = []

    # Intercept only the child and its pipe reader. Keep the actual command,
    # route, saved root, process limits and report projection under test.
    class Child:
        def __init__(self, args, **kwargs):
            calls.append(args)
            assert kwargs["cwd"] == str(tool.parent) and kwargs["stdin"] == subprocess.DEVNULL
            assert args[0] == str(tool.with_name("aq-map-probe.exe"))
            assert Path(args[1]).parent == root / "game/csgo/maps"
            assert args[2] == hashlib.sha256(tool.read_bytes()).hexdigest()
            self.returncode = 0

        def poll(self):
            return 0

    monkeypatch.setattr(server.subprocess, "Popen", Child)
    monkeypatch.setattr(server.asset_limits, "collect", lambda *a: (json.dumps(sample()), ""))
    url = "/api/cs2/map-evidence"
    headers = {"X-Aqviro-Local": "map-evidence"}
    with TestClient(server.create_app(Store(tmp_path / "s.db"), loader=lambda p: None)) as client:
        assert client.post(url).status_code == 403
        assert client.post(url, headers={**headers, "sec-fetch-site": "cross-site"}).status_code == 403
        assert client.post(url, headers=headers).status_code == 400
        assert client.post("/api/cs2/installation", json={"path": str(root)}).status_code == 200
        r = client.post(url, headers=headers, json={"path": "other", "tool": "other"})
        assert r.status_code == 200 and "no-store" in r.headers["cache-control"]
        assert "private" not in r.text and len(calls) == 2
        rows = r.json()["maps"]
        assert [m["map"] for m in rows] == ["de_mirage", "local-002"]
        assert all(
            m["world_rerl_local_lines"] == 1 and m["Atlas"] == m["InstanceBinding"] == "unknown" for m in rows
        )


def test_pairing_and_mutations(tmp_path, monkeypatch):
    root, tool = installation(tmp_path, monkeypatch)
    data = tmp_path / "data"
    vpk = root / "game/csgo/maps/de_mirage.vpk"
    folder = data / "3d_maps/de_mirage" / replay_cache.export_cache_key(vpk)
    (folder / "maps").mkdir(parents=True)
    (folder / ".extraction-complete").write_bytes(b"de_mirage")
    visual = folder / "maps/de_mirage.gltf"
    physics = folder / "maps/de_mirage_physics.gltf"
    visual.write_bytes(
        b'{"asset":{"version":"2.0"},"meshes":[{"primitives":[{"attributes":{"TEXCOORD_1":1}}]}]}'
    )
    physics.write_bytes(b'{"asset":{"version":"2.0"},"nodes":[],"scenes":[{"nodes":[]}]}')
    (folder / map_instances.FILENAME).write_bytes(
        map_instances.encode(
            "a" * 64,
            hashlib.sha256(visual.read_bytes()).hexdigest(),
            {"private": "raw"},
            {"gltf_sha256": hashlib.sha256(physics.read_bytes()).hexdigest()},
        )
    )

    def scan(**changes):
        def run(args, **kwargs):
            return subprocess.CompletedProcess(args, 0, json.dumps({**sample(), **changes}))

        return map_diagnostics.collect(root, data, tool, run, threading.Event())["maps"][0]

    row = scan()
    assert row["physics"] == row["visual"] == "manifest_digest_match"
    assert row["texcoord1_declared"] == 1 and row["UVBinding"] == row["ColliderBinding"] == "unknown"
    assert "private" not in str(row)
    assert scan(Revision="b" * 64)["visual"] == "revision_mismatch"
    physics.write_bytes(b"changed")
    assert scan()["physics"] == "digest_mismatch"
    visual.write_bytes(b"changed")
    assert scan()["visual"] == "digest_mismatch"
    assert scan(Fields={"private": 1})["world"] == "unavailable"
    assert scan(Matched=-1)["world"] == "unavailable"
    assert scan(Revision="private")["world"] == "unavailable"
    missing = scan(WorldStatus="tool_failed", Fields=None)
    assert "world_rerl_local_lines" not in missing and missing["world"] == "tool_failed"
    stopped = threading.Event()
    stopped.set()
    with pytest.raises((ValueError, server.asset_limits.AssetLimit)):
        map_diagnostics.collect(root, data, tool, None, stopped)
