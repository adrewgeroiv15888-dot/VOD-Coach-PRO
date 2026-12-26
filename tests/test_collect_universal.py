import json
import zlib
from zipfile import ZipFile

import pytest

from tools import collect_universal as collector


def test_replay_scope():
    assert "de_vertigo" not in collector.POOL
    assert collector.roots("weapons/models/ak47/weapon_rif_ak47.vmdl_c")
    assert collector.roots("particles/smoke.vpcf_c")
    assert not collector.roots("sound/music.vsnd_c")
    for path in ("../escape", "/abs", "C:/file", "dir\\file"):
        assert not collector.safe(path)


def test_delta(tmp_path, monkeypatch):
    index = tmp_path / "pak01_dir.vpk"
    index.touch()
    name = "shaders/csgo_test.vcs"
    data = b"shader"
    crc = zlib.crc32(data)
    monkeypatch.setattr(
        collector, "directory", lambda f: [(name, (0, 0, 0, crc, data))]
    )
    monkeypatch.setattr(collector, "ROOTS", ())
    monkeypatch.setattr(collector, "POOL", ())
    for version in (crc, crc + 1):
        output = tmp_path / f"{version}.zip"
        assert collector.collect(tmp_path, output, {name: [version, len(data)]}) == 0
        with ZipFile(output) as archive:
            assert (name in archive.namelist()) == (version != crc)
            assert json.loads(archive.read("report.json"))["reused"] == int(
                version == crc
            )
        with pytest.raises(FileExistsError):
            collector.collect(tmp_path, output, {})
    with pytest.raises(ValueError, match="CRC"):
        collector.read(index, (0, 0, 0, crc + 1, data))
