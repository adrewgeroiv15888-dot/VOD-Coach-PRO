"""Read-only census for the saved installation. No raw VRF output crosses the helper."""

import hashlib
import json
import os
import re
import subprocess
import time
from itertools import islice
from pathlib import Path

from . import asset_limits, map_instances, replay_cache

_PUBLIC = frozenset(
    ["de_ancient", "de_anubis", "de_cache", "de_dust2", "de_inferno", "de_mirage", "de_nuke", "de_vertigo"]
)
_FIELDS = frozenset(
    [
        "m_worldLightingInfo",
        "m_lightMaps",
        "m_nLightmapVersionNumber",
        "m_nLightmapGameVersionNumber",
        "m_vLightmapUvScale",
        "m_worldNodes",
        "m_entityLumps",
    ]
)
_COUNTS = [
    "Headers",
    "PhysBlocks",
    "EntityData",
    "NodeData",
    "Problems",
    "TextureLines",
    "Matched",
    "Unresolved",
]
_ERRORS = (
    OSError,
    ValueError,
    KeyError,
    TypeError,
    AttributeError,
    IndexError,
    RecursionError,
    asset_limits.AssetLimit,
    subprocess.SubprocessError,
)


def _project(raw):
    data = json.loads(raw)
    if not re.fullmatch("[0-9a-f]{64}", data["Revision"]):
        raise ValueError
    status = data["WorldStatus"]
    if status not in ("observed_lines", "world_unavailable", "tool_failed", "unrecognized_output"):
        raise ValueError
    counts = {key: data[key] for key in _COUNTS}
    fields = data["Fields"] or {}
    if (
        not isinstance(fields, dict)
        or set(fields) - _FIELDS
        or any(type(n) is not int or not 0 <= n <= 1 << 20 for n in (*fields.values(), *counts.values()))
        or counts["TextureLines"] != counts["Matched"] + counts["Unresolved"]
        or bool(fields) != (status == "observed_lines")
    ):
        raise ValueError
    if not fields:
        for key in ("Matched", "TextureLines", "Unresolved"):
            counts.pop(key)
    else:
        counts["world_rerl_local_lines"] = counts.pop("Matched")
    return {"vpk_sha256": data["Revision"], "world": status, "field_lines": fields, **counts}


def _scene(data, vpk, revision):
    name = vpk.stem
    base = data / "3d_maps" / name / replay_cache.export_cache_key(vpk)
    for folder in replay_cache.map_revisions(base):
        replay_cache.map_path(data, folder)
        if not folder.is_dir() or not replay_cache.map_complete(folder, name):
            continue

        def read(relative, limit=asset_limits.GLTF_BYTES, *, folder=folder):
            return replay_cache._bounded(replay_cache.map_path(data, folder / relative), limit)

        info = json.loads(read(map_instances.FILENAME, map_instances.MAX_REPORT))
        if info["schema"] != "aqviro.map-instances.v1" or info["vpk_sha256"] != revision:
            return {"visual": "revision_mismatch", "physics": "unknown"}
        raw = read(f"maps/{name}.gltf")
        if hashlib.sha256(raw).hexdigest() != info["gltf_sha256"]:
            return {"visual": "digest_mismatch", "physics": "unknown"}
        doc = replay_cache._decode_scene(raw)
        if doc["asset"]["version"] != "2.0":
            raise ValueError
        attrs = [p["attributes"] for mesh in doc["meshes"] for p in mesh["primitives"]]
        result = {
            "visual": "manifest_digest_match",
            "physics": "unknown",
            "primitives": len(attrs),
            "materials": len(doc.get("materials", [])),
            "texcoord1_declared": sum("TEXCOORD_1" in a for a in attrs),
        }
        if info["physics"].get("gltf_sha256"):
            try:
                physics = read(f"maps/{name}_physics.gltf")
                if hashlib.sha256(physics).hexdigest() == info["physics"]["gltf_sha256"]:
                    groups = map_instances.physics_groups(replay_cache._decode_scene(physics))
                    result.update(physics="manifest_digest_match")
                    if "groups" in groups:
                        result["physics_groups"] = len(groups["groups"])
                else:
                    result["physics"] = "digest_mismatch"
            except _ERRORS:
                pass
        return result
    return {"visual": "no_current_export", "physics": "unknown"}


def collect(root: Path, data: Path, tool: Path, run, shutdown):
    helper = tool.with_name("aq-map-probe.exe")
    tool_stamp = map_instances.source_stamp(tool)
    if not 0 < tool_stamp[2] <= 512 << 20 or not map_instances.source_stamp(helper)[2]:
        raise ValueError
    pin = map_instances.source_digest(tool, tool_stamp, shutdown)
    if not pin:
        raise ValueError
    maps = replay_cache.map_path(root, root / "game/csgo/maps")
    with os.scandir(maps) as entries:
        files = list(islice(entries, 8193))
    if len(files) > 8192:
        raise ValueError
    levels = {}
    for entry in files:
        key = entry.name.lower()
        if re.fullmatch(r"de_[a-z0-9_]{2,48}\.vpk", key) and not re.search(r"_\d{3,5}\.vpk$", key):
            levels[key] = entry.name if key not in levels else None
    if len(levels) > 256:
        raise ValueError
    rows = []
    deadline = time.monotonic() + 600
    for key, filename in sorted(levels.items()):
        name = key[:-4]
        row = {
            "map": name if name in _PUBLIC else f"local-{len(rows) + 1:03d}",
            "world": "unavailable",
            "visual": "unknown",
            "physics": "unknown",
            **dict.fromkeys(
                (
                    "Atlas",
                    "Probes",
                    "UVBinding",
                    "MaterialBinding",
                    "InstanceBinding",
                    "ColliderBinding",
                    "DEMRevision",
                ),
                "unknown",
            ),
        }
        rows.append(row)
        if not filename or (os.name != "nt" and filename != key):
            row["world"] = "ambiguous_or_unsupported_case"
            continue
        if shutdown.is_set():
            raise ValueError
        if time.monotonic() >= deadline:
            row["world"] = "time_limit"
            continue
        try:
            vpk = replay_cache.map_path(root, maps / key)
            stamp = map_instances.source_stamp(vpk)
            completed = run([str(helper), str(vpk), pin], cwd=tool.parent, timeout=90, asset=True)
            if completed.returncode:
                continue
            sample = _project(completed.stdout)
            try:
                sample.update(_scene(data, vpk, sample["vpk_sha256"]))
            except _ERRORS:
                pass
            if stamp == map_instances.source_stamp(vpk) and tool_stamp == map_instances.source_stamp(tool):
                row.update(sample)
            else:
                row["world"] = "changed"
        except _ERRORS:
            continue
    return {"schema": "aqviro.desktop-map-evidence.v1", "vrf_sha256": pin, "maps": rows}
