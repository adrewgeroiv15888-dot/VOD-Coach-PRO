"""Offline-only exporter for the user's own trusted desktop cache (Python 3.10+)."""
import argparse
from functools import lru_cache
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import subprocess
import tempfile

MIB = 1 << 20
CAP = 384 * MIB
PISTOLS = ("pist_glock18", "pist_usp_silencer")
POV_MODELS = ("snip_awp", "pist_deagle", *PISTOLS)
KEY = r"(?:v4-[a-f0-9]{20}|v[23]-[0-9]+-[0-9]+)"


def require(ok):
    if not ok:
        raise ValueError("Неподдерживаемая структура, путь или размер кэша")


class TextureTableLimit(ValueError):
    def __init__(self, excess):
        self.excess = excess
        details = ", ".join(f"{key}={item['count']}>{item['limit']}" for key, item in excess.items())
        super().__init__(f"Превышен лимит ZQA: {details}")


def check_texture_tables(doc):
    # Mirror assets.mjs validated() before opening any external dependencies.
    excess = {}
    for name in ("images", "textures"):
        table = doc.get(name, [])
        require(isinstance(table, list))
        if len(table) > 512:
            excess[name] = {"count": len(table), "limit": 512}
    if excess:
        raise TextureTableLimit(excess)


def plain(path, directory=False):
    for p in [*reversed(path.parents), path]:
        s = p.lstat()
        require(not (getattr(s, "st_file_attributes", 0) & 1024))
        if p != path or directory:
            require(stat.S_ISDIR(s.st_mode))
        else:
            require(stat.S_ISREG(s.st_mode) and s.st_nlink == 1)
    return s


def read(path, limit):
    s = plain(path)
    require(0 < s.st_size <= limit)
    with path.open("rb") as f:
        require(os.path.samestat(s, os.fstat(f.fileno())))
        data = f.read(s.st_size + 1)
        require(len(data) == s.st_size and os.fstat(f.fileno()).st_mtime_ns == s.st_mtime_ns)
    return data


def dependency(path, uri, suffix):
    # Only maps can reference subdirectories. Keep all components below
    # the glTF directory and let plain() check each one before opening.
    require(isinstance(uri, str) and 0 < len(uri) <= 240 and uri.lower().endswith(suffix))
    parts = uri.split("/")
    require(len(parts) <= (16 if path.suffix == ".gltf" else 1))
    for part in parts:
        require(re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]*", part) and not part.endswith("."))
        require(not re.fullmatch(r"CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", part.split(".")[0], re.I))
    return path.parent.joinpath(*parts)


def ref(path, uri, suffix, limit):
    return read(dependency(path, uri, suffix), limit)


def candidates(root, pattern):
    if not root.exists():
        return []
    plain(root, True)
    paths = []
    with os.scandir(root) as items:
        for index, entry in enumerate(items):
            require(index < 128)
            if re.fullmatch(pattern, entry.name):
                paths.append(root / entry.name)
    return sorted(paths)


def choose(paths, key):
    if key:
        paths = [p for p in paths if p.name == key]
    if len(paths) > 1:
        raise ValueError("Несколько версий. Укажите ключ из списка: " + ", ".join(p.name for p in paths))
    return paths[0] if paths else None


def agent_candidates(data, agent_key=None):
    markers = tuple(tag + ".current" for tag in ("ct", "t", *POV_MODELS))
    folders = candidates(data / "3d_agents", KEY)
    for folder in folders:
        plain(folder, True)
    primaries = [d for d in folders if any((d / f).exists() for f in markers)]
    agents = primaries
    if agent_key or not primaries:
        agents = [d for d in folders if d in primaries or (d / "ct.glb").exists() or (d / "t.glb").exists()]
    if not agents:
        agents = [d for d in folders if any((d / name).exists() and (d / (name+".source.json")).exists()
                                            for name in ("step.wav", "glock.event1.wav"))]
    return agents


def resolve(data, name, map_key=None, agent_key=None, *, strict_markers=False):
    plain(data, True)
    require(re.fullmatch("de_[a-z0-9_]{2,40}", name))
    maps = []
    for p in candidates(data / "3d_maps" / name, r"v4-[0-9a-f]{20}(?:-r[1-4])?"):
        if map_key and p.name != map_key:
            continue
        marker = p / ".extraction-complete"
        path = p / "maps" / (name + ".gltf")
        if marker.exists() and read(marker, 64) == name.encode() and path.exists():
            if json.loads(read(path, 8*MIB), object_hook=strip_extras).get("images"):
                maps.append(p)
    root = choose(maps, map_key)
    if not root:
        raise ValueError("Нет готовой карты с текстурами. Подготовьте её в настольной версии.")
    files = {"map": root / "maps" / (name + ".gltf")}
    # Desktop can publish POV independently of either side. Prefer marker
    # directories over their GLB leaves, even when only a weapon is ready.
    agents = agent_candidates(data, agent_key)
    cache = choose(agents, agent_key)
    if agent_key and not cache:
        raise ValueError("Не найден выбранный кэш агентов")
    if cache:
        for side in ("ct", "t"):
            directory = cache
            marker = cache / (side + ".current")
            if marker.exists():
                k = read(marker, 32).decode("ascii")
                require(re.fullmatch(KEY, k))
                directory = cache.parent / k
            model = directory / (side + ".glb")
            if strict_markers and marker.exists():
                require(model.exists())
            if model.exists():
                files[side] = model
        for gun in POV_MODELS:
            marker = cache / (gun + ".current")
            folder = cache
            if marker.exists():
                k = read(marker, 32).decode("ascii")
                require(re.fullmatch(KEY, k))
                folder = cache.parent / k
            parts = {gun: folder / (gun+".glb"), gun+"_arms": folder / "arms.glb",
                     gun+"_idle": folder / (gun+".v2.json")}
            if all(p.exists() for p in parts.values()):
                files.update(parts)
            else:
                require(not strict_markers or not marker.exists())
                print(gun, "нет комплекта POV")
    return files


def strip_extras(obj):
    obj.pop("extras", None)
    return obj


class _PaintOff(dict):
    """In-memory marker only. No VMAT properties or new keys in ZQA."""


def strip_map_extras(obj):
    # Match prepareVertexPaint in map-materials.ts before discarding the evidence.
    extras = obj.pop("extras", None)
    vmat = extras.get("vmat") if isinstance(extras, dict) else None
    if isinstance(vmat, dict) and vmat.get("ShaderName") in ("csgo_simple.vfx", "csgo_complex.vfx"):
        flags = vmat.get("IntParams")
        if isinstance(flags, dict):
            paint = flags.get("F_PAINT_VERTEX_COLORS")
            vertex = flags.get("F_VERTEX_COLOR", 0)
            if type(paint) is int and paint == 0 and type(vertex) is int and vertex == 0:
                return _PaintOff(obj)
    return obj


def apply_map_paint(doc):
    # VRF can emit COLOR_0 even with paint disabled. Unbind only this primitive:
    # another material may still use the exact same accessor and buffer.
    if doc["asset"].get("generator") != "Source 2 Viewer 21.2.0.0 - https://valveresourceformat.github.io":
        return
    disabled = {i for i, m in enumerate(doc.get("materials", [])) if isinstance(m, _PaintOff)}
    if disabled:
        for mesh in doc["meshes"]:
            for primitive in mesh["primitives"]:
                index = primitive.get("material")
                if type(index) is int and index in disabled:
                    primitive["attributes"].pop("COLOR_0", None)


def align(data, pad=b"\0"):
    data.extend(pad * (-len(data) % 4))


def check_image_pixels(doc, binary, role):
    # Same per-section IHDR budget as assets.mjs validated(), including repeated views.
    limit = {"map": 96, "pist_deagle": 56}.get(role, 48) * MIB
    pixels = 0
    for image in doc.get("images", []):
        index = image["bufferView"]
        require(image["mimeType"] == "image/png" and type(index) is int and 0 <= index < len(doc["bufferViews"]))
        view = doc["bufferViews"][index]
        start, size = view.get("byteOffset", 0), view["byteLength"]
        require(view["buffer"] == 0 and type(start) is int and type(size) is int and
                start >= 0 and 33 <= size <= 24*MIB and start + size <= len(binary))
        signature, chunk, width, height = struct.unpack_from(">8s4x4sII", binary, start)
        require(signature == b"\x89PNG\r\n\x1a\n" and chunk == b"IHDR" and
                0 < width <= 4096 and 0 < height <= 4096)
        pixels += width * height
    if pixels > limit:
        raise ValueError(f"Превышен лимит ZQA для {role}: пиксели PNG {pixels}>{limit}")


def item(table, index):
    require(isinstance(table, list) and type(index) is int and 0 <= index < len(table))
    return table[index]


def rest_matrix(node, matrix):
    """Apply an unscaled joint's local transform to a column-major bind matrix."""
    require(set(node) <= {"name", "rotation", "translation", "children"})
    x, y, z, w = node.get("rotation", [0, 0, 0, 1])
    require(abs(x*x + y*y + z*z + w*w - 1) < 1e-6)
    tx, ty, tz = node.get("translation", [0, 0, 0])
    result = []
    for i in range(0, 16, 4):
        a, b, c, d = matrix[i:i+4]
        # Rotate by q using t = 2 cross(q.xyz, v), v' = v + q.w t + cross(q.xyz,t).
        u, v, r = 2*(y*c-z*b), 2*(z*a-x*c), 2*(x*b-y*a)
        result.extend((a+w*u+y*r-z*v+tx*d, b+w*v+z*u-x*r+ty*d, c+w*r+x*v-y*u+tz*d, d))
    return result


def rigid_props(doc, binary):
    """Map skins are forbidden in ZQA. Accept only a provably rigid rest pose."""
    skins = doc["skins"]
    require(not doc.get("animations") and len(doc["scenes"]) == 1 and len(skins) <= 512)
    nodes, roots = doc["nodes"], doc["scenes"][0]["nodes"]
    require(len(nodes) <= 16000)
    parents = {}
    pending = [(root, None) for root in roots]
    while pending:
        index, parent = pending.pop()
        node = item(nodes, index)
        require(index not in parents)
        parents[index] = parent
        pending.extend((child, index) for child in node.get("children", []))

    def packed(index, kind, component, stride, count):
        a = item(doc["accessors"], index)
        v = item(doc["bufferViews"], a["bufferView"])
        require(a["type"] == kind and a["componentType"] == component and a["count"] == count
                and not a.get("sparse") and not a.get("byteOffset") and v["buffer"] == 0
                and v.get("byteStride", stride) == stride and v["byteLength"] == stride * count)
        start = v.get("byteOffset", 0)
        require(type(start) is int and 0 <= start <= len(binary) - v["byteLength"])
        return memoryview(binary)[start:start + v["byteLength"]]

    rigid, other, moved = {}, set(), set()
    for i, node in enumerate(nodes):
        if "skin" not in node:
            if "mesh" in node:
                other.add(node["mesh"])
            continue
        skin = item(skins, node["skin"])
        require(set(node) <= {"mesh", "name", "skin"} and i in roots and set(skin) == {"joints", "inverseBindMatrices"})
        joints = skin["joints"]
        count = len(joints)
        require(0 < count <= 512 and len(set(joints)) == count)
        raw = packed(skin["inverseBindMatrices"], "MAT4", 5126, 64, count)
        # In the common parent space every joint * inverseBind must agree.
        # Normalized weights then give the same transform for every vertex.
        require(all(j in parents for j in joints))
        common = parents[joints[0]]
        for k, joint in enumerate(joints):
            matrix = struct.unpack_from("<16f", raw, k*64)
            require(matrix[3::4] == (0, 0, 0, 1))
            local = matrix
            for _ in range(64):
                local = rest_matrix(item(nodes, joint), local)
                joint = parents[joint]
                if joint == common:
                    break
            else:
                raise ValueError("Слишком глубокая иерархия карты")
            if k == 0:
                reference = local
                node["matrix"] = matrix
            elif not all(abs(a-b) <= 1e-6 for a, b in zip(reference, local)):
                raise ValueError("Разные матрицы позы карты")
        del node["skin"]
        nodes[joints[0]].setdefault("children", []).append(i)
        moved.add(i)
        mesh = node["mesh"]
        rigid[mesh] = min(count, rigid.get(mesh, count))
    require(not other.intersection(rigid))
    for mesh, joint_count in rigid.items():
        for prim in item(doc["meshes"], mesh)["primitives"]:
            attrs = prim["attributes"]
            count = item(doc["accessors"], attrs["POSITION"])["count"]
            require(type(count) is int and 0 < count <= 5000000 and "JOINTS_1" not in attrs and "WEIGHTS_1" not in attrs)
            joints, weights = attrs.pop("JOINTS_0"), attrs.pop("WEIGHTS_0")
            require(item(doc["accessors"], weights).get("normalized") is True)
            require(max(packed(joints, "VEC4", 5121, 4, count)) < joint_count)
            values = packed(weights, "VEC4", 5121, 4, count)
            require(all(sum(row) == 255 for row in struct.iter_unpack("4B", values)))
    roots[:] = [i for i in roots if i not in moved]
    del doc["skins"]
    return len(moved)


@lru_cache(maxsize=1)
def png_helper():
    """Build trusted sibling source once, offline, outside the asset tree."""
    folder = tempfile.TemporaryDirectory(prefix="zqa-")
    exe = Path(folder.name) / "resize.exe"
    source = Path(__file__).resolve().parent / "pngresize" / "main.go"
    env = dict(os.environ, GO111MODULE="off", GOWORK="off", GOFLAGS="", GOENV="off",
               GOTOOLCHAIN="local", GOPROXY="off", CGO_ENABLED="0")
    go = shutil.which("go")
    if not go or not os.path.isabs(go) or not source.is_file():
        raise ValueError("Для уменьшения PNG нужны Go и pngresize/main.go")
    try:
        subprocess.run([go, "build", "-trimpath", "-o", exe, source], cwd=folder.name,
                       env=env, timeout=120, check=True, capture_output=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("Не удалось собрать pngresize. Проверьте установку Go.") from exc
    return folder, exe


def shrink_png(data, size, color):
    require(0 < len(data) <= 24*MIB and all(0 < n <= 4096 for n in size))
    folder, exe = png_helper()
    try:
        result = subprocess.run([exe, *map(str, size), "color" if color else "data"],
                                input=data, cwd=folder.name, capture_output=True, timeout=30, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("Не удалось уменьшить PNG") from exc
    require(33 <= len(result.stdout) <= 24*MIB and struct.unpack_from(">II", result.stdout, 16) == size)
    return result.stdout


def compact_images(path, doc, role, budget):
    """VRF external PNGs only. Rebuild tables without changing any texCoord or sampler."""
    images, textures = doc["images"], doc["textures"]
    require(len(doc["materials"]) <= 4096)
    for image in images:
        require(isinstance(image, dict) and set(image) <= {"uri", "name", "mimeType"})
        dependency(path, image["uri"], ".png")
    uses = {}
    for material in doc["materials"]:
        for obj in (material, material.get("pbrMetallicRoughness", {})):
            require(isinstance(obj, dict) and "extensions" not in obj)
            for key, info in obj.items():
                if key.endswith("Texture"):
                    require(key in ("baseColorTexture", "metallicRoughnessTexture", "normalTexture",
                                    "occlusionTexture", "emissiveTexture") and isinstance(info, dict))
                    index = info["index"]
                    item(textures, index)
                    uses.setdefault(index, []).append((obj, key))
    require(uses)
    sources, groups, dims = {}, {}, {}
    remaining = CAP
    source_pixels = 0
    for index, slots in uses.items():
        texture = textures[index]
        require(set(texture) <= {"source", "sampler", "name"})
        sampler = texture.get("sampler")
        if "sampler" in texture:
            item(doc["samplers"], sampler)
        source = texture["source"]
        image = item(images, source)
        if source not in sources:
            png = ref(path, image["uri"], ".png", min(24*MIB, remaining))
            remaining -= len(png)
            require(len(png) >= 33 and png[:16] == b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR")
            w, h = struct.unpack_from(">II", png, 16)
            require(0 < w <= 4096 and 0 < h <= 4096)
            source_pixels += w * h
            require(source_pixels <= 384*MIB)
            sources[source] = png
            dims[png] = (w, h)
        groups.setdefault((sources[source], sampler), []).extend(slots)

    # Keep every color, emissive and ORM binding. Drop only surplus normal-only groups.
    excess = max(0, len(groups) - 512)
    candidates = [k for k, slots in groups.items() if all(field == "normalTexture" for _, field in slots)]
    require(len(candidates) >= excess)
    dropped = 0
    for key in sorted(candidates, key=lambda k: (len(groups[k]), len(k[0])))[:excess]:
        for obj, field in groups.pop(key):
            del obj[field]
            dropped += 1
    textures.clear()
    used = {}
    colors, maps = set(), set()
    for (png, sampler), slots in groups.items():
        for obj, field in slots:
            obj[field]["index"] = len(textures)
            if field in ("baseColorTexture", "emissiveTexture"):
                colors.add(png)
            else:
                maps.add(png)
        texture = {"source": used.setdefault(png, len(used))}
        if sampler is not None:
            texture["sampler"] = sampler
        textures.append(texture)

    # Largest first, giving color four times the pixel allowance of a lighting map.
    sizes = {png: dims[png] for png in used}
    pixels = sum(w*h for w, h in sizes.values())
    require(budget >= len(sizes))
    while pixels > budget:
        png = max((p for p in sizes if max(sizes[p]) > 1), key=lambda p: math.prod(sizes[p]) / (4 if p in colors else 1))
        w, h = sizes[png]
        # Avoid halving a large color texture when only slightly over budget.
        scale = math.sqrt(max(0.25, 1 - (pixels - budget) / (w*h)))
        sizes[png] = max(1, int(w*scale)), max(1, int(h*scale))
        pixels -= w*h - math.prod(sizes[png])
    changed = {p for p in sizes if sizes[p] != dims[p]}
    require(not (changed & colors & maps))  # ambiguous color space
    print(f"{role}: PNG {len(images)} -> {len(used)}, pixels={pixels}, resize_planned={len(changed)}, "
          f"color_resize_planned={len(changed & colors)}, normal_slots_removed={dropped}")
    doc["images"] = [{} for _ in used]
    for png in used:
        yield shrink_png(png, sizes[png], png in colors) if png in changed else png


GLOCK = "pist_glock18"
SHOT_SOURCE = "animation/anims/viewmodel/pistol/pistol_glock18/shoot1_glock.vnmclip_c"


def shot_payload(path, evidence, parts):
    if not path or not re.fullmatch("v4-[0-9a-f]{20}", path.parent.name):
        return
    try:
        roles = (GLOCK, GLOCK+"_arms", GLOCK+"_idle")
        proof = json.loads(read(path.parent / "pist_glock18.binding", 512))
        if proof != [path.parent.name, *(evidence[k] for k in roles)]:
            return
        clip = evidence["shoot1"]
        duration, frames = clip["duration"], clip["frames"]
        require(type(duration) in (int, float) and 0 < duration <= 2)
        require(isinstance(frames, list) and 2 <= len(frames) <= 64)
        for f in frames:
            require(isinstance(f, list) and len(f) == evidence["width"])
            require(all(type(v) in (int, float) and abs(v) < 10000 for v in f))
            require(all(sum(v*v for v in f[i+3:i+7]) > 1e-8 for i in range(0, len(f), 7)))
        sizes = {k: n for k, n, _ in parts}
        hashes = {k: h for k, _, h in parts}
        payload = json.dumps([SHOT_SOURCE, [hashes[k] for k in roles], duration, frames],
                             allow_nan=False, separators=(",", ":")).encode()
        if len(payload) + sizes[GLOCK+"_idle"] <= 128*1024:
            return payload
    except (ValueError, KeyError, TypeError, OSError, OverflowError):
        return


def build(path, limit, role, compact_budget=None, *, evidence=None):
    if path.suffix == ".json":
        raw = read(path, 24*MIB)
        motion = json.loads(raw)
        require(path.name == motion["model"] + ".v2.json")
        names = motion["names"]
        frame = motion["clips"]["idle"]["frames"][0]
        require(0 < len(names) <= 512 and len(frame) == len(names)*7)
        payload = [names, frame]
        if motion["model"] in PISTOLS:
            model = motion["model"]
            require(role == model + "_idle")
            # Desktop rejects legacy USP poses from the wrong animation set.
            if model == "pist_usp_silencer" or "clip_sources" in motion:
                folder, suffix = (("_default_pistol", "pistol") if model == "pist_usp_silencer"
                                  else ("pistol_glock18", "glock"))
                require(set(motion["clips"]) <= {"idle", "draw", "shoot1", "reload"})
                require(motion.get("clip_sources") == {
                    action: f"animation/anims/viewmodel/pistol/{folder}/{action}_{suffix}.vnmclip_c"
                    for action in motion["clips"]
                })
            require(all(isinstance(n, str) and 0 < len(n) <= 120 for n in names))
            require(len(set(names)) == len(names))
            require(all(type(x) in (int, float) and abs(x) < 10000 for x in frame))
            require(all(sum(x*x for x in frame[i+3:i+7]) > 1e-8 for i in range(0, len(frame), 7)))
            payload.append(model)
            if (model == GLOCK and evidence is not None and
                    motion.get("clip_sources", {}).get("shoot1") == SHOT_SOURCE):
                evidence[role] = hashlib.sha256(raw).hexdigest()
                evidence["width"] = len(frame)
                evidence["shoot1"] = motion["clips"]["shoot1"]
        data = json.dumps(payload, allow_nan=False).encode()
        require(len(data) <= min(limit, 128*1024))
        yield data
        return
    if path.suffix == ".gltf":
        doc = json.loads(read(path, 8*MIB), object_hook=strip_map_extras if role == "map" else strip_extras)
        if role == "map":
            apply_map_paint(doc)
        if compact_budget is None:
            check_texture_tables(doc)
        else:
            require(all(isinstance(doc.get(k), list) and len(doc[k]) <= 1024 for k in ("images", "textures")))
        require(len(doc["buffers"]) == 1)
        binary = bytearray(ref(path, doc["buffers"][0]["uri"], ".bin", limit))
        require(len(binary) == doc["buffers"][0]["byteLength"])
    else:
        raw = read(path, limit)
        if evidence is not None and role in (GLOCK, GLOCK+"_arms"):
            evidence[role] = hashlib.sha256(raw).hexdigest()
        magic, version, size, n, kind = struct.unpack_from("<4sIII4s", raw)
        require((magic, version, size, kind) == (b"glTF", 2, len(raw), b"JSON") and n <= 8*MIB)
        doc = json.loads(raw[20:20+n], object_hook=strip_extras)
        check_texture_tables(doc)
        length, kind = struct.unpack_from("<I4s", raw, 20+n)
        require(kind == b"BIN\0" and length == size-28-n and len(doc["buffers"]) == 1)
        require("uri" not in doc["buffers"][0] and 0 <= length-doc["buffers"][0]["byteLength"] <= 3)
        binary = bytearray(raw[28+n:])
    require(doc["asset"]["version"] == "2.0" and doc.get("meshes") and not doc.get("extensionsRequired"))
    require(set(doc.pop("extensionsUsed", [])) <= {"KHR_lights_punctual"})
    for obj in [doc, *doc.get("nodes", [])]:
        require(set(obj.pop("extensions", {})) <= {"KHR_lights_punctual"})
    # Embed only the exact PNG dependencies. No filenames or links to other files.
    views = doc["bufferViews"]
    if compact_budget is not None and role == "map":
        require(not doc.get("animations"))
        if doc.get("skins"):
            print("Static rigid props:", rigid_props(doc, binary))
    if compact_budget is not None and doc.get("images"):
        for i, png in enumerate(compact_images(path, doc, role, compact_budget)):
            require(len(png) <= min(24*MIB, limit-len(binary)))
            align(binary)
            doc["images"][i].update(bufferView=len(views), mimeType="image/png")
            views.append(dict(buffer=0, byteOffset=len(binary), byteLength=len(png)))
            binary.extend(png)
        check_texture_tables(doc)
    for image in doc.get("images", []):
        if "uri" in image:
            png = ref(path, image.pop("uri"), ".png", min(24*MIB, limit-len(binary)))
            require(png.startswith(b"\x89PNG\r\n\x1a\n"))
            align(binary)
            image.update(bufferView=len(views), mimeType="image/png")
            views.append(dict(buffer=0, byteOffset=len(binary), byteLength=len(png)))
            binary.extend(png)
    align(binary)
    check_image_pixels(doc, binary, role)
    doc["buffers"] = [{"byteLength": len(binary)}]
    head = bytearray(json.dumps(doc, separators=(",", ":"), allow_nan=False).encode())
    require(b'"uri":' not in head and b'"extensions":' not in head)
    align(head, b" ")
    total = 28+len(head)+len(binary)
    require(total <= limit and len(head) <= 8*MIB)
    yield struct.pack("<4sIII4s", b"glTF", 2, total, len(head), b"JSON")
    yield head
    yield struct.pack("<I4s", len(binary), b"BIN\0")
    yield binary


def export(data, name, output, map_key=None, agent_key=None, compact=False, *, strict_markers=False, step=None, glock=None):
    evidence = {}
    files = resolve(data, name, map_key, agent_key, strict_markers=strict_markers)
    plain(output.parent, True)
    require(output.suffix == ".zqa" and not output.exists() and not output.is_relative_to(data))
    models = sum(k != "map" and not k.endswith("_idle") for k in files)
    parts = []
    tmp = tempfile.NamedTemporaryFile(dir=output.parent, delete=False)
    path = Path(tmp.name)
    try:
        with tmp as f:
            f.write(bytes(4096))
            for role, src in files.items():
                start = f.tell()
                sha = hashlib.sha256()
                budget = None
                if compact and not role.endswith("_idle"):
                    budget = 96*MIB if role == "map" else min(96*MIB // models, (56 if role == "pist_deagle" else 48)*MIB)
                for b in build(src, min((256 if role=="map" else 64)*MIB, CAP-start), role, budget, evidence=evidence):
                    require(shutil.disk_usage(output.parent).free >= len(b)+128*MIB)
                    f.write(b)
                    sha.update(b)
                parts.append([role, f.tell()-start, sha.hexdigest()])
                print(role, "OK")
            for role, pcm in (("step_pcm_v1", step), ("glock02_pcm_v1", glock)):
                if pcm and f.tell()+len(pcm) <= CAP:
                    require(len(pcm) <= 384044 and shutil.disk_usage(output.parent).free >= len(pcm)+128*MIB)
                    f.write(pcm)
                    parts.append([role, len(pcm), hashlib.sha256(pcm).hexdigest()])
            shot = shot_payload(files.get(GLOCK+"_idle"), evidence, parts)
            if shot and f.tell()+len(shot) <= CAP and shutil.disk_usage(output.parent).free >= len(shot)+128*MIB:
                f.write(shot)
                parts.append(["glock_shoot1_v1", len(shot), hashlib.sha256(shot).hexdigest()])
            header = json.dumps([1,name,parts],separators=(",",":")).encode()
            require(len(header)<4096)
            f.seek(0)
            f.write(header.ljust(4096))
            f.flush()
            os.fsync(f.fileno())
            # Verify the actual temporary file before publishing the no-clobber link.
            f.seek(0)
            require(f.read(4096) == header.ljust(4096))
            for _, size, expected in parts:
                check = hashlib.sha256()
                while size:
                    block = f.read(min(size, MIB))
                    require(block)
                    check.update(block)
                    size -= len(block)
                require(check.hexdigest() == expected)
            require(not f.read(1))
        os.link(path, output)
    finally:
        path.unlink(missing_ok=True)
    return parts


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--data", type=Path, required=True)
    cli.add_argument("--map", required=True)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--map-key")
    cli.add_argument("--agent-key")
    cli.add_argument("--personal-use", required=True, action="store_true")
    cli.add_argument("--compact", action="store_true", help="VRF PNG: дедупликация, возможна потеря карт нормалей. Для уменьшения PNG нужен Go")
    args = cli.parse_args()
    try:
        export(args.data.absolute(), args.map, args.out.absolute(), args.map_key, args.agent_key, args.compact)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError, struct.error) as exc:
        cli.error(str(exc))
