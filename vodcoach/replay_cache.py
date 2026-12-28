"""Validate committed replay artifacts before advertising them to clients."""
import hashlib
import json
import logging
import os
import re
import sys
import wave
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote

log = logging.getLogger(__name__)


def check_audio(path: Path) -> None:
    with wave.open(str(path), "rb") as stream:
        if not stream.getnframes():
            raise ValueError("empty track")
        stream.setpos(stream.getnframes() - 1)
        if len(stream.readframes(1)) != stream.getsampwidth() * stream.getnchannels():
            raise ValueError("truncated track")


def voice_ids(root: Path) -> list[str] | None:
    marker = root / "complete.json"
    if not marker.is_file():
        return None
    try:
        ids = json.loads(marker.read_text(encoding="utf-8"))
        if not isinstance(ids, list) or not all(
            isinstance(s, str) and re.fullmatch(r"[0-9]{17}", s) for s in ids
        ) or len(set(ids)) != len(ids):
            raise ValueError("invalid track list")
        for sid in ids:
            check_audio(root / f"{sid}.wav")
        return sorted(ids)
    except (OSError, EOFError, ValueError, wave.Error, RecursionError) as exc:
        log.warning("Invalid voice cache %s (%s)", root.name, type(exc).__name__)
        return None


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


def scene_valid(scene: Path, marker: Path | None = None) -> bool:
    try:
        if marker and marker.read_text(encoding="utf-8") != scene.stem:
            return False
        doc = json.loads(scene.read_bytes())
        if doc["asset"]["version"] != "2.0" or not doc["scenes"][doc.get("scene", 0)]["nodes"]:
            return False
        if not _map_has_color_texture(doc):
            return False
        for item in doc.get("buffers", []) + doc.get("images", []):
            uri = item.get("uri")
            if uri is None and "bufferView" in item:
                continue
            if uri.startswith("data:"):
                continue
            path = (scene.parent / unquote(uri).replace("\\", "/")).resolve()
            if not path.is_relative_to(scene.parent.parent.resolve()) or not path.is_file():
                return False
            if path.stat().st_size < max(1, item.get("byteLength", 1)):
                return False
        return True
    except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, RecursionError):
        return False


def normalize_export_paths(scene: Path) -> None:
    """Resolve exported glTF resources against the scene or the VPK export root."""
    import os
    from urllib.parse import quote

    doc = json.loads(scene.read_bytes())
    root = scene.parent.parent.resolve()
    changed = False
    for resource in doc.get("images", []) + doc.get("buffers", []):
        uri = resource.get("uri")
        if not uri or uri.startswith("data:"):
            continue
        path = unquote(uri).replace("\\", "/")
        for directory in (scene.parent, root):
            candidate = (directory / path).resolve()
            if candidate.is_relative_to(root) and candidate.is_file():
                relative = Path(os.path.relpath(candidate, scene.parent)).as_posix()
                resource["uri"] = quote(relative)
                changed |= uri != resource["uri"]
                break
        else:
            raise ValueError(f"В экспорте карты отсутствует ресурс {Path(path).name}")
    if changed:
        tmp = scene.with_suffix(".gltf.tmp")
        tmp.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
        tmp.replace(scene)


def shared_vpk_identity(folder: Path) -> str:
    """Map files reference materials in the shared CS2 installation archives."""

    digest = hashlib.sha256()
    for path in sorted(folder.glob("pak01_*.vpk")):
        stat = path.stat()
        digest.update(f"{path.name}:{stat.st_size}:{stat.st_mtime_ns}\n".encode())
    return digest.hexdigest()


def steam_cs2_candidates() -> list[Path]:
    roots: list[Path] = []
    if sys.platform == "win32":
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
        if root not in libraries:
            libraries.append(root)
        vdf = root / "steamapps" / "libraryfolders.vdf"
        try:
            raw = vdf.read_text(encoding="utf-8", errors="ignore")
            for value in re.findall(r'"path"\s+"([^"]+)"', raw):
                candidate = Path(value.replace("\\\\", "\\"))
                if candidate not in libraries:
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
    candidates = [Path(p).expanduser() for p in (game_path, saved) if p and p.strip()]
    for root in candidates + steam_cs2_candidates():
        folder = root.resolve() / "game" / "csgo"
        if (folder / "maps" / f"{name}.vpk").is_file() and (folder / "gameinfo.gi").is_file():
            return root.resolve()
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
    scene = cache / "maps" / f"{name}.gltf"
    return scene if scene_valid(scene, cache / ".extraction-complete") else None
