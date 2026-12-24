"""Validate committed replay artifacts before advertising them to clients."""
import json
import logging
import re
import wave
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


def scene_valid(scene: Path, marker: Path | None = None) -> bool:
    try:
        if marker and marker.read_text(encoding="utf-8") != scene.stem:
            return False
        doc = json.loads(scene.read_bytes())
        if doc["asset"]["version"] != "2.0" or not doc["scenes"][doc.get("scene", 0)]["nodes"]:
            return False
        if not any(mesh.get("primitives") for mesh in doc["meshes"]):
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
