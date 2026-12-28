import math

import pytest
from fastapi.testclient import TestClient

from vodcoach.server import create_app
from vodcoach.store import Store
from vodcoach.viewmodel import decode, rotation


@pytest.mark.parametrize("index", range(4))
def test_largest_component(index):
    q = rotation([16384 | ((index >> 1) << 15), 16384 | ((index & 1) << 15), 16384])
    assert q[index] > 0.9999
    assert math.isclose(sum(v * v for v in q), 1)


def test_clip_offsets_are_words_and_ignore_secondary_skeleton():
    data = """m_flDuration = 1.0
m_compressedPoseData = #[ 00 00 00 00 00 00 ff ff 00 00 ff ff ]
m_compressedPoseOffsets = [ 0, 3, ]
m_translationRangeX =
m_flRangeStart = 0
m_flRangeLength = 1
m_flRangeStart = 2
m_flRangeLength = 1
m_flRangeStart = 3
m_flRangeLength = 4
m_nTrackReadOffset = 0
m_constantRotation = [0,0,0,1]
m_bIsTranslationStatic = false
m_secondaryAnimations = [ m_translationRangeX = 0 ]
"""
    result = decode(data, ["wpn"])
    assert result["frames"] == [[0, 2, 3, 0, 0, 0, 1], [1, 2, 7, 0, 0, 0, 1]]
    with pytest.raises(ValueError):
        decode(data, ["wpn", "another"])


def test_viewmodel_paths_are_closed(tmp_path, monkeypatch):
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path))
    with TestClient(create_app(Store(tmp_path / "store.sqlite"))) as client:
        for weapon in ("../../secrets", "*", "ct.glb"):
            response = client.post(
                "/api/3d-viewer/viewmodel",
                json={"weapon": weapon, "map_name": "de_nuke"},
            )
            assert response.status_code == 400
        base = "/api/3d-viewer/agents/v4-" + "0" * 20 + "/"
        assert client.get(base + "rif_arbitrary.glb").status_code == 400
        assert client.get(base + "arms.glb").status_code == 404


def _game(tmp_path, monkeypatch):
    from vodcoach import server

    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path / "home"))
    cli = tmp_path / "bundle/tools/source2viewer/Source2Viewer-CLI.exe"
    cli.parent.mkdir(parents=True)
    cli.write_bytes(b"fixture")
    monkeypatch.setattr(server.sys, "_MEIPASS", str(tmp_path / "bundle"), raising=False)
    root = tmp_path / "SteamLibrary/steamapps/common/Counter-Strike Global Offensive"
    cs = root / "game/csgo"
    (cs / "maps").mkdir(parents=True)
    for name in ("gameinfo.gi", "pak01_dir.vpk", "maps/de_nuke.vpk"):
        (cs / name).write_bytes(b"fixture")
    return {"map_name": "de_nuke", "game_path": str(root), "weapon": "awp"}


def _model(stage, complete):
    import json
    import struct

    from vodcoach import viewmodel as vm

    stage.mkdir()
    chunk = json.dumps({"meshes": [{}], "images": [{"uri": "local.png"}]}).encode()
    for key in ("arms", "snip_awp"):
        (stage / f"{key}.glb").write_bytes(
            struct.pack("<4sIIII", b"glTF", 2, 20 + len(chunk), len(chunk), 0x4E4F534A) + chunk)
    (stage / "local.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    clip = {"duration": 0, "frames": [[0] * 7]}
    manifest = {"model": "snip_awp", "names": ["wpn"],
                "clips": {a: clip for a in vm.actions("awp") if complete or a != "reload"}}
    (stage / "snip_awp.v2.json").write_text(json.dumps(manifest), encoding="utf-8")
    return vm.read_manifest(stage, "awp")


def test_opt_in_pov_failure_retry_and_offline_switch(tmp_path, monkeypatch):
    from vodcoach import viewmodel as vm

    body = _game(tmp_path, monkeypatch)
    calls = []

    def export(weapon, pak, stage, cli, run):
        calls.append(weapon)
        result = _model(stage, len(calls) > 1)
        if len(calls) == 2:
            raise OSError("disk full")
        return result

    monkeypatch.setattr(vm, "prepare", export)
    with TestClient(create_app(Store(tmp_path / "db.sqlite"))) as c:
        url = "/api/3d-viewer/viewmodel"
        assert c.post(url, json=body).status_code == 404 and not calls
        first = c.post(url, json={**body, "extract": True}).json()
        assert first["missing"] == ["reload"]
        for file in ("arms.glb", "snip_awp.glb", "local.png"):
            assert c.get(first["base"] + file).status_code == 200
        assert c.post(url, json={**body, "extract": True}).status_code == 422
        assert c.post(url, json=body).json() == first
        assert c.post(url, json={**body, "weapon": "AK-47"}).status_code == 404
        fresh = c.post(url, json={**body, "extract": True}).json()
        assert fresh["base"] != first["base"] and not fresh["missing"]
        assert c.post(url, json=body).json() == fresh
        assert c.get(first["base"] + "arms.glb").status_code == 200
        assert len(calls) == 3
        assert c.post(url, json={**body, "game_path": "//host/share"}).status_code == 400
        assert c.post("/api/3d-viewer/effect", json=body).status_code == 400
        assert c.post("/api/3d-viewer/effect", json={**body, "extract": True, "weapon": "../x"}).status_code == 400


def test_reject_unsafe_and_corrupt_assets(tmp_path):
    import json

    from vodcoach import viewmodel as vm

    stage = tmp_path / "assets"
    _model(stage, True)
    manifest = stage / "snip_awp.v2.json"
    payload = json.loads(manifest.read_text())
    payload["clips"]["idle"]["frames"][0].pop()
    manifest.write_text(json.dumps(payload))
    with pytest.raises(ValueError):
        vm.read_manifest(stage, "awp")
    with pytest.raises(ValueError):
        vm.local_file(stage, "../secret", 99)
    with pytest.raises(ValueError):
        vm.local_file(stage, "arms.glb", 8)
    (stage / "local.png").unlink()
    with pytest.raises(ValueError):
        vm.geometry(stage, "arms.glb")


def test_effect_exact_vpk_filter_pcm_retry(tmp_path):
    import wave
    from pathlib import Path
    from subprocess import CompletedProcess

    from vodcoach import viewmodel as vm

    calls = []
    selected = "sounds/weapons/ak47/ak47_01.vsnd_c"

    def run(args, **kw):
        calls.append(args)
        if "-l" in args:
            return CompletedProcess(args, 0, "\n".join(
                f"{p} CRC:00ab size:64" for p in (selected, "sounds/music/track.vsnd_c",
                                                 "sounds/weapons/ak47/../x.vsnd_c", "sounds/weapons/ak47/reload.vsnd_c")), "")
        assert args[args.index("-f")+1] == selected
        out = Path(args[args.index("-o")+1])
        if len(calls) == 2:
            out.write_bytes(b"")
        else:
            with wave.open(str(out), "wb") as stream:
                stream.setparams((1, 2, 8000, 0, "NONE", ""))
                stream.writeframes(bytes(32))
        return CompletedProcess(args, 0, "", "")

    args = ("ak47", tmp_path / "pak01_dir.vpk", tmp_path, tmp_path / "cli.exe", run)
    with pytest.raises(ValueError):
        vm.sound_sample(*args)
    assert not (tmp_path / "ak47.wav").exists()
    assert vm.sound_sample(*args).read_bytes().startswith(b"RIFF")
    assert vm.sound_sample(*args).is_file() and len(calls) == 4
