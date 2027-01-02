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
