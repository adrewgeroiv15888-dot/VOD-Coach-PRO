import importlib.util
import json
from pathlib import Path

import pytest

path = Path(__file__).parents[1] / "tools/cs2-replay-viewer/local-import/pack_assets.py"
spec = importlib.util.spec_from_file_location("pack_assets", path)
pack = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pack)


def fixture(root):
    cache = root / "3d_maps/de_demo" / ("v4-" + "0"*20)
    folder = cache / "maps"
    folder.mkdir(parents=True)
    (cache / ".extraction-complete").write_bytes(b"de_demo")
    (folder / "test.bin").write_bytes(bytes(4))
    (folder / "a.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (folder / "de_demo.gltf").write_text(json.dumps({
        "asset": {"version": "2.0"}, "meshes": [{}], "bufferViews": [],
        "buffers": [{"uri": "test.bin", "byteLength": 4}], "images": [{"uri": "a.png"}]
    }))
    return folder


def test_cache_package_no_clobber(tmp_path, monkeypatch):
    root, out = tmp_path / "data", tmp_path / "test.zqa"
    folder = fixture(root)
    monkeypatch.setattr(pack.shutil, "disk_usage", lambda _: type("Usage", (), {"free": 1 << 30}))
    pack.export(root, "de_demo", out)
    original = out.read_bytes()
    assert b"test.bin" not in original and b"a.png" not in original
    with pytest.raises(ValueError):
        pack.export(root, "de_demo", out)
    assert out.read_bytes() == original
    (folder.parent / ".extraction-complete").unlink()
    with pytest.raises(ValueError):
        pack.resolve(root, "de_demo")


def test_cache_package_limits(tmp_path, monkeypatch):
    root, out = tmp_path / "data", tmp_path / "test.zqa"
    folder = fixture(root)
    for name in ("../a.png", "https://x/a.png", "C:/a.png", "a.png:bad"):
        with pytest.raises(ValueError):
            pack.ref(folder / "scene.gltf", name, ".png", 16)
    monkeypatch.setattr(pack.shutil, "disk_usage", lambda _: type("Usage", (), {"free": 1}))
    with pytest.raises(ValueError):
        pack.export(root, "de_demo", out)
    assert list(tmp_path.iterdir()) == [root]
