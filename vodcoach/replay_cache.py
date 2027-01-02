"""Validate committed replay artifacts before advertising them to clients."""
import hashlib
import json
import os
import re
import stat
import sys
import threading
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote

from . import asset_limits, map_instances

# Match the viewer's replay-body.ts budget. No inference about protobuf validity.
REPLAY_BYTES = 256 << 20


def check_replay_folder(root: Path) -> None:
    for folder in (root.parent, root):
        info = folder.lstat()
        if (not stat.S_ISDIR(info.st_mode) or
                getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError("Недопустимый каталог 3D Replay")


def replay_size(path: Path) -> int | None:
    check_replay_folder(path.parent)
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("Недопустимый файл или ссылка 3D Replay")
    return info.st_size


def origin_record(match_id, revision, source, size, digest):
    # Trusted local Store, not a signature or a credential. Include the key
    # inside the bounded record so moving a row cannot rebind the cache.
    fields = ["pb-origin-1", "v14", match_id, revision, source, size, digest]
    encoded = json.dumps(fields, separators=(",", ":"))
    return encoded + ":" + hashlib.sha256(encoded.encode()).hexdigest()


def verify_origin(record, match_id, size, digest, expected_source=None):
    try:
        _, _, _, revision, source, _, _ = json.loads(record.rsplit(":", 1)[0])
        if (re.fullmatch("[a-f0-9]{64}", source)
                and (expected_source is None or source == expected_source)
                and (revision == "" or re.fullmatch("[a-f0-9]{64}", revision))
                and record == origin_record(match_id, revision, source, size, digest)):
            return revision, source
    except (AttributeError, TypeError, ValueError, RecursionError):
        pass
    raise ValueError("Не подтверждена целостность 3D Replay.")


def _blocks(path, size):
    if not 0 < size <= REPLAY_BYTES or replay_size(path) != size:
        raise ValueError("Изменился размер 3D Replay.")
    with path.open("rb") as stream:
        info = os.fstat(stream.fileno())
        if not os.path.samestat(info, path.lstat()) or info.st_nlink != 1 or not stat.S_ISREG(info.st_mode):
            raise ValueError("Изменился файл 3D Replay.")
        remaining = size
        while remaining:
            block = stream.read(min(1 << 20, remaining))
            if not block:
                raise ValueError("Неполный файл 3D Replay.")
            remaining -= len(block)
            yield block
        if stream.read(1):
            raise ValueError("Изменился размер 3D Replay.")


def inspect_pb(path, size):
    # Verify before sending headers. Retain at most 256 chunk digests so the
    # subsequent streaming pass cannot serve substituted bytes on reopen.
    digest = hashlib.sha256()
    blocks = []
    for block in _blocks(path, size):
        digest.update(block)
        blocks.append(hashlib.sha256(block).digest())
    return digest.hexdigest(), blocks


def checked_stream(path, size, blocks):
    for block, expected in zip(_blocks(path, size), blocks, strict=True):
        if hashlib.sha256(block).digest() != expected:
            raise ValueError("Файл 3D Replay изменён во время чтения.")
        yield block


def _map_has_color_texture(doc: dict) -> bool:
    """Reject geometry-only exports, including scenes with unused images."""
    def resolve(table, index):
        if type(index) is not int or index < 0:
            raise ValueError("Invalid glTF index")
        return doc[table][index]

    found = False
    for mesh in doc["meshes"]:
        for primitive in mesh["primitives"]:
            if "material" not in primitive:
                continue
            material = resolve("materials", primitive["material"])
            color = material.get("pbrMetallicRoughness", {}).get("baseColorTexture")
            if color is None:
                continue
            texture = resolve("textures", color["index"])
            resolve("images", texture["source"])
            uv = color.get("texCoord", 0)
            if f"TEXCOORD_{uv}" in primitive.get("attributes", {}):
                found = True
    return found


_scene_lock = threading.Lock()


def map_path(root: Path, path: Path) -> Path:
    """Reject redirects, including Windows junctions, within the profile."""
    path = Path(os.path.abspath(path))
    current = root.absolute()
    for part in ("", *path.relative_to(current).parts):
        if ":" in part:
            raise ValueError("Недопустимый путь карты")
        current /= part
        try:
            info = current.lstat()
        except FileNotFoundError:
            continue
        if (stat.S_ISLNK(info.st_mode) or
                getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT or
                (not stat.S_ISDIR(info.st_mode) and
                 (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1))):
            raise ValueError("Недопустимый объект в каталоге карты")
    return path


def _bounded(path, limit):
    if not path.is_file() or path.stat().st_size > limit:
        raise ValueError("Файл карты отсутствует или превышает лимит")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Слишком большой файл карты")
    return data


def map_complete(root, name):
    marker = map_path(root, root / ".extraction-complete")
    return _bounded(marker, 64) == name.encode()


def _scene_doc(scene):
    data = _bounded(map_path(scene.parent.parent, scene), asset_limits.GLTF_BYTES)
    return _decode_scene(data)


def _decode_scene(data):
    if sum(data.count(c) for c in (b"{", b"[", b",")) > 1500000:
        raise ValueError("Слишком сложная структура glTF карты")
    doc = json.loads(data.decode("utf-8-sig"))
    for table in ("images", "buffers"):
        if len(doc.get(table, [])) > asset_limits.MAP_ENTRIES:
            raise ValueError("Слишком много ресурсов glTF")
        for item in doc.get(table, []):
            uri = item.get("uri", "")
            if not uri.startswith("data:") and len(uri) > 4096:
                raise ValueError("Слишком длинный путь glTF")
    return doc


def ready_map(cache, name):
    for candidate in map_revisions(cache):
        map_path(cache.parents[2], candidate)
        scene = candidate / "maps" / f"{name}.gltf"
        if scene_valid(scene, candidate / ".extraction-complete"):
            return candidate
    return None


def map_revisions(cache):
    yield cache
    if cache.name.startswith("v4-") and len(cache.name) == 23:
        for i in range(1, 5):
            yield cache.with_name(f"{cache.name}-r{i}")


def scene_valid(scene: Path, marker: Path | None = None) -> bool:
    with _scene_lock:
        return _valid(scene, marker)


def _valid(scene, marker):
    try:
        if marker and not map_complete(marker.parent, scene.stem):
            return False
        doc = _scene_doc(scene)
        if doc["asset"]["version"] != "2.0" or not doc["scenes"][doc.get("scene", 0)]["nodes"]:
            return False
        if not _map_has_color_texture(doc):
            return False
        for item in doc.get("buffers", []) + doc.get("images", []):
            uri = item.get("uri")
            if uri is None and "bufferView" in item:
                index = item["bufferView"]
                if type(index) is not int or not 0 <= index < len(doc["bufferViews"]):
                    return False
                continue
            if uri.startswith("data:"):
                continue
            path = map_path(scene.parent.parent, scene.parent / unquote(uri).replace("\\", "/"))
            if not path.is_file():
                return False
            if path.stat().st_size < max(1, item.get("byteLength", 1)):
                return False
        return True
    except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, RecursionError):
        return False


def normalize_export_paths(scene: Path, check=None, *, placements=None) -> None:
    with _scene_lock:
        _normalize(scene, check, placements)


def _normalize(scene, check, placements):
    """Resolve exported glTF resources against the scene or the VPK export root."""
    from urllib.parse import quote

    doc = _scene_doc(scene)
    root = scene.parent.parent.absolute()
    changed = map_instances.take_visual(doc, placements) if placements is not None else False
    for resource in doc.get("images", []) + doc.get("buffers", []):
        uri = resource.get("uri")
        if not uri or uri.startswith("data:"):
            continue
        path = unquote(uri).replace("\\", "/")
        for directory in (scene.parent, root):
            try:
                candidate = map_path(root, directory / path)
            except ValueError:
                continue
            if candidate.is_relative_to(root) and candidate.is_file():
                relative = Path(os.path.relpath(candidate, scene.parent)).as_posix()
                resource["uri"] = quote(relative)
                changed |= uri != resource["uri"]
                break
        else:
            raise ValueError(f"В экспорте карты отсутствует ресурс {Path(path).name}")
    if changed:
        tmp = scene.with_suffix(".gltf.tmp")
        if check:
            check(asset_limits.GLTF_BYTES)
        with tmp.open("xb") as stream:
            for chunk in json.JSONEncoder(separators=(",", ":"), ensure_ascii=False).iterencode(doc):
                data = chunk.encode()
                if stream.tell() + len(data) > asset_limits.GLTF_BYTES:
                    raise ValueError("Нормализованный glTF превышает лимит")
                stream.write(data)
        if check:
            check()
        tmp.replace(scene)


def write_instance_report(scene, vpk, stamp, placements, budget):
    """Stage only the private inventory alongside the sanitized, normalized scene."""
    root = scene.parent.parent
    scene_digest = hashlib.sha256(_bounded(map_path(root, scene), asset_limits.GLTF_BYTES)).hexdigest()
    physics = {"status": "absent"}
    other = map_path(root, scene.with_name(scene.stem + "_physics.gltf"))
    if other.is_file():
        try:
            data = _bounded(other, asset_limits.GLTF_BYTES)
            physics = map_instances.physics_groups(_decode_scene(data))
            physics["gltf_sha256"] = hashlib.sha256(data).hexdigest()
        except (ValueError, IndexError, KeyError, TypeError, AttributeError, RecursionError, OSError):
            physics = {"status": "unreadable"}
    digest = map_instances.source_digest(vpk, stamp, budget.shutdown)
    payload = map_instances.encode(digest, scene_digest, placements, physics)
    if not payload:
        return None
    target = map_path(root, root / map_instances.FILENAME)
    try:
        budget.check(len(payload))
    except asset_limits.AssetLimit:
        # Only the extra reservation may fail. Cancellation, links and an
        # over-budget scene must still fail even without the sidecar.
        budget.check()
        return None
    created = False
    try:
        with target.open("xb") as stream:
            created = True
            stream.write(payload)
    except OSError:
        if created:
            target.unlink()
        elif os.path.lexists(target):
            raise
        return None
    return target


def shared_vpk_identity(folder: Path) -> str:
    """Map files reference materials in the shared CS2 installation archives."""

    digest = hashlib.sha256()
    for path in sorted(folder.glob("pak01_*.vpk")):
        stat = path.stat()
        digest.update(f"{path.name}:{stat.st_size}:{stat.st_mtime_ns}\n".encode())
    return digest.hexdigest()


def _steam_registry_root() -> Path | None:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            path, kind = winreg.QueryValueEx(key, "SteamPath")
        if kind == winreg.REG_SZ and isinstance(path, str) and Path(path).is_absolute():
            return Path(path)
    except (ImportError, OSError, ValueError):
        pass
    return None


def steam_cs2_candidates() -> list[Path]:
    roots: list[Path] = []
    if sys.platform == "win32":
        steam = _steam_registry_root()
        if steam:
            roots.append(steam)
        for env_name in ("PROGRAMFILES(X86)", "PROGRAMFILES"):
            value = os.environ.get(env_name)
            if value:
                roots.append(Path(value) / "Steam")
        local = os.environ.get("LOCALAPPDATA")
        if local:
            roots.append(Path(local) / "Steam")
    roots.append(Path.home() / ".steam" / "steam")
    roots.append(Path.home() / ".local" / "share" / "Steam")
    libraries: list[Path] = []
    for root in roots:
        if str(root).startswith(("//", "\\\\")):
            continue
        if root not in libraries:
            libraries.append(root)
        vdf = root / "steamapps" / "libraryfolders.vdf"
        try:
            raw = vdf.read_text(encoding="utf-8", errors="ignore")
            for value in re.findall(r'"path"\s+"([^"]+)"', raw):
                candidate = Path(value.replace("\\\\", "\\"))
                if (candidate.is_absolute() and not str(candidate).startswith(("//", "\\\\"))
                        and candidate not in libraries):
                    libraries.append(candidate)
        except OSError:
            continue
    return [lib / "steamapps" / "common" / "Counter-Strike Global Offensive" for lib in libraries]

def source2viewer_executable() -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).parent.parent)) / "tools" / "source2viewer" / "Source2Viewer-CLI.exe"

@lru_cache(maxsize=4)
def _bundled_digest(path: Path, size: int, modified: int) -> str:
    # A one-file Windows EXE extracts the identical CLI into a new _MEI folder at each launch.
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def export_cache_key(asset: Path) -> str:
    extractor = source2viewer_executable()
    if not extractor.is_file():
        raise FileNotFoundError("Не установлен Source 2 Viewer CLI")
    shared_folder = asset.parent if asset.name == "pak01_dir.vpk" else asset.parent.parent
    asset_stat = asset.stat()
    extractor_stat = extractor.stat()
    tool = (_bundled_digest(extractor, extractor_stat.st_size, extractor_stat.st_mtime_ns)
            if getattr(sys, "frozen", False) else
            "|".join((str(extractor.resolve()), str(extractor_stat.st_size), str(extractor_stat.st_mtime_ns))))
    identity = "|".join((
        "agent-clips-5" if asset.name == "pak01_dir.vpk" else "map-materials-4",
        shared_vpk_identity(shared_folder),
        str(asset.resolve()), str(asset_stat.st_size), str(asset_stat.st_mtime_ns),
        tool,
    ))
    return "v4-" + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:20]


def installed_map_root(name: str, game_path: str, saved: str) -> Path | None:
    # An explicit installation pins the source. Never substitute another Steam library.
    if game_path:
        if not game_path.strip() or game_path.startswith(("//", "\\\\")):
            return None
        candidates = [Path(game_path)]
    else:
        candidates = ([Path(saved)] if saved and saved.strip() else []) + steam_cs2_candidates()
    for root in candidates:
        try:
            root = root.expanduser().resolve()
        except (ValueError, RuntimeError, OSError):
            continue
        folder = root / "game" / "csgo"
        if (folder / "maps" / f"{name}.vpk").is_file() and (folder / "gameinfo.gi").is_file():
            return root
    return None


def current_scene(name: str) -> Path | None:
    """Resolve the same installed assets as the 3D preparation endpoint."""
    from .paths import ensure_dirs
    from .settings import Settings

    if not re.fullmatch(r"de_[a-z0-9_]{2,48}", name):
        return None
    dirs = ensure_dirs()
    saved = Settings(dirs["home"] / "settings.json").get().get("cs2_game_path")
    root = installed_map_root(name, "", saved or "")
    if not root:
        return None
    vpk = root / "game" / "csgo" / "maps" / f"{name}.vpk"
    cache = dirs["data"] / "3d_maps" / name / export_cache_key(vpk)
    try:
        ready = ready_map(cache, name)
        return ready / "maps" / f"{name}.gltf" if ready else None
    except (OSError, ValueError):
        return None
