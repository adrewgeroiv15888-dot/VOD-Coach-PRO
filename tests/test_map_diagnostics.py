import json
import subprocess
import sys
from pathlib import Path

import pytest

CLI = Path(__file__).parents[1] / "tools/cs2-replay-viewer/local-import/diagnose_map.py"


def run(*args, code=0):
    result = subprocess.run([sys.executable, CLI, *args], capture_output=True, text=True, timeout=15)
    assert result.returncode == code, result.stderr
    assert not result.stderr and "private" not in result.stdout
    return json.loads(result.stdout)


def scene(tmp_path):
    (tmp_path / "a.bin").write_bytes(bytes(24))
    (tmp_path / "a.png").write_bytes(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + (1).to_bytes(4, "big") * 2 + bytes(9))
    (tmp_path / ".extraction-complete").write_bytes(b"de_demo")
    return tmp_path / "de_demo.gltf", {
        "asset": {"version": "2.0"},
        "buffers": [{"uri": "a.bin", "byteLength": 24}],
        "images": [{"uri": "a.png"}],
        "textures": [{"source": 0}],
        "accessors": [{"type": "VEC2"}],
        "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0, "texCoord": 1}}}],
        "meshes": [{"primitives": [{"material": 0, "attributes": {"TEXCOORD_1": 0}}]}],
    }


def test_links_and_constant_base(tmp_path):
    path, doc = scene(tmp_path)
    doc["materials"].extend([{}, {"pbrMetallicRoughness": {"baseColorFactor": [1, 0, 0, 1]}}])
    doc["meshes"][0]["primitives"].extend([
        {"material": 1}, {"material": 2}, {}, {"material": False},
        {"material": 0, "attributes": {"TEXCOORD_0": 0}},
        {"material": 0, "attributes": {"TEXCOORD_1": -1}},
        {"material": 1, "attributes": {"COLOR_0": 0}},
    ])
    path.write_text(json.dumps(doc))
    report = run("--scene", path)
    assert report == run("--scene", path)
    assert report["cli"] == "unknown"
    data = report["scene"]
    assert data["bin"] == "size_match" and data["images"] == {"png_signature": 1}
    assert data["findings"] == dict(texture_uv_links=1, default_base=1, constant_base=1,
                                     no_material=1, invalid_material=1, missing_uv=1,
                                     invalid_uv_accessor=1, other_color_unknown=1)
    assert data["mesh_primitive_examples"]["missing_uv"] == [[0, 5]]


def test_missing_rejected_and_broken_links(tmp_path):
    path, doc = scene(tmp_path)
    (tmp_path / "a.bin").unlink()
    (tmp_path / "a.png").unlink()
    (tmp_path / "bad.png").write_bytes(b"not png")
    doc["images"].extend({"uri": uri} for uri in (
        "https://private/img.png", "../private.png", "C:/private.png", "bad.png"))
    doc["textures"].extend([{"source": 1}, {"source": 99}])
    for index in (1, 2, -1):
        doc["materials"].append({"pbrMetallicRoughness": {"baseColorTexture": {"index": index}}})
        doc["meshes"][0]["primitives"].append({"material": len(doc["materials"]) - 1})
    path.write_text(json.dumps(doc))
    data = run("--scene", path)["scene"]
    assert data["bin"] == "missing"
    assert data["images"] == dict(missing=1, rejected=3, bad_signature=1)
    assert data["image_examples"]["rejected"] == [1, 2, 3]
    assert data["findings"] == dict(image_missing=1, image_rejected=1, missing_uv=3,
                                     invalid_image=1, invalid_texture=1)


def test_source2viewer_stderr_evidence_only(tmp_path):
    log = tmp_path / "private.log"
    log.write_text('''Failed to load "materials/private.vmat_c"
Failed to load "materials/private.vmat_c"
Failed to load "brick.vtex_c"
Failed to load "not.vmat_c" ignored
Failed to load "mesh.vmesh_c"
failed to convert private.vtex_c
Failed to open vpk 'private.vpk' - sample
   at ValveResourceFormat.Resource.Read(Stream input, Boolean leaveOpen, ReadMode mode)
   at ValveResourceFormat.IO.GltfModelExporter.GenerateGLTFMaterialFromRenderMaterial(...)
System.InvalidOperationException: Failed to create ORM texture bitmap
''')
    report = run("--log", log)
    assert report["scene"] == "unknown"
    assert report["cli"] == dict(lookup_misses=dict(vmat=1, vtex=1), cause="unknown",
                                  signals=dict(vpk_open_errors=1, resource_read_frames=1,
                                               material_export_frames=1, orm_bitmap_errors=1))


@pytest.mark.parametrize("name,limit", [("a.png", 24), ("a.bin", 256)])
def test_dependency_limits(tmp_path, name, limit):
    path, doc = scene(tmp_path)
    path.write_text(json.dumps(doc))
    with (tmp_path / name).open("wb") as f:
        f.truncate((limit << 20) + 1)
    data = run("--scene", path)["scene"]
    if name == "a.png":
        assert data["findings"] == {"image_over_limit": 1}
    else:
        assert data["bin"] == "over_limit"


def test_input_limits_and_independent_failures(tmp_path):
    path, doc = scene(tmp_path)
    log = tmp_path / "stderr"
    log.write_bytes(bytes((1 << 20) + 1))
    path.write_text(json.dumps(doc))
    report = run("--scene", path, "--log", log, code=2)
    assert report["cli"] == "unknown_rejected" and report["scene"]["primitives"] == 1
    for raw in (b"{", bytes((8 << 20) + 1), b"[" * 2000):
        path.write_bytes(raw)
        assert run("--scene", path, code=2)["scene"] == "unknown_rejected"


def test_missing_buffer_and_unsupported_inputs(tmp_path):
    path, doc = scene(tmp_path)
    del doc["buffers"]
    doc["images"] = [{"bufferView": 0}]
    path.write_text(json.dumps(doc))
    log = tmp_path / "private.log"
    log.write_text('Failed to load "private.vmat_c"', encoding="utf-16")
    report = run("--scene", path, "--log", log, code=2)
    assert report["cli"] == "unknown_rejected"
    assert report["scene"]["bin"] == "no_buffer"
    assert report["scene"]["findings"] == {"image_embedded_unknown": 1}


@pytest.mark.parametrize("images,textures", [(512, 512), (619, 1), (1, 513), (513, 513)])
def test_map_table_limits_match_export_cli(tmp_path, images, textures):
    root = tmp_path / "data"
    folder = root / "3d_maps/de_demo" / ("v4-" + "0" * 20) / "maps"
    folder.mkdir(parents=True)
    path, doc = scene(folder)
    (folder / ".extraction-complete").rename(folder.parent / ".extraction-complete")
    doc["bufferViews"] = []
    doc["images"] *= images
    doc["textures"] *= textures
    path.write_text(json.dumps(doc))
    excess = {k: {"count": n, "limit": 512}
              for k, n in (("images", images), ("textures", textures)) if n > 512}
    out = tmp_path / "out.zqa"
    cmd = [sys.executable, CLI.with_name("pack_assets.py"), "--data", root,
           "--map", "de_demo", "--out", out, "--personal-use"]
    result = subprocess.run(cmd, capture_output=True, timeout=15)
    if not excess:
        assert result.returncode == 0 and out.is_file()
        assert run("--scene", path)["scene"]["images"] == {"png_signature": 512}
        return
    assert result.returncode == 2 and not out.exists()
    for field, values in excess.items():
        assert f"{field}={values['count']}>512".encode() in result.stderr
    # Reject before touching dependencies. Preserve independent CLI evidence.
    (folder / "a.bin").unlink()
    log = tmp_path / "stderr"
    log.write_bytes(b'Failed to load "private.vmat_c"')
    report = run("--scene", path, "--log", log, code=2)
    assert report["scene"] == {"table_limits": excess, "dependencies": "unknown"}
    assert report["cli"]["lookup_misses"]["vmat"] == 1
    assert subprocess.run(cmd, capture_output=True, timeout=15).stderr == result.stderr
    assert set(tmp_path.iterdir()) == {root, log}
