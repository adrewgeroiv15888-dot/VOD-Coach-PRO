import subprocess
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_viewmodel import _game, _model

from vodcoach import viewmodel as vm
from vodcoach.replay_cache import export_cache_key
from vodcoach.server import create_app
from vodcoach.store import Store


def test_catalogue_actions_and_paths():
    assert vm.canonical("weapon_taser") == vm.canonical("Zeus x27") == "zeus x27"
    assert vm.canonical("Elite") == vm.canonical("Dual Berettas") == "dual berettas"
    assert vm.actions("dual berettas") == ("idle", "draw", "reload")
    assert vm.actions("zeus x27") == ("idle", "draw", "shoot1")
    assert vm.clip_path("g3sg1", "idle").endswith("/idle1_g3sg1.vnmclip_c")
    for item in [
        "c4",
        "he grenade",
        "incendiary grenade",
        "flashbang",
        "molotov",
        "smoke grenade",
        "knife",
    ]:
        assert vm.actions(item) == ("idle", "draw")
    assert (
        vm.clip_path("c4", "draw")
        == "animation/anims/viewmodel/equipment/c4/draw_c4.vnmclip_c"
    )
    assert vm.clip_path("dual berettas", "reload").endswith(
        "/pistol_elite/reload_elite.vnmclip_c"
    )
    assert vm.clip_path("zeus x27", "shoot1").endswith(
        "/pistol_taser/shoot1_taser.vnmclip_c"
    )


def test_read_only_plan_and_pinned_cache(tmp_path, monkeypatch):
    body = _game(tmp_path, monkeypatch)
    pak = Path(body["game_path"]) / "game/csgo/pak01_dir.vpk"
    identity = export_cache_key(pak)
    root = tmp_path / "home/data"
    cache = vm.asset_folder(root, identity)
    req = {
        **body,
        "weapons": [
            "AWP",
            "weapon_awp",
            "Zeus x27",
            "taser",
            "C4",
            "AUG",
            "elite",
            "unknown",
        ],
        "effects": ["step", "bomb", "ak47"],
    }
    url = "/api/3d-viewer/asset-plan"

    def forbidden(*args, **kwargs):
        pytest.fail("unexpected extraction")

    monkeypatch.setattr(subprocess, "Popen", forbidden)
    monkeypatch.setattr(vm, "prepare", forbidden)
    with TestClient(create_app(Store(tmp_path / "db"))) as c:

        def plan():
            r = c.post(url, json=req).json()
            assert r["identity"] == identity and len(r["items"]) == 9
            return {i["key"]: i["status"] for i in r["items"]}

        assert plan()["awp"] == "missing" and not cache.exists()
        cache.parent.mkdir(parents=True, exist_ok=True)
        _model(cache, False)
        assert plan()["awp"] == "partial"
        revision = tmp_path / "next"
        _model(revision, True)
        current = vm.publish(cache, revision, "snip_awp")
        with wave.open(str(cache / "step.wav"), "wb") as w:
            w.setparams((1, 2, 8000, 0, "NONE", ""))
            w.writeframes(bytes(32))
        (cache / "ak47.wav").write_bytes(b"bad")
        assert plan() == {
            "awp": "ready",
            "zeus x27": "missing",
            "dual berettas": "missing",
            "c4": "missing",
            "aug": "unsupported",
            "unknown": "unsupported",
            "step": "ready",
            "bomb": "unsupported",
            "ak47": "invalid",
        }
        for route, key in [("effect", "step"), ("viewmodel", "awp")]:
            payload = {**body, "weapon": key, "extract": True, "identity": identity}
            endpoint = "/api/3d-viewer/" + route
            assert c.post(endpoint, json=payload).json()["status"] == "ready"
            assert (
                c.post(endpoint, json={**payload, "identity": "obsolete"}).status_code
                == 409
            )
        assert c.post(url, json={**req, "effects": ["step"] * 97}).status_code == 400
        assert c.post(url, json={**req, "weapons": ["../awp"]}).status_code == 400
        assert vm.revision(root, cache, "snip_awp") == current
        assert vm.read_manifest(cache, "awp")["missing"] == ["reload"]
        pak.write_bytes(b"new game build")
        assert c.post(endpoint, json=payload).status_code == 409
        pak.unlink()
        assert c.post(url, json=req).json()["items"][0]["status"] == "unknown"


def test_auto_steam_plan_pins_agents_without_export(tmp_path, monkeypatch):
    body = _game(tmp_path, monkeypatch)
    root = Path(body["game_path"])
    monkeypatch.setattr("vodcoach.replay_cache.steam_cs2_candidates", lambda: [root])
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("unexpected CLI"))
    req = {"map_name": "de_nuke", "game_path": ""}
    with TestClient(create_app(Store(tmp_path / "db"))) as c:
        plan = c.post("/api/3d-viewer/asset-plan", json=dict(req, weapons=["AWP"], effects=[]))
        identity = plan.json()["identity"]
        # A bad explicit path must not silently select the valid auto-detected library.
        wrong = dict(req, game_path=str(tmp_path / "unrelated"))
        bad = c.post("/api/3d-viewer/map?status_only=true", json=wrong)
        assert bad.status_code == 404 and bad.headers["X-Map-Error"] == "game-path"
        pak = root / "game/csgo/pak01_dir.vpk"
        assert identity == export_cache_key(pak)
        pak.write_bytes(b"changed installation")
        r = c.post("/api/3d-viewer/agents", json=dict(req, identity=identity, extract=True))
        assert r.status_code == 409


def test_custom_steam_drive_and_separate_library(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from vodcoach import replay_cache

    steam = tmp_path / "custom-steam"
    (steam / "steamapps").mkdir(parents=True)
    library = tmp_path / "games"
    (steam / "steamapps/libraryfolders.vdf").write_text(
        f'"path" "{library.as_posix()}"\n"path" "//remote/share"\n"path" "relative"',
        encoding="utf-8",
    )
    monkeypatch.setattr(replay_cache, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(replay_cache, "_steam_registry_root", lambda: steam)
    roots = replay_cache.steam_cs2_candidates()
    assert library / "steamapps/common/Counter-Strike Global Offensive" in roots
    assert not any("remote/share" in p.as_posix() or not p.is_absolute() for p in roots)


def test_incomplete_agent_profile(tmp_path, monkeypatch):
    body = _game(tmp_path, monkeypatch)
    pak = Path(body["game_path"]) / "game/csgo/pak01_dir.vpk"
    cache = vm.asset_folder(tmp_path / "home/data", export_cache_key(pak))
    cache.mkdir(parents=True)
    (cache / "ct.current").write_text("../other")
    with TestClient(create_app()) as c:
        result = c.post("/api/3d-viewer/agents", json=body).json()
        assert not result["available"] and not result["models"]
        assert "не прошли проверку" in result["warnings"][0]
        assert "нет модели" in result["warnings"][1]
        pak.unlink()
        assert c.post("/api/3d-viewer/agents", json=body).status_code == 404
        plan = c.post("/api/3d-viewer/asset-plan", json=dict(body, weapons=[], effects=[])).json()
        assert plan["identity"] is None and "pak01_dir.vpk" in plan["detail"]


def test_ready_agents_reused_and_bound_to_loaded_map(tmp_path, monkeypatch):
    import json
    import struct

    body = _game(tmp_path, monkeypatch)
    cs = Path(body["game_path"]) / "game/csgo"
    asset = cs / "maps/de_nuke.vpk"
    body["map_key"] = export_cache_key(asset) + "-r1"
    identity = export_cache_key(cs / "pak01_dir.vpk")
    cache = vm.asset_folder(tmp_path / "home/data", identity)
    cache.mkdir(parents=True)
    clips = [{"name": name, "channels": [{}]} for name in ("idle_rifle", "run_n_rifle")]
    chunk = json.dumps({"meshes": [{}], "animations": clips}).encode()
    for side in ("ct", "t"):
        (cache / f"{side}.glb").write_bytes(
            struct.pack("<4sIIII", b"glTF", 2, 20 + len(chunk), len(chunk), 0x4E4F534A) + chunk
        )
    monkeypatch.setattr(vm, "vpk_entries", lambda *a: pytest.fail("unnecessary extraction"))
    with TestClient(create_app()) as c:
        req = dict(body, identity=identity, extract=True)
        for _ in range(2):
            result = c.post("/api/3d-viewer/agents", json=req).json()
            assert set(result["models"]) == {"ct", "t"}
            assert len(result["warnings"]) == 2
        asset.write_bytes(b"changed map")
        for endpoint in ("agents", "viewmodel"):
            assert c.post("/api/3d-viewer/" + endpoint, json=req).status_code == 409
        plan = c.post("/api/3d-viewer/asset-plan", json=dict(body, weapons=["awp"], effects=[])).json()
        assert plan["identity"] is None and "3D" in plan["detail"]

def test_usp_uses_own_graph_not_p2000():
    for action in ("idle", "draw", "shoot1", "reload"):
        assert vm.clip_path("usp-s", action) == (
            f"animation/anims/viewmodel/pistol/_default_pistol/{action}_pistol.vnmclip_c"
        )
        assert vm.clip_path("p2000", action).endswith(f"/pistol_hkp2000/{action}_hkp.vnmclip_c")


@pytest.mark.parametrize("name,folder,model", [
    ("C4", "c4", "c4"),
    ("Flashbang", "grenade/flashbang", "flashbang"),
    ("HE Grenade", "grenade/hegrenade", "hegrenade"),
    ("Incendiary Grenade", "grenade/incendiary", "incendiarygrenade"),
    ("Molotov", "grenade/molotov", "molotov"),
])
def test_equipment_only_offers_draw_and_idle(tmp_path, monkeypatch, name, folder, model):
    import json

    body = {**_game(tmp_path, monkeypatch), "weapon": name}
    key = vm.canonical(name)
    assert vm.WEAPONS[key][:2] == (folder, model)
    calls = []

    def export(weapon, pak, stage, cli, run):
        calls.append(weapon)
        data = _model(stage, True)
        data["model"] = model
        data["clips"] = {a: data["clips"][a] for a in ("idle", "draw")}
        (stage / "snip_awp.glb").rename(stage / (model + ".glb"))
        (stage / (model + ".v2.json")).write_text(json.dumps(data))
        return vm.read_manifest(stage, weapon)

    monkeypatch.setattr(vm, "prepare", export)
    url = "/api/3d-viewer/viewmodel"
    with TestClient(create_app(Store(tmp_path / "db"))) as client:
        plan = client.post("/api/3d-viewer/asset-plan", json={**body, "weapons": [name], "effects": []}).json()
        assert plan["items"][0]["selectable"]
        assert client.post(url, json=body).status_code == 404 and not calls
        for _ in range(2):
            item = client.post(url, json={**body, "identity": plan["identity"], "extract": True}).json()
            assert item["status"] == "partial" and not item["selectable"]
        assert calls == [key]
        result = client.post(url, json=body).json()
        assert result["model"] == model and result["limitation"]
        assert set(result["clips"]) == {"idle", "draw"}
        assert client.get(result["base"] + model + ".glb").status_code == 200


@pytest.mark.parametrize("route", ["effect", "agents"])
def test_export_does_not_block_published_models_but_serializes_cli(tmp_path, monkeypatch, route):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    body = _game(tmp_path, monkeypatch)
    cs = Path(body["game_path"]) / "game/csgo"
    body["map_key"] = export_cache_key(cs / "maps/de_nuke.vpk") + "-r1"
    key = export_cache_key(cs / "pak01_dir.vpk")
    cache = vm.asset_folder(tmp_path / "home/data", key)
    cache.mkdir(parents=True)
    for tag in ("snip_awp", "ct"):
        stage = tmp_path / tag
        _model(stage, True)
        if tag == "ct":
            (stage / "snip_awp.glb").rename(stage / "ct.glb")
        vm.publish(cache, stage, tag)

    exporting = threading.Event()
    release = threading.Event()
    inspected = threading.Event()

    def hold_export(*args):
        exporting.set()
        assert release.wait(15)
        raise ValueError("fixture")

    def inspect(*args):
        inspected.set()
        return {}

    monkeypatch.setattr(vm, "sound_sample" if route == "effect" else "vpk_entries", hold_export)
    monkeypatch.setattr(vm, "inventory", inspect)
    api = "/api/3d-viewer/"
    with TestClient(create_app()) as c, ThreadPoolExecutor(4) as pool:
        request = dict(body, weapon="step", extract=True, identity=key)
        write = pool.submit(c.post, api + route, json=request)
        try:
            assert exporting.wait(5)
            listing = pool.submit(c.post, api + "viewmodel?inspect_only=true", json=body)
            pov = pool.submit(c.post, api + "viewmodel", json=body)
            agents = pool.submit(c.post, api + "agents", json=body)
            assert pov.result(timeout=5).json()["model"] == "snip_awp"
            assert set(agents.result(timeout=5).json()["models"]) == {"ct"}
            assert c.post(api + "viewmodel", json=dict(body, weapon="AK-47")).status_code == 404
            assert c.post(api + "agents", json=dict(body, identity="v4-" + "0" * 20)).status_code == 409
            if route == "agents":
                assert c.post(api + route, json=request).status_code == 409
            assert not inspected.is_set()
        finally:
            release.set()
        assert write.result().status_code == 422
        assert listing.result().status_code == 200 and inspected.is_set()


def test_auto_preparation_requires_loaded_map_and_complete_local_installation(tmp_path, monkeypatch):
    body = _game(tmp_path, monkeypatch)
    game = Path(body["game_path"]) / "game"
    map_file = game / "csgo/maps/de_nuke.vpk"
    req = dict(body, weapons=["Glock-18", "USP-S"], effects=["glock", "usps", "step"])
    with TestClient(create_app(Store(tmp_path / "db"))) as client:
        def plan(**kwargs):
            return client.post("/api/3d-viewer/asset-plan", json=dict(req, **kwargs)).json()

        key = export_cache_key(map_file)
        incomplete = plan(map_key=key)
        assert not incomplete["auto_ready"] and "cs2.exe" in incomplete["detail"]
        engine = game / "bin/win64/cs2.exe"
        engine.parent.mkdir(parents=True)
        engine.write_bytes(b"fixture")
        assert not plan()["auto_ready"]
        assert not plan(map_key="stale")["auto_ready"]
        verified = plan(map_key=key)
        assert verified["auto_ready"]
        assert verified["identity"] == export_cache_key(game / "csgo/pak01_dir.vpk")
        assert [item["key"] for item in verified["items"]] == ["glock-18", "usp-s", "glock", "usps", "step"]
        (game / "csgo/gameinfo.gi").unlink()
        assert not plan(map_key=key)["auto_ready"]
        (game / "csgo/pak01_dir.vpk").unlink()
        missing = plan(map_key=key)
        assert not missing["auto_ready"] and "pak01_dir.vpk" in missing["detail"]


def test_explorer_game_folder_roundtrip_and_warm_map(tmp_path, monkeypatch):
    from test_tactical_refresh import export

    body = _game(tmp_path, monkeypatch)
    root = Path(body["game_path"])
    game = root / "game"
    (game / "cs2.sh").touch()
    name = body["map_name"]
    key = export_cache_key(game / "csgo/maps" / f"{name}.vpk")
    export(tmp_path / "home/data/3d_maps" / name, key)
    quoted = f' "{root}" '
    with TestClient(create_app(Store(tmp_path / "db"))) as client:
        save = "/api/cs2/installation"
        lookup = "/api/3d-viewer/map"
        plan = "/api/3d-viewer/asset-plan"
        # A missing saved path must not suppress explicit selection.
        client.put("/api/settings", json={"cs2_game_path": str(tmp_path / "gone")})
        assert client.post(lookup, json={"map_name": name, "game_path": quoted}).json()["status"] == "ready"
        assert client.get("/api/settings").json()["cs2_game_path"] == str(root.resolve())
        assert client.post(save, json={"path": quoted}).json()["root"] == str(root.resolve())
        assert client.put("/api/settings", json={"cs2_game_path": quoted}).json()["cs2_game_path"] == str(root)
        assert client.post(lookup, json={"map_name": name}).json()["cache_key"] == key
        request = {"map_name": name, "map_key": key, "weapons": ["AWP"], "effects": ["step"]}
        saved = client.post(plan, json=request).json()
        assert saved["auto_ready"] and saved["identity"]
        assert client.post(plan, json=dict(request, game_path=quoted)).json() == saved
        for invalid in ['""', '"relative"', '"//network/share"', r'"\\host\game"', f'"{root}', f'"{root}" extra']:
            assert client.post(save, json={"path": invalid}).status_code == 400
            assert client.put("/api/settings", json={"cs2_game_path": invalid}).status_code == 400
            assert client.post(lookup, json={"map_name": name, "game_path": invalid}).status_code == 400
            assert not client.post(plan, json=dict(request, game_path=invalid)).json()["auto_ready"]
        assert client.post(save, json={"path": ""}).status_code == 400
        assert client.post(save, json={"path": f'"{root / "missing"}"'}).status_code == 404
        assert client.get("/api/settings").json()["cs2_game_path"] == str(root)
