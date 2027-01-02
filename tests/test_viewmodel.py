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


def test_effect_exact_vpk_filter_pcm_retry(tmp_path, monkeypatch):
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

    cache = tmp_path / "3d_agents" / "test"
    cache.mkdir(parents=True)
    args = ("ak47", tmp_path / "pak01_dir.vpk", cache, tmp_path / "cli.exe", run)
    with pytest.raises(ValueError):
        vm.sound_sample(*args)
    assert not (cache / "ak47.wav").exists()
    assert vm.sound_sample(*args).read_bytes().startswith(b"RIFF")
    monkeypatch.setattr(vm.asset_limits, "CACHE_BYTES", 1)
    assert vm.sound_sample(*args).is_file() and len(calls) == 4


@pytest.mark.parametrize("failure", ["stdout", "stderr", "stage", "disk", "timeout", "cache"])
def test_export_guard_kills_child_preserves_revision_and_allows_retry(tmp_path, monkeypatch, failure):
    import subprocess
    import sys

    from vodcoach import asset_limits as limits
    from vodcoach import viewmodel as vm

    body = _game(tmp_path, monkeypatch)
    root = tmp_path / "home/data/3d_agents"
    monkeypatch.setattr(limits, "MODEL_BYTES", 8192)
    monkeypatch.setattr(limits, "LOG_BYTES", 1024)
    monkeypatch.setattr(limits, "POLL_SECONDS", .02)
    original_disk = limits.require_disk
    original_popen = subprocess.Popen
    children = []

    def launch(*args, **kwargs):
        proc = original_popen(*args, **kwargs)
        children.append(proc)
        return proc

    def disk(folder, incoming):
        if failure == "disk" and (folder / "export/probe").exists():
            raise OSError("no space")
        original_disk(folder, incoming)

    mode = "initial"

    def export(weapon, pak, stage, cli, run):
        if mode != "fail":
            return _model(stage, mode == "retry")
        stage.mkdir()
        script = {
            "stage": "open('probe','wb').write(b'x'*8193)",
            "disk": "open('probe','wb').close()",
            "stdout": "os.write(1,b'x'*4096)",
            "stderr": "os.write(2,b'x'*4096)",
            "timeout": "pass",
            "cache": "raise AssertionError",
        }[failure]
        run([sys.executable, "-c", "import os,time;" + script + ";time.sleep(4)"],
            cwd=stage, timeout=.2 if failure == "timeout" else 2)
        pytest.fail("unbounded process was accepted")

    monkeypatch.setattr(limits, "require_disk", disk)
    monkeypatch.setattr(vm, "prepare", export)
    url = "/api/3d-viewer/viewmodel"
    with TestClient(create_app(Store(tmp_path / "db.sqlite"))) as c:
        first = c.post(url, json={**body, "extract": True}).json()
        marker = next(root.glob("*/*.current"))
        before = marker.read_bytes()
        files = set(root.rglob("*"))
        mode = "fail"
        if failure == "cache":
            monkeypatch.setattr(limits, "CACHE_BYTES", 512)
        with monkeypatch.context() as patch:
            patch.setattr(subprocess, "Popen", launch)
            failed = c.post(url, json={**body, "extract": True})
        assert failed.status_code == 422
        expected = {"stage": "Временный", "disk": "места", "cache": "кэша", "timeout": "время"}
        assert expected.get(failure, failure) in failed.json()["detail"]
        assert len(children) == int(failure != "cache")
        assert all(p.poll() is not None and p.stdout.closed and p.stderr.closed for p in children)
        assert marker.read_bytes() == before and set(root.rglob("*")) == files
        assert c.post(url, json=body).json() == first
        assert c.get(first["base"] + "arms.glb").status_code == 200
        mode = "retry"
        monkeypatch.setattr(limits, "CACHE_BYTES", 1 << 20)
        assert c.post(url, json={**body, "extract": True}).json()["missing"] == []


def test_cumulative_budget_rechecked_before_publication(tmp_path, monkeypatch):
    from vodcoach import asset_limits as limits

    monkeypatch.setattr(limits, "CACHE_BYTES", 4096)
    cache = tmp_path / "3d_agents/key"
    temp = cache / "stage"
    temp.mkdir(parents=True)
    guard = limits.ExportBudget(cache, temp, 1024)
    (temp / "model").write_bytes(bytes(1024))
    guard.check()
    (cache / "another").write_bytes(bytes(3100))
    with pytest.raises(limits.AssetLimit, match="кэша"):
        guard.finish()
    assert (cache / "another").exists()


def test_shutdown_and_list_output_are_bounded(tmp_path, monkeypatch):
    import subprocess
    import sys
    import threading

    from vodcoach import asset_limits as limits

    monkeypatch.setattr(limits, "LIST_BYTES", 512)
    stop = threading.Event()
    for cancel in (False, True):
        args = [sys.executable, "-c", "import os,time;os.write(1,b'a'*1024);time.sleep(4)", "-l"]
        with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0) as proc:
            if cancel:
                stop.set()
            with pytest.raises(limits.AssetLimit, match="закрытии" if cancel else "stdout"):
                limits.collect(proc, args, 2, stop)
            assert proc.poll() is not None
    cache = tmp_path / "assets/revision"
    stage = cache / "stage"
    stage.mkdir(parents=True)
    guard = limits.ExportBudget(cache, stage, 1024, stop)
    with pytest.raises(limits.AssetLimit, match="закрытии"):
        guard.finish()


@pytest.mark.parametrize("route", ["agents", "effect"])
def test_agent_and_sound_stop_before_retry(tmp_path, monkeypatch, route):
    import subprocess
    import sys
    from pathlib import Path

    from vodcoach import asset_limits as limits
    from vodcoach import viewmodel as vm

    body = {**_game(tmp_path, monkeypatch), "extract": True, "weapon": "ak47"}
    monkeypatch.setattr(limits, "MODEL_BYTES", 2048)
    monkeypatch.setattr(limits, "EFFECT_BYTES", 2048)
    original = subprocess.Popen
    calls = []

    def launch(args, **kw):
        file = Path(args[args.index("-o") + 1])
        calls.append(file)
        return original([sys.executable, "-c", "import sys,time;open(sys.argv[1],'wb').write(bytes(3000));time.sleep(4)",
                         str(file)], **kw)

    def entries(cli, pak, filters, run):
        name = "sounds/weapons/ak47/ak47_01.vsnd_c" if route == "effect" else filters[0]
        return {name: 64}

    monkeypatch.setattr(vm, "vpk_entries", entries)
    with TestClient(create_app(Store(tmp_path / "db.sqlite"))) as c:
        with monkeypatch.context() as patch:
            patch.setattr(subprocess, "Popen", launch)
            for _ in range(2):
                response = c.post("/api/3d-viewer/" + route, json=body)
                assert response.status_code == 422 and "Временный" in response.json()["detail"]
        assert len(calls) == 2 and all(not p.parent.exists() for p in calls)
        assert not list((tmp_path / "home/data/3d_agents").rglob("*.current"))


def test_bounded_data_preserves_both_streams_and_checks_fast_exit(monkeypatch):
    import subprocess
    import sys
    import threading

    from vodcoach import asset_limits as limits

    monkeypatch.setattr(limits, "DATA_BYTES", 131072)
    monkeypatch.setattr(limits, "LOG_BYTES", 131072)
    for count in (131072, 131073):
        script = f"import sys;sys.stderr.buffer.write(b'e'*131072);sys.stdout.buffer.write(b'a'*{count})"
        args = [sys.executable, "-c", script, "--block", "DATA"]
        with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0) as proc:
            if count > limits.DATA_BYTES:
                with pytest.raises(limits.AssetLimit, match="stdout"):
                    limits.collect(proc, args, 3, threading.Event())
            else:
                assert limits.collect(proc, args, 3, threading.Event()) == ("a"*count, "e"*131072)


def test_readonly_effects_restart_and_identity(tmp_path, monkeypatch):
    import base64
    import subprocess
    import wave
    from pathlib import Path

    from vodcoach import viewmodel as vm
    from vodcoach.replay_cache import export_cache_key

    body = _game(tmp_path, monkeypatch)
    pak = Path(body["game_path"]) / "game/csgo/pak01_dir.vpk"
    cache = vm.asset_folder(tmp_path / "home/data", export_cache_key(pak))
    cache.mkdir(parents=True)
    file = cache / "awp.wav"
    with wave.open(str(file), "wb") as wav:
        wav.setparams((1, 2, 8000, 0, "NONE", ""))
        wav.writeframes(bytes(32))
    original = file.read_bytes()
    (cache / "step.wav").write_bytes(original[:-4])
    url = "/api/3d-viewer/effects/cache"
    body.update(keys=["step", "awp", "ak47", "other", "awp"], extract=True)
    monkeypatch.setattr(vm, "sound_sample", lambda *a: pytest.fail("unexpected export"))
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("unexpected process"))

    def client():
        return TestClient(create_app(Store(tmp_path / "db.sqlite")))

    for _ in range(2):
        with client() as c:
            r = c.post(url, json=body)
            assert r.headers["cache-control"] == "no-store"
            assert r.json() == {"awp": {"pcm": base64.b64encode(original).decode()},
                                "step": "corrupt", "ak47": "missing", "other": "unsupported"}
            for invalid in [["../awp"], ["awp"] * 33]:
                assert c.post(url, json={**body, "keys": invalid}).status_code == 400
    with monkeypatch.context() as profile:
        profile.setenv("VODCOACH_HOME", str(tmp_path / "other"))
        with client() as c:
            assert c.post(url, json=body).json()["awp"] == "missing"
    pak.write_bytes(b"changed installation")
    with client() as c:
        assert c.post(url, json=body).json()["awp"] == "missing"
    assert list(cache.parent.iterdir()) == [cache]
    assert file.read_bytes() == original


def test_mirage_rifle_clips_match_distinct_viewmodel_graphs():
    from vodcoach import viewmodel as vm

    for name, folder, suffix in (
        ("AK-47", "rifle_ak", "ak"),
        ("M4A1", "_default_rifle", "rifle"),
        ("M4A1-S", "_default_rifle", "rifle"),
        ("M4A4", "rifle_m4a4", "m4a4"),
    ):
        for action in ("idle", "draw", "shoot1", "reload"):
            assert vm.clip_path(vm.canonical(name), action) == (
                f"animation/anims/viewmodel/rifle/{folder}/{action}_{suffix}.vnmclip_c"
            )


@pytest.mark.parametrize("name,key,model,other_key,other_model", [
    ("M4A1", "m4a1-s", "rif_m4a1_silencer", "m4a4", "rif_m4a4"),
    ("USP-S", "usp-s", "pist_usp_silencer", "p2000", "pist_hkp2000"),
])
def test_old_clips_require_opt_in_rebuild_without_replacing_other_model(
    tmp_path, monkeypatch, name, key, model, other_key, other_model
):
    import json
    from pathlib import Path

    from vodcoach import viewmodel as vm
    from vodcoach.replay_cache import export_cache_key

    body = {**_game(tmp_path, monkeypatch), "weapon": name}
    identity = export_cache_key(Path(body["game_path"]) / "game/csgo/pak01_dir.vpk")
    root = tmp_path / "home/data"
    cache = vm.asset_folder(root, identity)
    cache.mkdir(parents=True)
    filename = model + ".v2.json"

    def seed(folder, sources=None, tag=model):
        data = _model(folder, True)
        data["model"] = tag
        if sources:
            data["clip_sources"] = {a: vm.clip_path(sources, a) for a in data["clips"]}
        (folder / "snip_awp.glb").rename(folder / (tag + ".glb"))
        (folder / (tag + ".v2.json")).write_text(json.dumps(data))

    other = tmp_path / "other"
    seed(other, tag=other_model)
    other_revision = vm.publish(cache, other, other_model)
    legacy = tmp_path / "old"
    seed(legacy)
    old = vm.publish(cache, legacy, model)
    original = (old / filename).read_bytes()
    calls = []

    def export(weapon, pak, stage, cli, run):
        calls.append(weapon)
        seed(stage, weapon)
        return vm.read_manifest(stage, weapon)

    monkeypatch.setattr(vm, "prepare", export)
    url = "/api/3d-viewer/viewmodel"
    req = {**body, "identity": identity, "extract": True}
    with TestClient(create_app(Store(tmp_path / "db.sqlite"))) as c:
        plan = c.post("/api/3d-viewer/asset-plan", json={**body, "weapons": [name], "effects": []})
        item = plan.json()["items"][0]
        assert item["status"] == "missing" and item["selectable"]
        assert c.post(url, json=body).status_code == 404 and not calls
        for _ in range(2):
            item = c.post(url, json=req).json()
            assert item["status"] == "partial" and not item["selectable"]
        assert calls == [key]
        response = c.post(url, json=body).json()
        assert response["model"] == model and "clip_sources" not in response
        assert (old / filename).read_bytes() == original
        assert vm.revision(root, cache, other_model) == other_revision
        assert c.post(url, json={**body, "weapon": other_key}).json()["model"] == other_model
        wrong = tmp_path / "wrong"
        seed(wrong, other_key)
        vm.publish(cache, wrong, model)
        assert c.post(url, json=body).status_code == 404


@pytest.mark.parametrize("key,folder,stem,variants", [
    ("glock", "glock18", "glock_", "2"),
    ("galilar", "galilar", "galil_", "1"),
    ("usp", "usp", "usp_unsilenced_", "123"),
    ("usps", "usp", "usp_", "123"),
    ("m4a4", "m4a1", "m4a1_", "12"),
    ("m4a1", "m4a1", "m4a1_", "1234"),
    ("m4a1s", "m4a1", "m4a1_silencer_", "1"),
    ("hegrenade", "hegrenade", "hegrenade_detonate_", "23"),
])
def test_weapon_event_filters_and_untrusted_legacy_cache(tmp_path, key, folder, stem, variants):
    import re
    import wave
    import zlib
    from subprocess import CompletedProcess

    from vodcoach import viewmodel as vm

    prefix, pattern = vm.EFFECTS[key]
    allowed = re.compile(re.escape(prefix) + pattern + r"\.vsnd_c")
    for number in range(10):
        name = f"sounds/weapons/{folder}/{stem}0{number}.vsnd_c"
        assert bool(allowed.fullmatch(name)) == (str(number) in variants)
    cache = tmp_path / "assets" / "revision"
    cache.mkdir(parents=True)
    # A valid but unversioned WAV must not bypass the new event filter.
    with wave.open(str(cache / (key + ".wav")), "wb") as old:
        old.setparams((1, 2, 44100, 0, "NONE", ""))
        old.writeframes(bytes(40))
    wrong = ["glock18/glock_01", "glock/glock_02", "galilar/galilar_01",
             "m4a1/m4a1_05", "m4a4/m4a4_01", "usp/usp_04", "hegrenade/hegrenade_detonate_01",
             "hegrenade/hegrenade_explode", "smokegrenade/smoke_emit", "glock18/../glock18/glock_02"]
    if key in ("m4a4", "m4a1"):
        wrong.append("m4a1/m4a1_silencer_01")
    if key == "m4a4":
        wrong.append("m4a1/m4a1_03")
    if key == "m4a1s":
        wrong.append("m4a1/m4a1_01")
    if key in ("usp", "usps"):
        wrong.append("usp/usp_01" if key == "usp" else "usp/usp_unsilenced_01")

    # Match Source2Viewer's ten hexadecimal CRC digits and decimal byte count.
    dummy = bytes(4096)
    suffix = f"CRC:{zlib.crc32(dummy):010x} size:{len(dummy)}"

    def list_only(args, **kwargs):
        assert "-l" in args and args[-1] == prefix
        rows = [f"sounds/weapons/{path}.vsnd_c {suffix}" for path in wrong]
        return CompletedProcess(args, 0, "\n".join(rows), "")

    parsed = vm.vpk_entries(tmp_path / "cli", tmp_path / "pak01_dir.vpk", [prefix], list_only)
    assert parsed == {f"sounds/weapons/{path}.vsnd_c": len(dummy) for path in wrong if ".." not in path}
    assert any(name.startswith(prefix) for name in parsed)
    with pytest.raises(ValueError, match="VSND"):
        vm.sound_sample(key, tmp_path / "pak01_dir.vpk", cache, tmp_path / "cli", list_only)
    assert not (cache / vm.effect_filename(key)).exists()


def test_effect_extraction_record_is_local_and_bound_to_response(tmp_path, monkeypatch):
    import base64
    import hashlib
    import json
    import wave
    from pathlib import Path
    from subprocess import CompletedProcess

    from vodcoach import viewmodel as vm
    from vodcoach.replay_cache import export_cache_key

    body = _game(tmp_path, monkeypatch)
    pak = Path(body["game_path"]) / "game/csgo/pak01_dir.vpk"
    cache = vm.asset_folder(tmp_path / "home/data", export_cache_key(pak))
    selected = []
    members = ["weapons/glock18/glock_02", "weapons/usp/usp_03", "weapons/usp/usp_unsilenced_02",
               "weapons/usp/usp_01", "player/footsteps/dirt_01"]

    def run(args, **kwargs):
        if "-l" in args:
            rows = [f"sounds/{name}.vsnd_c CRC:abcd size:512" for name in members]
            return CompletedProcess(args, 0, "\n".join(rows), "")
        selected.append(args[args.index("-f") + 1])
        with wave.open(args[args.index("-o") + 1], "wb") as stream:
            stream.setparams((1, 2, 8000, 0, "NONE", ""))
            stream.writeframes(bytes(32))
        return CompletedProcess(args, 0, "", "")

    sample = vm.sound_sample

    def local_sample(key, pak, cache, cli, runner, shutdown, revision):
        return sample(key, pak, cache, cli, run, shutdown, revision)

    monkeypatch.setattr(vm, "sound_sample", local_sample)
    expected = {"glock": "glock_02", "usp": "usp_unsilenced_02", "usps": "usp_01", "step": "representative"}
    with TestClient(create_app(Store(tmp_path / "db.sqlite"))) as client:
        def extract(key):
            return client.post("/api/3d-viewer/effect", json={**body, "weapon": key, "extract": True})

        def read():
            return client.post("/api/3d-viewer/effects/cache", json={**body, "keys": list(expected)}).json()

        for key in expected:
            assert extract(key).status_code == 200
            target = cache / vm.effect_filename(key)
            record = json.loads(target.with_name(target.name + ".source.json").read_bytes())
            assert record["member"] == selected[-1]
            assert record["revision"] == cache.name and record["key"] == key and record["version"] == 1
            assert record["wav_sha256"] == hashlib.sha256(target.read_bytes()).hexdigest()
            assert str(tmp_path) not in str(record)
        results = read()
        assert {k: v["source"] for k, v in results.items()} == expected
        target = cache / vm.effect_filename("usps")
        marker = target.with_name(target.name + ".source.json")
        proof, original = marker.read_bytes(), target.read_bytes()
        changed = original[:-1] + b"x"
        target.write_bytes(changed)
        assert read()["usps"] == {"pcm": base64.b64encode(changed).decode()}
        target.write_bytes(original)
        for bad in (proof.replace(b"usp_01", b"usp_03"), proof[:12], b"x"*1025,
                    vm._effect_record("usps", "v4-"+"0"*20, selected[2], original),
                    vm._effect_record("usps", cache.name, selected[1], original),
                    vm._effect_record("usp", cache.name, selected[2], original)):
            marker.write_bytes(bad)
            assert read()["usps"] == {"pcm": results["usps"]["pcm"]}
        marker.unlink()
        assert extract("usps").content == original
        assert not marker.exists() and len(selected) == 4
        assert "source" not in read()["usps"]
        # An installation change during export must not publish either file.
        target.unlink()
        def change(*args, **kwargs):
            result = run(*args, **kwargs)
            if "-o" in args[0]:
                pak.write_bytes(b"changed during extraction")
            return result
        with pytest.raises(ValueError, match="Изменилась"):
            sample("usps", pak, cache, tmp_path / "cli", change, revision=export_cache_key)
        assert not target.exists() and not marker.exists()
