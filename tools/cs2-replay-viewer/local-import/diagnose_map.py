"""Read a local desktop map export or Source2Viewer 21.2 stderr. No extraction or writes."""
import argparse
import json
import os
import re
from collections import Counter
from pathlib import Path

from pack_assets import MIB, TextureTableLimit, check_texture_tables, dependency, plain, read, require


def log_signals(path):
    # GameFileLoader.FindFile and CLI.StderrLogger in ValveResourceFormat 21.2.
    # A failed lookup says nothing about which VPK volumes are installed.
    names = {"vmat": set(), "vtex": set()}
    events = Counter()
    lines = read(path, MIB).decode("utf-8-sig")
    require("\x00" not in lines)
    for line in lines.splitlines():
        match = re.fullmatch(r'Failed to load "([^"]+\.(vmat|vtex)_c)"', line, re.I)
        if match:
            names[match[2].lower()].add(match[1])
        elif line.startswith("Failed to open vpk '") and "' - " in line:
            events["vpk_open_errors"] += 1
        elif line.lstrip().startswith("at ValveResourceFormat.Resource.Read("):
            events["resource_read_frames"] += 1
        elif line.lstrip().startswith("at ValveResourceFormat.IO.GltfModelExporter.GenerateGLTFMaterialFromRenderMaterial("):
            events["material_export_frames"] += 1
        elif line in ("System.InvalidOperationException: Failed to create ORM texture bitmap",
                      "Exception: System.InvalidOperationException: Failed to create ORM texture bitmap"):
            events["orm_bitmap_errors"] += 1
    return {
        "lookup_misses": {kind: len(values) for kind, values in names.items()},
        "signals": dict(events), "cause": "unknown",
    }


def file_state(scene, entry, suffix, limit):
    uri = entry.get("uri")
    if not isinstance(uri, str):
        return "embedded_unknown" if uri is None and "bufferView" in entry else "invalid_uri"
    if uri.startswith("data:"):
        return "embedded_unknown"
    try:
        path = dependency(scene, uri, suffix)
        info = plain(path)
        size = info.st_size
        if size > limit:
            return "over_limit"
        if suffix == ".bin":
            declared = entry.get("byteLength")
            return "size_match" if type(declared) is int and size == declared > 0 else "size_mismatch"
        if not size:
            return "empty"
        with path.open("rb") as stream:
            require(os.path.samestat(info, os.fstat(stream.fileno())))
            return "png_signature" if stream.read(8) == b"\x89PNG\r\n\x1a\n" else "bad_signature"
    except FileNotFoundError:
        return "missing"
    except ValueError:
        return "rejected"
    except OSError:
        return "io_error"


def lookup(table, index):
    if type(index) is int and 0 <= index < len(table):
        return table[index]
    return None


def inspect_primitive(doc, item, images):
    if "material" not in item:
        return ["no_material"]
    material = lookup(doc.get("materials", []), item["material"])
    if material is None:
        return ["invalid_material"]
    attrs = item.get("attributes", {})
    pbr = material.get("pbrMetallicRoughness", {})
    if not isinstance(pbr, dict) or not isinstance(attrs, dict):
        return ["invalid_pbr_or_attributes"]
    if "baseColorTexture" not in pbr:
        if "COLOR_0" in attrs or material.get("extensions"):
            return ["other_color_unknown"]
        factor = pbr.get("baseColorFactor", [1, 1, 1, 1])
        if (not isinstance(factor, list) or len(factor) != 4 or
                not all(type(v) in (float, int) and 0 <= v <= 1 for v in factor)):
            return ["invalid_factor"]
        return ["constant_base" if "baseColorFactor" in pbr else "default_base"]
    color = pbr["baseColorTexture"]
    if not isinstance(color, dict):
        return ["invalid_texture"]
    texture = lookup(doc.get("textures", []), color.get("index"))
    issues = []
    if texture is None:
        issues.append("invalid_texture")
    elif "source" not in texture and texture.get("extensions"):
        issues.append("texture_extension_unknown")
    else:
        state = lookup(images, texture.get("source"))
        if state is None:
            issues.append("invalid_image")
        elif state != "png_signature":
            issues.append("image_" + state)
    uv = color.get("texCoord", 0)
    if color.get("extensions"):
        issues.append("uv_extension_unknown")
    elif type(uv) is not int or uv < 0:
        issues.append("invalid_texcoord")
    elif f"TEXCOORD_{uv}" not in attrs:
        issues.append("missing_uv")
    else:
        accessor = lookup(doc.get("accessors", []), attrs[f"TEXCOORD_{uv}"])
        if accessor is None or accessor.get("type") != "VEC2":
            issues.append("invalid_uv_accessor")
    return issues or ["texture_uv_links"]


def inspect_scene(scene):
    require(scene.suffix == ".gltf")
    raw = read(scene, 8 * MIB)
    require(sum(raw.count(c) for c in (b"{", b"[", b",")) <= 1500000)
    doc = json.loads(raw.decode("utf-8-sig"))
    require(doc["asset"]["version"] == "2.0" and doc["meshes"])
    check_texture_tables(doc)
    for name in ("images", "textures"):
        require(all(isinstance(x, dict) for x in doc.get(name, [])))
    for name, limit in (("meshes", 16000), ("buffers", 1), ("materials", 4096), ("accessors", 40000)):
        table = doc.get(name, [])
        require(isinstance(table, list) and len(table) <= limit and all(isinstance(x, dict) for x in table))
    binary = (file_state(scene, doc["buffers"][0], ".bin", 256 * MIB)
              if doc.get("buffers") else "no_buffer")
    images = [file_state(scene, entry, ".png", 24 * MIB) for entry in doc.get("images", [])]
    counts = Counter()
    examples = {}
    total = 0
    for mesh_id, mesh in enumerate(doc["meshes"]):
        require(isinstance(mesh["primitives"], list))
        for index, item in enumerate(mesh["primitives"]):
            total += 1
            require(total <= 20000 and isinstance(item, dict))
            for reason in inspect_primitive(doc, item, images):
                counts[reason] += 1
                if counts[reason] <= 3:
                    examples.setdefault(reason, []).append([mesh_id, index])
    image_examples = {}
    for index, state in enumerate(images):
        if state != "png_signature" and len(image_examples.setdefault(state, [])) < 3:
            image_examples[state].append(index)
    return {"bin": binary, "images": dict(Counter(images)), "image_examples": image_examples,
            "primitives": total,
            "findings": dict(counts), "mesh_primitive_examples": examples}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--scene", type=Path)
    cli.add_argument("--log", type=Path)
    args = cli.parse_args()
    if not args.scene and not args.log:
        cli.error("Укажите --scene и/или --log")
    report = {"scene": "unknown", "cli": "unknown"}
    failed = False
    for key, path, check in (("scene", args.scene, inspect_scene), ("cli", args.log, log_signals)):
        if path is None:
            continue
        try:
            require(not str(path).startswith(("//", "\\\\")))
            report[key] = check(path.absolute())
        except TextureTableLimit as exc:
            report[key] = {"table_limits": exc.excess, "dependencies": "unknown"}
            failed = True
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
            report[key] = "unknown_rejected"
            failed = True
    print(json.dumps(report, sort_keys=True))
    return 2 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
