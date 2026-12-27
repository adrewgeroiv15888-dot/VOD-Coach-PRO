import json
import sys

import pytest
from fastapi.testclient import TestClient

from vodcoach.replay_cache import current_scene, export_cache_key
from vodcoach.server import create_app
from vodcoach.settings import Settings
from vodcoach.store import Store


@pytest.fixture
def local(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("VODCOACH_HOME", str(home))
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    exe = tmp_path / "tools/source2viewer/Source2Viewer-CLI.exe"
    exe.parent.mkdir(parents=True)
    exe.touch()
    vpk = tmp_path / "game/csgo/maps/de_nuke.vpk"
    vpk.parent.mkdir(parents=True)
    vpk.touch()
    (vpk.parents[1] / "gameinfo.gi").touch()
    Settings(home / "settings.json").update({"cs2_game_path": str(tmp_path)})
    store = Store(tmp_path / "db.sqlite")
    return store, TestClient(create_app(store)), home / "data/3d_maps/de_nuke", vpk


def export(root, key):
    scene = root / key / "maps/de_nuke.gltf"
    scene.parent.mkdir(parents=True)
    (root / key / ".extraction-complete").write_text("de_nuke")
    (scene.parent / "tile.png").write_bytes(b"fixture")
    scene.write_text(
        json.dumps(
            {
                "asset": {"version": "2.0"},
                "scenes": [{"nodes": [0]}],
                "nodes": [{"mesh": 0}],
                "meshes": [
                    {
                        "primitives": [
                            {
                                "material": 0,
                                "attributes": {"POSITION": 0, "TEXCOORD_0": 1},
                            }
                        ]
                    }
                ],
                "images": [{"uri": "tile.png"}],
                "textures": [{"source": 0}],
                "materials": [
                    {"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}
                ],
            }
        )
    )
    return scene


def test_exact_current_export_only(local):
    _, client, root, vpk = local
    assert current_scene("de_nuke") is None
    old = export(root, export_cache_key(vpk))
    assert current_scene("de_nuke") == old
    vpk.write_bytes(b"new")
    assert current_scene("de_nuke") is None
    key = export_cache_key(vpk)
    scene = export(root, key)
    assert current_scene("de_nuke") == scene
    status = client.post(
        "/api/3d-viewer/map?status_only=true", json={"map_name": "de_nuke"}
    ).json()
    assert status["cache_key"] == key
    scene.write_text("{}")
    assert current_scene("de_nuke") is None and old.is_file()


@pytest.mark.parametrize("available", [False, True])
def test_refresh_only_one_saved_player(local, tmp_path, available, monkeypatch):
    store, client, root, vpk = local
    demo = tmp_path / "original.dem"
    if available:
        demo.write_bytes(b"not parseable")
    report = {
        "match_id": "mid",
        "steamid": "p",
        "player_name": "P",
        "map_name": "de_nuke",
        "role_used": "awp",
        "team_analysis": False,
        "findings": [],
        "tick_rate": 64,
        "rounds": [{"round": 1, "player_side": "CT", "start_tick": 0, "end_tick": 300}],
        "map_snapshots": [
            {
                "steamid": sid,
                "side": team,
                "tick": 96,
                "round": 1,
                "x": x,
                "y": 0,
                "z": 0,
                "is_alive": True,
                "eye": [x, 0, 64],
                "view_recorded": True,
                "yaw": 0,
                "pitch": 0,
                "flash_active": False,
            }
            for sid, team, x in [("p", "CT", 0), ("a", "CT", 1), ("e", "T", 100)]
        ],
        "kills": [
            {
                "round": 1,
                "tick": 100,
                "attacker": "e",
                "victim": "p",
                "attacker_side": "T",
                "victim_side": "CT",
            }
        ],
        "smoke_effects": [],
        "notes": ["keep"],
        "tactical_episodes": [],
        "timeline": {},
        "observations": [],
        "postplants": [],
    }
    for mid, sid in [("mid", "p"), ("mid", "a"), ("other", "p")]:
        store.save(dict(report, match_id=mid, steamid=sid), str(demo))

    def rows():
        return {
            (r["match_id"], r["steamid"]): dict(r)
            for r in store.db.execute("SELECT * FROM analyses")
        }

    before = rows()
    key = export_cache_key(vpk)
    url = "/api/analyses/mid/p/tactics?cache_key="
    assert client.post(url + key).status_code == 409
    export(root, key)
    assert client.post(url + "old").status_code == 409
    assert rows() == before
    monkeypatch.setattr(
        "vodcoach.analyzers.trade_line.probe", lambda name, rays: (key, [False])
    )
    assert client.post(url + key).status_code == 200
    after = rows()
    old = before.pop(("mid", "p"))
    new = after.pop(("mid", "p"))
    assert before == after
    a, b = json.loads(old.pop("payload")), json.loads(new.pop("payload"))
    assert old == new and a["_telemetry_file"] == b["_telemetry_file"]
    saved = client.get("/api/analyses/mid/p").json()
    assert saved["notes"] == ["keep"] and saved["tactical_map_key"] == key
    assert (
        saved["tactical_episodes"][0]["evidence"]["trade_line"]["geometry"]
        == "no_hit_partial"
    )
    assert not store.commit_tactics("mid", "p", "{}", [], key)
    report.pop("smoke_effects")
    store.save(report, str(demo))
    assert client.post(url + key).status_code == 422
