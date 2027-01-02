import io
import sys

import pytest

from tools.check_zqa import KEY, MAP, fixture
from vodcoach import zqa
from vodcoach.__main__ import main


def test_interactive_revision_and_consent(tmp_path, monkeypatch):
    home = tmp_path / "profile"
    monkeypatch.setenv("VODCOACH_HOME", str(home))
    data = home / "data"
    old = fixture(data)
    (old / "pixel.png").write_bytes(b"bad")
    fixture(data, KEY + "-r1")
    out = tmp_path / "My map.zqa"

    def choose(number, confirm):
        monkeypatch.setattr(
            sys, "stdin", io.StringIO(f'{number}\n"{out}"\n{confirm}\n')
        )
        return main(["export-zqa"])

    assert choose("", "") == 2
    assert choose("2", "0") == 2
    assert choose("1", "1") == 1
    assert (
        main(["export-zqa", "--map", MAP, "--map-key", KEY + "-r1", "--out", str(out)])
        == 2
    )
    assert not out.exists()
    assert choose("2", "1") == 0
    saved = out.read_bytes()
    assert choose("2", "1") == 1 and out.read_bytes() == saved


def test_unfinished_cache_and_destination(tmp_path):
    data = tmp_path / "profile" / "data"
    scene = fixture(data)
    out = tmp_path / "map.zqa"
    for dest in (
        data.parent / "test.zqa",
        tmp_path / ".." / "test.zqa",
        tmp_path / "wrong.txt",
    ):
        with pytest.raises(ValueError):
            zqa.save(data, MAP, KEY, None, dest)
    folder = data / "3d_agents" / KEY
    folder.mkdir(parents=True)
    (folder / "ct.current").write_bytes(KEY.encode())
    with pytest.raises(ValueError):
        zqa.save(data, MAP, KEY, KEY, out)
    (scene / "triangle.bin").unlink()
    assert not list(zqa.revisions(data))
    with pytest.raises(OSError):
        zqa.save(data, MAP, KEY, None, out)
    assert not out.exists()


def test_verify_before_publication(tmp_path, monkeypatch):
    data = tmp_path / "profile" / "data"
    fixture(data)
    out = tmp_path / "test.zqa"
    sync = zqa.pack.os.fsync

    def corrupt(fd):
        sync(fd)
        zqa.pack.os.lseek(fd, 4097, 0)
        zqa.pack.os.write(fd, b"!")

    monkeypatch.setattr(zqa.pack.os, "fsync", corrupt)
    with pytest.raises(ValueError):
        zqa.save(data, MAP, KEY, None, out)
    assert list(tmp_path.iterdir()) == [data.parent]


def test_step_bound_to_cache(tmp_path):
    from tools.check_zqa import step_fixture
    from vodcoach import viewmodel

    proof = step_fixture(tmp_path)
    folder = proof.parent
    wav = folder / "step.wav"
    raw = wav.read_bytes()
    assert zqa.verified_step(folder) == raw
    wav.write_bytes(raw[:-1]+b"x")
    assert zqa.verified_step(folder) is None
    wav.write_bytes(raw)
    for revision, member in [
        ("v4-"+"b"*20, "sounds/player/footsteps/concrete1.vsnd_c"),
        (KEY, "sounds/other.vsnd_c"),
    ]:
        proof.write_bytes(viewmodel._effect_record("step", revision, member, raw))
        assert zqa.verified_step(folder) is None
    proof.unlink()
    assert zqa.verified_step(folder) is None


def test_only_single_glock_from_selected_cache(tmp_path):
    from tools.check_zqa import step_fixture
    from vodcoach import viewmodel

    proof = step_fixture(tmp_path, glock=True)
    folder = proof.parent
    wav = folder / "glock.event1.wav"
    raw = wav.read_bytes()
    assert zqa.verified_pcm(folder, "glock") == raw
    assert zqa.verified_pcm(folder, "usp") is None
    assert zqa.verified_step(folder) is None
    for revision, member in [
        ("v4-"+"b"*20, "sounds/weapons/glock18/glock_02.vsnd_c"),
        (KEY, "sounds/weapons/glock18/glock_01.vsnd_c"),
        (KEY, "sounds/weapons/usp/usp_01.vsnd_c"),
    ]:
        proof.write_bytes(viewmodel._effect_record("glock", revision, member, raw))
        assert zqa.verified_pcm(folder, "glock") is None
    step_fixture(tmp_path, glock=True)
    wav.write_bytes(raw[:-1]+b"x")
    assert zqa.verified_pcm(folder, "glock") is None


def test_shoot1_needs_bound_revision_and_exact_glock_source(tmp_path):
    import json

    from tools.check_zqa import pov_fixture
    from vodcoach import viewmodel

    data = tmp_path / "home" / "data"
    fixture(data)
    pov_fixture(data)
    cache = data / "3d_agents" / KEY
    model = "pist_glock18"
    stage = cache.parent / (model + ".stage")
    (cache.parent / (cache / (model + ".current")).read_text()).rename(stage)
    path = stage / (model + ".v2.json")
    motion = json.loads(path.read_text())
    motion["clips"]["shoot1"] = {"duration": .25, "frames": [[i, 0, 0, 0, 0, 0, 1] for i in (1, 2)]}
    motion["clip_sources"] = {a: viewmodel.clip_path("glock-18", a) for a in motion["clips"]}
    path.write_text(json.dumps(motion))
    leaf = viewmodel.publish(cache, stage, model)

    def has_clip(name):
        parts = zqa.save(data, MAP, KEY, KEY, tmp_path / (name + ".zqa"))
        return any(k == "glock_shoot1_v1" for k, _, _ in parts)

    assert has_clip("valid")
    proof = leaf / "pist_glock18.binding"
    saved = proof.read_bytes()
    proof.write_bytes(saved.replace(leaf.name.encode(), b"other"))
    assert not has_clip("other")
    proof.write_bytes(saved)
    manifest = leaf / path.name
    manifest.write_text(json.dumps(motion) + " ")
    assert not has_clip("changed")
    del motion["clip_sources"]
    manifest.write_text(json.dumps(motion))
    assert not has_clip("legacy")
    motion["clip_sources"] = {"shoot1": "other"}
    manifest.write_text(json.dumps(motion))
    with pytest.raises(ValueError):
        has_clip("wrong")


def test_glock_preparation_records_source_without_changing_response(tmp_path, monkeypatch):
    import json
    from types import SimpleNamespace

    from tools.check_zqa import pov_fixture
    from vodcoach import viewmodel as vm

    data = tmp_path / "home" / "data"
    pov_fixture(data)
    stage = data / "3d_agents" / ("v4-" + "2"*20)
    manifest = stage / "pist_glock18.v2.json"
    manifest.unlink()
    source = "animation/anims/viewmodel/pistol/pistol_glock18/shoot1_glock.vnmclip_c"
    for name in ("animation/skeletons/characters/viewmodel.vnmskel_c", source, vm.clip_path("glock-18", "idle")):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"stub")

    def run(cmd, **kwargs):
        return SimpleNamespace(returncode=0, stdout='m_boneIDs = ["wpn"]')

    monkeypatch.setattr(vm, "decode", lambda text, bones: dict(duration=.25, frames=[[i, 0, 0, 0, 0, 0, 1] for i in (1, 2)]))
    result = vm.prepare("glock-18", tmp_path / "test.vpk", stage, tmp_path / "cli", run)
    assert "clip_sources" not in result
    assert json.loads(manifest.read_bytes())["clip_sources"]["shoot1"] == source


def test_quick_map_choice_and_consent(tmp_path, monkeypatch, capsys):
    import json
    import tools.check_zqa as examples

    data = tmp_path / "home" / "data"
    monkeypatch.setenv("VODCOACH_HOME", str(data.parent))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    for name in ("de_mirage", "de_ancient"):
        monkeypatch.setattr(examples, "MAP", name)
        fixture(data)

    def launch(answer):
        monkeypatch.setattr(sys, "stdin", io.StringIO(answer))
        return main(["export-zqa", "--quick"])

    out = tmp_path / "Aqviro Replay"
    assert launch("\n") == 2
    assert launch("2\n\n") == 2
    assert launch("9\n") == 1
    assert not out.exists()
    assert launch("2\n1\n\n") == 0
    assert launch("1\n1\n\n") == 0
    for title in ("Ancient", "Mirage"):
        contents = (out / f"Aqviro - {title}.zqa").read_bytes()
        assert json.loads(contents[:4096])[:2] == [1, "de_" + title.lower()]
    assert KEY not in capsys.readouterr().out


def test_quick_revision_and_change_during_prompt(tmp_path, monkeypatch):
    import json

    home = tmp_path / "home"
    data = home / "data"
    monkeypatch.setenv("VODCOACH_HOME", str(home))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    root = tmp_path / "game-root"
    game = root / "game" / "csgo"
    (game / "maps").mkdir(parents=True)
    tool = tmp_path / "stub"
    tool.write_bytes(b"test")
    monkeypatch.setattr(zqa.replay_cache, "source2viewer_executable", lambda: tool)
    vpk = game / "maps" / (MAP + ".vpk")
    pak = game / "pak01_dir.vpk"
    vpk.write_bytes(b"fixture")
    pak.write_bytes(b"shared")
    key, agent = map(zqa.replay_cache.export_cache_key, (vpk, pak))
    fixture(data)
    fixture(data, key)
    for revision in (KEY, agent):
        folder = data / "3d_agents" / revision
        folder.mkdir(parents=True)
        (folder / "ct.current").write_bytes(revision.encode())
    with pytest.raises(ValueError):
        zqa.current(data, MAP)
    (home / "settings.json").write_text(json.dumps({"cs2_game_path": str(root)}))
    assert zqa.current(data, MAP) == (key, agent)

    def answer(title, message, question=False):
        if question:
            vpk.write_bytes(b"changed installation")
        return True

    monkeypatch.setattr(zqa, "dialog", answer)
    assert main(["export-zqa", "--quick"]) == 1
    assert not (tmp_path / "Aqviro Replay").exists()


def test_quick_refuses_redirect_and_missing_local_folder(tmp_path, monkeypatch):
    data = tmp_path / "home" / "data"
    fixture(data)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    with pytest.raises(ValueError):
        zqa.destination(data, MAP)
    monkeypatch.setenv("LOCALAPPDATA", str(data.parent))
    with pytest.raises(ValueError):
        zqa.destination(data, MAP)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    (tmp_path / "Aqviro Replay").write_bytes(b"existing")
    with pytest.raises(ValueError):
        zqa.destination(data, MAP)
