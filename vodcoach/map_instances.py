"""Private Source2Viewer 21.2 placement inventory. Never a replay visibility rule."""
import hashlib
import json
import math
import re
import stat
from collections import Counter

from . import asset_limits

FILENAME = ".aq-map-instances-v1.json"
MAX_REPORT = 4 << 20
# Record only classes relevant to breakage or movement. Count ID collisions
# against *all* exported nodes, including ones outside this list.
_CLASSES = {
    "func_breakable", "func_breakable_surf", "prop_dynamic", "prop_dynamic_override",
    "prop_physics", "prop_physics_multiplayer", "func_door", "func_door_rotating",
    "prop_door_rotating", "func_movelinear", "func_physbox",
}


def _digest(value):
    return hashlib.sha256(json.dumps(value, separators=(",", ":"), sort_keys=True).encode()).hexdigest()


def _hammer(value):
    # Preserve the complete namespace and large integer IDs. Never interpret a
    # Hammer key as a DEM slot, serial, targetname or model resource ID.
    if type(value) is int:
        value = str(value)
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,20}(?::[0-9]{1,20}){0,7}", value):
        return None
    parts = [int(part) for part in value.split(":")]
    if not parts[-1] or max(parts) >= 1 << 64:
        return None
    return _digest(parts)


def _model(value):
    if not isinstance(value, str) or not 0 < len(value) <= 1024:
        return None
    ref = value.replace("\\", "/")
    if ":" in ref or not ref.lower().endswith(".vmdl") or any(p in ("", ".", "..") for p in ref.split("/")):
        return None
    return _digest(ref)


def _transform(node):
    # The published glTF placement already includes parent entity lumps and
    # Source-to-glTF conversion. Don't apply the raw origin/angles a second time.
    trs = {"translation": [0, 0, 0], "rotation": [0, 0, 0, 1], "scale": [1, 1, 1]}
    if "matrix" in node:
        if trs.keys() & node.keys():
            return None
        trs = {"matrix": [0] * 16}
    result = {}
    for key, default in trs.items():
        vector = node.get(key, default)
        if (not isinstance(vector, list) or len(vector) != len(default) or
                not all(type(v) in (int, float) and -1e30 < v < 1e30 for v in vector)):
            return None
        result[key] = vector
    if "matrix" in result:
        if result["matrix"][3::4] != [0, 0, 0, 1]:
            return None
    elif 0 in result["scale"] or not math.isclose(sum(v*v for v in result["rotation"]), 1, abs_tol=1e-4):
        return None
    return result


def _roots(doc):
    index = doc.get("scene", 0)
    if type(index) is not int or not 0 <= index < len(doc["scenes"]):
        return set()
    scene = doc["scenes"][index]
    roots = Counter(scene["nodes"])
    for node in doc["nodes"]:
        for child in node.get("children", []):
            roots.pop(child, None)
    return {i for i, n in roots.items() if type(i) is int and n == 1}


def _mesh(doc, node):
    index = node.get("mesh")
    meshes = doc.get("meshes", [])
    if (type(index) is not int or not 0 <= index < len(meshes) or "skin" in node
            or "EXT_mesh_gpu_instancing" in node.get("extensions", {}) or node.get("children")):
        return None
    primitives = meshes[index].get("primitives")
    if not isinstance(primitives, list) or not primitives:
        return None
    position = primitives[0].get("attributes", {}).get("POSITION")
    if type(position) is int and 0 <= position < len(doc.get("accessors", [])):
        return index
    return None


def take_visual(doc, report):
    """Remove raw entity properties even when we cannot describe a placement."""
    nodes = doc.get("nodes", [])
    extras = {i: node.pop("extras") for i, node in enumerate(nodes) if "extras" in node}
    if len(nodes) > asset_limits.MAP_ENTRIES:
        report.update(status="node_limit")
        return bool(extras)
    props = {}
    for i, obj in extras.items():
        if not isinstance(obj, dict):
            continue
        # EntityLump accesses properties case-insensitively. Two spellings of
        # a key can also hide a collision with an otherwise unique placement.
        fields = {}
        for key, value in obj.items():
            key = key.lower()
            if key in ("hammeruniqueid", "classname", "model"):
                if key in fields:
                    report.update(status="conflicting_properties")
                    return True
                fields[key] = value
        if fields:
            props[i] = fields
    ids = {i: _hammer(obj.get("hammeruniqueid")) for i, obj in props.items()}
    counts = Counter(ids.values())
    roots = _roots(doc) if props else set()
    rows = []
    for i, obj in props.items():
        kind = obj.get("classname")
        if not isinstance(kind, str) or kind not in _CLASSES:
            continue
        node = nodes[i]
        key, model = ids[i], _model(obj.get("model"))
        transform = _transform(node) if i in roots else None
        mesh = _mesh(doc, node)
        # VRF may copy one entity to multiple mesh nodes or place its extras
        # only on a skeleton. Neither case establishes a single visual mesh.
        if key is None:
            status = "unsupported_id" if "hammeruniqueid" in obj else "missing_id"
        elif counts[key] != 1:
            status = "repeated_id"
        elif model is None:
            status = "missing_model"
        elif transform is None or mesh is None:
            status = "no_direct_placement"
        else:
            status = "unique_export_node"
        rows.append({"node": i, "mesh": mesh, "kind": kind, "hammer_sha256": key,
                     "model_sha256": model, "transform": transform, "status": status})
    report.update(status="observed" if props else "no_entity_properties",
                  nodes_with_properties=len(props), placements=rows)
    return bool(extras)


def physics_groups(doc):
    """VRF drops the source entity before grouping collision shapes."""
    if doc["asset"]["version"] != "2.0" or len(doc["nodes"]) > asset_limits.MAP_ENTRIES:
        return {"status": "unsupported"}
    roots = _roots(doc)
    groups = []
    for i, node in enumerate(doc["nodes"]):
        meta = node.get("extras")
        if not isinstance(meta, dict):
            continue
        group, surface, tags = (meta.get(k) for k in ("CollisionGroup", "SurfaceProperty", "InteractAs"))
        transform = _transform(node) if i in roots else None
        mesh = _mesh(doc, node)
        if (transform is None or mesh is None or not isinstance(group, str) or not isinstance(surface, str)
                or not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags)):
            continue
        groups.append({"node": i, "mesh": mesh, "group_sha256": _digest([group, surface, tags]),
                       "transform_sha256": _digest(transform)})
    return {"status": "no_entity_key", "nodes": len(doc["nodes"]), "groups": groups}


def source_stamp(vpk):
    info = vpk.lstat()
    if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("Недопустимый VPK карты")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def source_digest(vpk, stamp, shutdown):
    digest = hashlib.sha256()
    remaining = stamp[2]
    if not 0 < remaining <= asset_limits.MAP_BYTES:
        return None
    with vpk.open("rb") as stream:
        while remaining:
            if shutdown.is_set():
                raise asset_limits.AssetLimit("Подготовка карты остановлена при закрытии приложения.")
            chunk = stream.read(min(1 << 20, remaining))
            if not chunk:
                raise ValueError("Неполный VPK карты")
            digest.update(chunk)
            remaining -= len(chunk)
        if stream.read(1) or source_stamp(vpk) != stamp:
            raise ValueError("VPK карты изменился при экспорте")
    return digest.hexdigest()


def encode(vpk_digest, scene_digest, visual, physics):
    data = {"schema": "aqviro.map-instances.v1", "vpk_sha256": vpk_digest,
            "gltf_sha256": scene_digest, "visual": visual, "physics": physics,
            "dem_revision": "unverified", "network_binding": "absent", "collider_binding": "absent"}
    if not vpk_digest:
        data.update(visual={"status": "no_revision"}, physics={"status": "no_revision"})
    raw = json.dumps(data, separators=(",", ":"), allow_nan=False).encode()
    if len(raw) > MAX_REPORT:
        # Never truncate the set and accidentally turn a duplicate into a unique ID.
        data.update(visual={"status": "report_limit"}, physics={"status": "report_limit"})
        raw = json.dumps(data, separators=(",", ":")).encode()
    return raw if len(raw) <= MAX_REPORT else b""
