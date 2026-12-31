"""Only synthetic VRF-shaped JSON. No game files, DEM or CLI installation."""
import hashlib
import json
import threading

import pytest
import test_map_limits as maps

from vodcoach import asset_limits, replay_cache, server
from vodcoach import map_instances as inventory

local = maps.local
MODEL = "models/private/repeated.vmdl"
KEY = 2**60 + 1


def entity(key, x):
    return {"mesh": 0, "translation": [x, 0, 0], "extras": {
        "classname": "func_breakable", "hammeruniqueid": key, "model": MODEL,
        "targetname": "private", "arbitrary": {"text": "never publish"}}}


def scene(nodes):
    return {
        "asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": list(range(len(nodes)))}],
        "nodes": nodes, "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "material": 0}]}],
        "accessors": [{"type": "VEC3"}, {"type": "VEC2"}],
        "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
        "textures": [{"source": 0}], "images": [{"uri": "tile.png"}],
    }


def collision(x):
    return {"mesh": 0, "translation": [x, 0, 0], "extras": {
        "SurfaceProperty": "private", "CollisionGroup": "fixture", "InteractAs": ["solid"]}}


def publish(client, name):
    job = client.post(maps.API, json={"map_name": name}).json()["job_id"]
    return maps.wait(client, job, name)


@pytest.mark.parametrize("name", ["de_mirage", "de_other"])
def test_private_placements_in_real_map_worker(local, name, monkeypatch):
    _, client, root, source = local
    vpk = source.with_name(name + ".vpk")
    vpk.write_bytes(b"revision one")
    root = root.with_name(name)
    calls = []
    # One mesh, two directly placed nodes. Physics is deliberately reversed,
    # with *two* surface groups sharing one placement.
    visual = scene([entity(KEY, 1), entity(str(KEY+1), 1.001)])
    physical = scene([collision(1.001), collision(1), collision(1)])

    def launch(args, **kwargs):
        calls.append(args)
        child = maps.Process(args, **kwargs)
        folder = child.stage / "maps"
        folder.mkdir()
        (folder / (name + ".gltf")).write_text(json.dumps(visual))
        (folder / (name + "_physics.gltf")).write_text(json.dumps(physical))
        (folder / "tile.png").write_bytes(b"fixture")
        return child

    monkeypatch.setattr(server.subprocess, "Popen", launch)
    ready = publish(client, name)
    assert ready["status"] == "ready"
    assert calls[0].count("--gltf_export_extras") == 1
    assert calls[0][calls[0].index("--vpk_filepath")+1] == f"maps/{name}.vmap_c"
    public = client.get(ready["url"])
    clean = scene([{"mesh": 0, "translation": [x, 0, 0]} for x in (1, 1.001)])
    assert public.json() == clean  # both placements remain, same geometry, zero raw extras
    path = root / ready["cache_key"] / inventory.FILENAME
    stored = path.read_bytes()
    assert all(s not in stored for s in (b"private", b"never publish", b".vmdl", b"tile.png", str(KEY).encode()))
    assert client.get(ready["url"].split("/maps/"+name+".gltf")[0]+"/"+inventory.FILENAME).status_code == 404
    report = json.loads(stored)
    assert report["schema"] == "aqviro.map-instances.v1"
    assert report["gltf_sha256"] == hashlib.sha256(public.content).hexdigest()
    assert report["vpk_sha256"] == hashlib.sha256(vpk.read_bytes()).hexdigest()
    a, b = report["visual"]["placements"]
    assert a["status"] == b["status"] == "unique_export_node"
    assert a["node"] == 0 and b["node"] == 1 and a["mesh"] == b["mesh"] == 0
    assert a["hammer_sha256"] != b["hammer_sha256"] and a["model_sha256"] == b["model_sha256"]
    assert a["transform"]["translation"] != b["transform"]["translation"]
    groups = report["physics"]["groups"]
    assert report["physics"]["status"] == "no_entity_key" and len(groups) == 3
    assert groups[1]["transform_sha256"] == groups[2]["transform_sha256"]
    assert report["collider_binding"] == report["network_binding"] == "absent"
    assert report["dem_revision"] == "unverified"
    assert client.post(maps.API, json={"map_name": name}).json() == ready and len(calls) == 1

    vpk.write_bytes(b"different revision")
    newer = publish(client, name)
    second = json.loads((root / newer["cache_key"] / inventory.FILENAME).read_bytes())
    assert second["vpk_sha256"] != report["vpk_sha256"] and second["visual"] == report["visual"]
    assert second["dem_revision"] == "unverified" and path.read_bytes() == stored


def test_ambiguous_nodes_are_not_collapsed_or_matched_by_location():
    a = entity("9:1", 0)
    b = entity("09:01", 0)
    c = entity(99, 1)
    other = entity("99", 2)
    other["extras"]["classname"] = "unrelated"
    d = entity(5, 1)
    d["extras"]["classname"] = "prop_door_rotating"
    d["children"] = [6]
    del d["mesh"]
    doc = scene([a, b, c, other, d, entity(None, 0), entity(7, 0)])
    doc["scenes"][0]["nodes"].remove(6)
    report = {}
    inventory.take_visual(doc, report)
    assert [p["status"] for p in report["placements"]] == [
        "repeated_id", "repeated_id", "repeated_id", "no_direct_placement",
        "unsupported_id", "no_direct_placement"]
    assert all("extras" not in n for n in doc["nodes"])
    assert doc["nodes"][4]["children"] == [6]


def test_mixed_spelling_and_conflicting_property_do_not_create_unique_ids():
    doc = scene([entity(10, 0), entity(11, 1)])
    other = doc["nodes"][1]["extras"]
    del other["hammeruniqueid"]
    other["HammerUniqueId"] = "10"
    report = {}
    inventory.take_visual(doc, report)
    assert [r["status"] for r in report["placements"]] == ["repeated_id"] * 2
    doc = scene([entity(10, 0), entity(11, 1)])
    doc["nodes"][1]["extras"]["HammerUniqueId"] = "10"
    report = {}
    inventory.take_visual(doc, report)
    assert report == {"status": "conflicting_properties"}
    assert all("extras" not in n for n in doc["nodes"])


def test_explicit_matrix_survives_missing_author_key():
    placed = entity(10, 1)
    del placed["extras"]["hammeruniqueid"], placed["translation"]
    placed["matrix"] = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 7, 2, 1, 1]
    report = {}
    inventory.take_visual(scene([placed]), report)
    row, = report["placements"]
    assert row["status"] == "missing_id" and row["transform"]["matrix"] == placed["matrix"]
    assert row["hammer_sha256"] is None


@pytest.mark.parametrize("field,value,reason", [
    ("extras.hammeruniqueid", 0, "unsupported_id"),
    ("extras.hammeruniqueid", True, "unsupported_id"),
    ("extras.hammeruniqueid", "unknown", "unsupported_id"),
    ("extras.model", "../fake.vmdl", "missing_model"),
    ("skin", 0, "no_direct_placement"),
    ("mesh", True, "no_direct_placement"),
    ("matrix", [0]*16, "no_direct_placement"),
    ("extensions", {"EXT_mesh_gpu_instancing": {}}, "no_direct_placement"),
    ("translation", [1, 0, float("nan")], "no_direct_placement"),
])
def test_missing_evidence(field, value, reason):
    node = entity(1, 1)
    if field.startswith("extras."):
        node["extras"][field.split(".")[1]] = value
    else:
        node[field] = value
    report = {}
    inventory.take_visual(scene([node]), report)
    assert report["placements"][0]["status"] == reason
    assert "extras" not in node


def test_source_changes_or_cancellation_do_not_publish_a_digest(tmp_path):
    vpk = tmp_path / "de_demo.vpk"
    vpk.write_bytes(b"unchanged")
    stamp = inventory.source_stamp(vpk)
    stop = threading.Event()
    stop.set()
    with pytest.raises(asset_limits.AssetLimit):
        inventory.source_digest(vpk, stamp, stop)
    stop.clear()
    vpk.write_bytes(b"other")
    with pytest.raises(ValueError):
        inventory.source_digest(vpk, stamp, stop)


@pytest.mark.parametrize("bad_physics", [False, True])
def test_optional_physics_and_bounded_metadata(tmp_path, monkeypatch, bad_physics):
    folder = tmp_path / "maps"
    folder.mkdir()
    path = folder / "de_demo.gltf"
    (folder / "tile.png").write_bytes(b"fixture")
    doc = scene([entity(10, 2)])
    path.write_text(json.dumps(doc))
    if bad_physics:
        (folder / "de_demo_physics.gltf").write_text("{")
    vpk = tmp_path / "de_demo.vpk"
    vpk.write_bytes(b"bounded")
    report = {}
    replay_cache.normalize_export_paths(path, placements=report)
    assert not any("extras" in n for n in json.loads(path.read_bytes())["nodes"])
    budget = asset_limits.MapBudget(tmp_path, tmp_path, threading.Event())
    replay_cache.write_instance_report(path, vpk, inventory.source_stamp(vpk), report, budget)
    result = json.loads((tmp_path / inventory.FILENAME).read_bytes())
    assert result["physics"]["status"] == ("unreadable" if bad_physics else "absent")
    assert result["collider_binding"] == "absent"
    monkeypatch.setattr(inventory, "MAX_REPORT", 500)
    raw = inventory.encode(result["vpk_sha256"], result["gltf_sha256"], report, result["physics"])
    assert len(raw) < 500 and json.loads(raw)["visual"] == {"status": "report_limit"}


@pytest.mark.parametrize("constraint", ["entries", "bytes", "disk", "report", "absent", "partial_write"])
def test_optional_report_never_displaces_valid_map(local, monkeypatch, constraint):
    _, client, root, vpk = local
    vpk.write_bytes(b"fixture revision")
    clean = scene([{"mesh": 0, "translation": [1, 0, 0]}])
    visual = clean if constraint in ("absent", "bytes") else scene([entity(KEY, 1)])
    # Node metadata is private. The exporter stores the material's paint rule separately.
    for doc in (visual, clean):
        doc["materials"][0]["extras"] = {"vmat": {
            "ShaderName": "csgo_simple.vfx", "IntParams": {"F_PAINT_VERTEX_COLORS": 0}}}
    calls = []

    def launch(args, **kwargs):
        child = maps.Process(args, **kwargs)
        calls.append(child)
        folder = child.stage / "maps"
        folder.mkdir()
        (folder / "de_nuke.gltf").write_text(json.dumps(visual))
        (folder / "tile.png").write_bytes(b"fixture")
        return child

    if constraint in ("entries", "absent"):
        # export, maps, scene, texture, completion marker. No sixth entry.
        monkeypatch.setattr(asset_limits, "MAP_ENTRIES", 5)
    elif constraint == "bytes":
        # Leave enough for the normalized JSON and marker, but not the report.
        monkeypatch.setattr(asset_limits, "MAP_BYTES", len(json.dumps(clean)) + 100)
    elif constraint == "disk":
        def reserve(folder, incoming):
            if 64 < incoming < asset_limits.GLTF_BYTES:
                raise OSError("not enough space for optional report")
        monkeypatch.setattr(asset_limits, "require_disk", reserve)
    elif constraint == "partial_write":
        path_type = type(vpk)
        original = path_type.open

        def partial(path, *args, **kwargs):
            f = original(path, *args, **kwargs)
            if path.name == inventory.FILENAME:
                write = f.write

                def interrupted(data):
                    write(data[:1])
                    raise OSError("short write")
                f.write = interrupted
            return f
        monkeypatch.setattr(path_type, "open", partial)
    else:
        monkeypatch.setattr(inventory, "MAX_REPORT", 64)
    monkeypatch.setattr(server.subprocess, "Popen", launch)
    ready = publish(client, "de_nuke")
    assert ready["status"] == "ready", ready
    assert len(calls) == 1
    assert client.get(ready["url"]).json() == clean
    assert not (root / ready["cache_key"] / inventory.FILENAME).exists()
