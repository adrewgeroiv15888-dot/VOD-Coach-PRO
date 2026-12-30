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


def test_local_pov_current_revision_requires_complete_set(tmp_path):
    fixture(tmp_path)
    base = tmp_path / "3d_agents" / ("v4-" + "0"*20)
    base.mkdir(parents=True)
    (base / "ct.glb").touch()
    target = base.parent / ("v4-" + "1"*20)
    target.mkdir()
    (base / "snip_awp.current").write_bytes(target.name.encode())
    (target / "snip_awp.glb").touch()
    (base / "arms.glb").touch()
    motion = target / "snip_awp.v2.json"
    motion.write_text(json.dumps({"model": "snip_awp", "names": ["wpn"],
                                  "clips": {"idle": {"frames": [[0]*7]}, "draw": {}}}))
    assert "snip_awp" not in pack.resolve(tmp_path, "de_demo")
    (target / "arms.glb").touch()
    files = pack.resolve(tmp_path, "de_demo")
    assert files["snip_awp_arms"].parent == target
    assert json.loads(next(pack.build(files["snip_awp_idle"], 4096))) == [["wpn"], [0]*7]
    (base / "snip_awp.current").write_bytes(b"../escape")
    with pytest.raises(ValueError):
        pack.resolve(tmp_path, "de_demo")


def test_side_markers_are_not_confused_with_their_own_revisions(tmp_path):
    fixture(tmp_path)
    base = tmp_path / "3d_agents" / ("v4-" + "0"*20)
    base.mkdir(parents=True)
    for k, side in enumerate(("ct", "t"), 1):
        leaf = base.parent / ("v4-" + str(k)*20)
        leaf.mkdir()
        (leaf / (side+".glb")).touch()
        (base / (side+".current")).write_bytes(leaf.name.encode())
    files = pack.resolve(tmp_path, "de_demo")
    assert files["ct"].parent != files["t"].parent


@pytest.mark.parametrize("gun", ["snip_awp", "pist_deagle"])
def test_pov_marker_without_side_models(tmp_path, gun):
    fixture(tmp_path)
    base = tmp_path / "3d_agents" / ("v4-" + "0"*20)
    base.mkdir(parents=True)
    leaf = base.parent / ("v4-" + "1"*20)
    leaf.mkdir()
    (base / (gun + ".current")).write_bytes(leaf.name.encode())
    for name in ("arms.glb", gun + ".glb", gun + ".v2.json"):
        (leaf / name).touch()
    for key in (None, base.name):
        files = pack.resolve(tmp_path, "de_demo", agent_key=key)
        assert set(files) == {"map", gun, gun + "_arms", gun + "_idle"}
        assert files[gun].parent == leaf
    other = base.parent / ("v4-" + "2"*20)
    other.mkdir()
    (other / "ct.current").write_bytes(("v4-" + "3"*20).encode())
    with pytest.raises(ValueError, match="Несколько версий"):
        pack.resolve(tmp_path, "de_demo")
