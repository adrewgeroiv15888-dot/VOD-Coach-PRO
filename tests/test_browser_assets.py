import importlib.util
import json
import struct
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
    (folder / "a.png").write_bytes(png_header(1, 1))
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
    assert json.loads(next(pack.build(files["snip_awp_idle"], 4096, "snip_awp_idle"))) == [["wpn"], [0]*7]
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


@pytest.mark.parametrize("gun", ["snip_awp", "pist_deagle", "pist_glock18", "pist_usp_silencer"])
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


def test_nested_desktop_dependencies_pack_without_external_paths(tmp_path):
    from vodcoach.replay_cache import normalize_export_paths, scene_valid

    data = tmp_path / "data"
    folder = fixture(data)
    scene = folder / "de_demo.gltf"
    doc = json.loads(scene.read_text())
    doc.update(scenes=[{"nodes": [0]}], nodes=[{"mesh": 0}],
               meshes=[{"primitives": [{"material": 0, "attributes": {"TEXCOORD_0": 0}}]}],
               materials=[{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
               textures=[{"source": 0}])
    for table, subdir in (("images", "materials/brick"), ("buffers", "geometry")):
        entry = doc[table][0]
        target = folder / subdir / entry["uri"]
        target.parent.mkdir(parents=True)
        (folder / entry["uri"]).rename(target)
        entry["uri"] = target.relative_to(folder).as_posix()
    scene.write_text(json.dumps(doc))
    normalize_export_paths(scene)
    assert scene_valid(scene)
    out = tmp_path / "nested.zqa"
    pack.export(data, "de_demo", out)
    assert b'"uri":' not in out.read_bytes()


@pytest.mark.parametrize("uri", [
    "dir/../x.png", "dir//x.png", "dir/./x.png", "dir/%2e%2e/x.png", "dir/x.png:ads",
    "dir\\x.png", "/dir/x.png", "//host/share/x.png", "dir./x.png", "CON/x.png",
    "dir/nul.png", "dir/" * 16 + "x.png", "d/" + "a" * 235 + ".png",
])
def test_nested_paths_remain_confined(tmp_path, uri):
    with pytest.raises(ValueError):
        pack.dependency(tmp_path / "scene.gltf", uri, ".png")
    with pytest.raises(ValueError):
        pack.dependency(tmp_path / "agent.glb", "dir/x.png", ".png")


def test_nested_link_rejected(tmp_path):
    folder = fixture(tmp_path)
    try:
        (folder / "link").symlink_to(folder, target_is_directory=True)
    except OSError:
        pytest.skip("Directory symlinks unavailable")
    with pytest.raises(ValueError):
        pack.ref(folder / "de_demo.gltf", "link/a.png", ".png", 32)


def test_glb_texture_limit_before_publication(tmp_path):
    data = tmp_path / "data"
    fixture(data)
    base = data / "3d_agents" / ("v4-" + "0"*20)
    base.mkdir(parents=True)
    doc = {"asset": {"version": "2.0"}, "meshes": [{}], "buffers": [{"byteLength": 4}],
           "bufferViews": [], "textures": [{"source": 0}] * 513}
    head = bytearray(json.dumps(doc).encode())
    pack.align(head, b" ")
    raw = struct.pack("<4sIII4s", b"glTF", 2, 32 + len(head), len(head), b"JSON")
    (base / "ct.glb").write_bytes(raw + head + struct.pack("<I4sI", 4, b"BIN\0", 0))
    out = tmp_path / "test.zqa"
    with pytest.raises(pack.TextureTableLimit, match="textures=513>512"):
        pack.export(data, "de_demo", out)
    assert list(tmp_path.iterdir()) == [data]


def png_header(width, height):
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I4sII", 13, b"IHDR", width, height) + bytes(9)


@pytest.mark.parametrize("role,cap", [("snip_awp", 48), ("pist_deagle", 56), ("map", 96)])
def test_pixel_budget_matches_browser(tmp_path, role, cap):
    root = tmp_path / "data"
    folder = fixture(root)
    scene = folder / "de_demo.gltf"
    doc = json.loads(scene.read_bytes())
    (folder / "a.png").write_bytes(png_header(4096, 2048))
    doc["images"] *= cap // 8
    scene.write_text(json.dumps(doc))
    assert b"".join(pack.build(scene, 256 << 20, role))
    (folder / "one.png").write_bytes(png_header(1, 1))
    doc["images"].append({"uri": "one.png"})
    scene.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match=f"{role}.*{cap * pack.MIB + 1}>{cap * pack.MIB}"):
        list(pack.build(scene, 256 << 20, role))


def test_embedded_model_pixels_abort_publication(tmp_path):
    data = tmp_path / "data"
    fixture(data)
    base = data / "3d_agents" / ("v4-" + "0"*20)
    base.mkdir(parents=True)
    binary = png_header(4096, 4096) + bytes(3)
    doc = {"asset": {"version": "2.0"}, "meshes": [{}], "buffers": [{"byteLength": len(binary)}],
           "bufferViews": [{"buffer": 0, "byteLength": 33}],
           "images": [{"bufferView": 0, "mimeType": "image/png"}] * 4}
    head = bytearray(json.dumps(doc).encode())
    pack.align(head, b" ")
    raw = struct.pack("<4sIII4s", b"glTF", 2, 28 + len(head) + len(binary), len(head), b"JSON")
    (base / "ct.glb").write_bytes(raw + head + struct.pack("<I4s", len(binary), b"BIN\0") + binary)
    with pytest.raises(ValueError, match="ct.*67108864>50331648"):
        pack.export(data, "de_demo", tmp_path / "test.zqa")
    assert list(tmp_path.iterdir()) == [data]


@pytest.mark.parametrize("png", [png_header(0, 1), png_header(4097, 1),
                                 png_header(1, 1)[:32], png_header(1, 1).replace(b"IHDR", b"IDAT")])
def test_invalid_png_header_never_published(tmp_path, png):
    root = tmp_path / "data"
    (fixture(root) / "a.png").write_bytes(png)
    with pytest.raises(ValueError):
        pack.export(root, "de_demo", tmp_path / "bad.zqa")
    assert list(tmp_path.iterdir()) == [root]


def compact_doc(folder):
    path = folder / "de_demo.gltf"
    doc = json.loads(path.read_bytes())
    doc.update(samplers=[{}, {"wrapS": 33071}], textures=[{"source": 0, "sampler": 0}],
               materials=[{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0, "texCoord": 1}}}])
    return path, doc


def test_compact_remaps_bytes_without_merging_samplers_or_uv(tmp_path):
    data = tmp_path / "data"
    path, doc = compact_doc(fixture(data))
    (path.parent / "other.png").write_bytes((path.parent / "a.png").read_bytes())
    doc["images"] += [{"uri": "other.png"}, {"uri": "unused.png"}]
    doc["textures"] += [{"source": 1, "sampler": 0}, {"source": 1, "sampler": 1}, {"source": 2}]
    doc["materials"][0].update(normalTexture={"index": 1}, emissiveTexture={"index": 2})
    path.write_text(json.dumps(doc))
    out = tmp_path / "demo.zqa"
    pack.export(data, "de_demo", out, compact=True)
    b = out.read_bytes()[4096:]
    result = json.loads(b[20:20+struct.unpack_from("<I", b, 12)[0]])
    assert len(result["images"]) == 1
    assert result["textures"] == [{"source": 0, "sampler": 0}, {"source": 0, "sampler": 1}]
    m = result["materials"][0]
    assert m["normalTexture"]["index"] == 0 and m["emissiveTexture"]["index"] == 1
    assert m["pbrMetallicRoughness"]["baseColorTexture"] == {"index": 0, "texCoord": 1}
    assert json.loads(path.read_bytes()) == doc


def test_compact_table_pressure_spares_color(tmp_path):
    path, doc = compact_doc(fixture(tmp_path))
    doc["samplers"] = [{} for _ in range(513)]
    doc["textures"] = [{"source": 0, "sampler": i} for i in range(513)]
    doc["materials"] = [{"pbrMetallicRoughness": {"baseColorTexture": {"index": i}}} for i in range(513)]
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError):
        list(pack.build(path, 256 << 20, "map", 96 << 20))
    doc["materials"][0] = {"normalTexture": {"index": 0}}
    path.write_text(json.dumps(doc))
    result = json.loads(list(pack.build(path, 256 << 20, "map", 96 << 20))[1])
    assert len(result["textures"]) == 512
    assert "normalTexture" not in result["materials"][0]
    assert all("baseColorTexture" in m["pbrMetallicRoughness"] for m in result["materials"][1:])


@pytest.mark.parametrize("bad", ["../escape.png", "x%2fy.png", "https://example.org/a.png"])
def test_compact_rejects_unsafe_even_unused(tmp_path, bad):
    path, doc = compact_doc(fixture(tmp_path))
    doc["images"].append({"uri": bad})
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError):
        list(pack.build(path, 256 << 20, "map", 96 << 20))


def rgba_png(width, height):
    import zlib

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    rows = (b"\0" + bytes((10, 30, 70, 128)) * width) * height
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def test_compact_real_codec_and_packed_alpha(tmp_path):
    import subprocess

    scene, doc = compact_doc(fixture(tmp_path))
    scene.write_text(json.dumps(doc))
    png = scene.parent / "a.png"
    original = rgba_png(8, 4)
    png.write_bytes(original)
    samples = []
    for budget, expected in [(32, (8, 4)), (31, (7, 3)), (8, (4, 2))]:
        parts = list(pack.build(scene, 64 << 20, "snip_awp", budget))
        model = json.loads(parts[1])
        view = model["bufferViews"][model["images"][0]["bufferView"]]
        offset = view["byteOffset"]
        payload = bytes(parts[-1][offset:offset + view["byteLength"]])
        assert struct.unpack_from(">IIBB", payload, 16) == (*expected, 8, 6)
        if budget == 32:
            assert payload == original
        assert png.read_bytes() == original
        sample = tmp_path / f"{budget}.png"
        sample.write_bytes(payload)
        samples.append(sample)
    subprocess.run(["go", "test", "main.go", "main_test.go", "-args", "--", *samples],
                   cwd=path.parent / "pngresize", check=True, timeout=180)


@pytest.mark.parametrize("width,height,target", [(4097, 1, (1, 1)), (1, 4097, (1, 1)), (1, 1, (2, 1))])
def test_resize_refuses_unsafe_dimensions(width, height, target):
    with pytest.raises(ValueError):
        pack.shrink_png(rgba_png(width, height), target, True)


def test_resize_rejects_corrupt_and_excess_bytes():
    png = rgba_png(8, 4)
    for data in (png[:-1], png + b"x", png + bytes(24 << 20)):
        with pytest.raises(ValueError):
            pack.shrink_png(data, (4, 2), False)


def test_resize_rejects_animation_control():
    import zlib

    png = rgba_png(8, 4)
    chunk = b"acTL" + struct.pack(">II", 1, 0)
    animated = png[:33] + struct.pack(">I", 8) + chunk + struct.pack(">I", zlib.crc32(chunk)) + png[33:]
    with pytest.raises(ValueError):
        pack.shrink_png(animated, (4, 2), True)


def test_compact_rejects_ambiguous_color_data_resize(tmp_path):
    scene, doc = compact_doc(fixture(tmp_path))
    doc["materials"][0]["normalTexture"] = {"index": 0}
    scene.write_text(json.dumps(doc))
    (scene.parent / "a.png").write_bytes(rgba_png(8, 4))
    with pytest.raises(ValueError):
        list(pack.build(scene, 64 << 20, "snip_awp", 8))


def test_compact_bad_png_aborts_before_publication(tmp_path):
    root = tmp_path / "data"
    scene, doc = compact_doc(fixture(root))
    # Seven distinct 4096² headers exceed the map pixel budget. Decode must fail before publication.
    for i in range(7):
        uri = f"{i}.png"
        (scene.parent / uri).write_bytes(png_header(4096, 4096) + bytes([i]))
        if i == 0:
            doc["images"][0]["uri"] = uri
        else:
            doc["images"].append({"uri": uri})
            doc["textures"].append({"source": i})
            doc["materials"].append({"pbrMetallicRoughness": {"baseColorTexture": {"index": i}}})
    scene.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="уменьшить PNG"):
        pack.export(root, "de_demo", tmp_path / "bad.zqa", compact=True)
    assert list(tmp_path.iterdir()) == [root]
    assert json.loads(scene.read_bytes()) == doc


@pytest.mark.parametrize("invalid", ["weights", "shared", "unreachable", "animated", "different", "equivalent", None])
def test_compact_static_rigid_only(invalid):
    matrix = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 3, 4, 5, 1]
    binary = struct.pack("<16fII", *matrix, 0, 254 if invalid == "weights" else 255)
    doc = {
        "skins": [{"joints": [1], "inverseBindMatrices": 0}],
        "scenes": [{"nodes": [0] if invalid == "unreachable" else [0, 1]}],
        "nodes": [{"mesh": 0, "skin": 0}, {}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 3, "JOINTS_0": 1, "WEIGHTS_0": 2}}]}],
        "accessors": [{"bufferView": 0, "type": "MAT4", "componentType": 5126, "count": 1},
                      {"bufferView": 1, "type": "VEC4", "componentType": 5121, "count": 1},
                      {"bufferView": 2, "type": "VEC4", "componentType": 5121, "normalized": True, "count": 1},
                      {"count": 1}],
        "bufferViews": [{"buffer": 0, "byteOffset": i, "byteLength": n} for i, n in [(0, 64), (64, 4), (68, 4)]],
    }
    if invalid == "shared":
        doc["nodes"].append({"mesh": 0})
    if invalid == "animated":
        doc["animations"] = [{}]
    if invalid in ("different", "equivalent"):
        doc["nodes"][1]["children"] = [2]
        doc["nodes"].append({"translation": [2, 0, 0]})
        doc["skins"][0]["joints"].append(2)
        doc["accessors"][0]["count"] = 2
        doc["bufferViews"][0]["byteLength"] = 128
        for view in doc["bufferViews"][1:]:
            view["byteOffset"] += 64
        second = matrix.copy()
        second[12] -= 2 if invalid == "equivalent" else 1
        binary = binary[:64] + struct.pack("<16f", *second) + bytes([0, 1, 0, 0, 127, 128, 0, 0])
    if invalid not in (None, "equivalent"):
        with pytest.raises(ValueError):
            pack.rigid_props(doc, binary)
    else:
        assert pack.rigid_props(doc, binary) == 1
        assert doc["scenes"][0]["nodes"] == [1] and doc["nodes"][1]["children"][-1] == 0
        assert list(doc["nodes"][0]["matrix"]) == matrix and "skin" not in doc["nodes"][0]
        assert doc["meshes"][0]["primitives"][0]["attributes"] == {"POSITION": 3}


def test_usp_pose_requires_desktop_clip_source(tmp_path):
    from vodcoach import viewmodel as vm

    model = "pist_usp_silencer"
    path = tmp_path / (model + ".v2.json")
    motion = dict(model=model, names=["wpn"], clips={"idle": {"frames": [[40, 0, 0, 0, 0, 0, 1]]}})
    for wrong in (None, {"idle": vm.clip_path("p2000", "idle")}):
        motion["clip_sources"] = wrong
        path.write_text(json.dumps(motion))
        with pytest.raises(ValueError):
            list(pack.build(path, 128 << 10, model + "_idle"))
    motion["clip_sources"] = {"idle": vm.clip_path("usp-s", "idle")}
    path.write_text(json.dumps(motion))
    assert json.loads(next(pack.build(path, 128 << 10, model + "_idle")))[2] == model
    with pytest.raises(ValueError):
        list(pack.build(path, 128 << 10, "pist_glock18_idle"))


@pytest.mark.parametrize("budget", [None, 96 << 20])
def test_map_unbinds_only_proven_disabled_vertex_paint(tmp_path, budget):
    from tools.check_zqa import fixture as triangle

    folder = triangle(tmp_path)
    scene = folder / "de_demo.gltf"
    doc = json.loads(scene.read_bytes())
    # Share one colour accessor across all materials, including intentional paint.
    shader = "csgo_complex.vfx"
    for flags in [
        {"F_PAINT_VERTEX_COLORS": 0, "F_VERTEX_COLOR": 0},
        {"F_PAINT_VERTEX_COLORS": 1},
        {"F_PAINT_VERTEX_COLORS": 0, "F_VERTEX_COLOR": 1},
        {}, {"F_PAINT_VERTEX_COLORS": False}, {"F_PAINT_VERTEX_COLORS": 0, "F_VERTEX_COLOR": None},
    ]:
        doc["materials"].append({"extras": {"vmat": {"ShaderName": shader, "IntParams": flags}}})
    doc["materials"].append({"extras": {"vmat": {"ShaderName": "other", "IntParams": {"F_PAINT_VERTEX_COLORS": 0}}}})
    attrs = {"POSITION": 0, "TEXCOORD_0": 1, "COLOR_0": 2}
    prims = [{"material": i, "attributes": attrs} for i in range(len(doc["materials"]))]
    doc["meshes"][0]["primitives"] = prims + [{"attributes": attrs}]
    for recognised in [True, False]:
        if not recognised:
            del doc["asset"]["generator"]
        original = json.dumps(doc).encode()
        scene.write_bytes(original)
        _, head, _, binary = pack.build(scene, 256 << 20, "map", budget)
        result = json.loads(head)
        assert b"extras" not in head and b"vmat" not in head
        assert result["accessors"] == doc["accessors"]
        assert binary[:72] == (folder / "triangle.bin").read_bytes()
        assert scene.read_bytes() == original
        for i, prim in enumerate(result["meshes"][0]["primitives"]):
            assert prim["attributes"] == ({"POSITION": 0, "TEXCOORD_0": 1} if recognised and i < 2 else attrs)
