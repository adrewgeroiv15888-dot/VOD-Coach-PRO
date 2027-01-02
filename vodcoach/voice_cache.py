"""Private DEM voice only. No materialization of audio samples during validation."""

import json
import os
import re
import struct
from pathlib import Path

from . import asset_limits
from .demo_files import require_disk
from .replay_cache import check_replay_folder, replay_size

MAX_TRACKS = 16
TRACK_BYTES = 512 << 20
SET_BYTES = 6 << 30
MANIFEST_BYTES = 4096


def valid_id(value):
    return (
        isinstance(value, str)
        and re.fullmatch(r"[0-9]{17}", value)
        and 76561197960265728 < int(value) < 76561197960265728 + 2**32
    )


def check_audio(path: Path, size: int):
    # Walk bounded RIFF metadata only. Never allocate a chunk based on its size.
    with path.open("rb") as stream:
        if os.fstat(stream.fileno()).st_size != size:
            raise ValueError("changed WAV")
        magic, length, kind = struct.unpack("<4sI4s", stream.read(12))
        if magic != b"RIFF" or kind != b"WAVE" or length + 8 != size:
            raise ValueError("invalid RIFF size")
        align = data = 0
        for _ in range(64):
            if stream.tell() == size:
                break
            key, n = struct.unpack("<4sI", stream.read(8))
            end = stream.tell() + n
            if end > size:
                raise ValueError("truncated WAV")
            if key == b"fmt ":
                if align or not 16 <= n <= 40:
                    raise ValueError("invalid WAV format")
                fmt, channels, hz, rate, align, bits = struct.unpack(
                    "<HHIIHH", stream.read(16)
                )
                if (
                    fmt != 1
                    or channels not in (1, 2)
                    or bits not in (8, 16, 24, 32)
                    or not 8000 <= hz <= 96000
                    or align != channels * (bits // 8)
                    or rate != hz * align
                ):
                    raise ValueError("unsupported PCM")
            elif key == b"data":
                if data or not align or not n or n % align:
                    raise ValueError("invalid WAV samples")
                data = n
            stream.seek(end + (n % 2 if end < size else 0))
        if not data or stream.tell() != size:
            raise ValueError("incomplete WAV")


def scan(root, *, committed=False, validate=False):
    check_replay_folder(root)
    total = 0
    tracks = {}
    marker = None
    with os.scandir(root) as entries:
        for i, entry in enumerate(entries):
            if i >= MAX_TRACKS + int(committed):
                raise asset_limits.AssetLimit("Слишком много голосовых дорожек.")
            path = Path(entry.path)
            size = replay_size(path)
            if size is None:
                raise ValueError("voice file disappeared")
            total += size
            if total > SET_BYTES:
                raise asset_limits.AssetLimit("Набор голосов превышает 6 ГиБ.")
            if committed and entry.name == "complete.json":
                if size > MANIFEST_BYTES:
                    raise ValueError("oversized manifest")
                marker = path
                continue
            ids = re.findall(r"(?<![0-9])([0-9]{17})(?![0-9])", path.stem)
            if (
                path.suffix.lower() != ".wav"
                or len(ids) != 1
                or not valid_id(ids[0])
                or ids[0] in tracks
                or len(tracks) >= MAX_TRACKS
            ):
                raise ValueError("ambiguous voice files")
            if size > TRACK_BYTES:
                raise asset_limits.AssetLimit("Голосовая дорожка превышает 512 МиБ.")
            if committed and path.name != ids[0] + ".wav":
                raise ValueError("invalid track filename")
            if validate:
                check_audio(path, size)
            tracks[ids[0]] = path
    if committed:
        if not marker:
            raise ValueError("missing manifest")
        with marker.open("rb") as stream:
            raw = stream.read(MANIFEST_BYTES + 1)
        if len(raw) > MANIFEST_BYTES:
            raise ValueError("oversized manifest")
        ids = json.loads(raw.decode("utf-8"))
        if (
            not isinstance(ids, list)
            or not all(valid_id(s) for s in ids)
            or sorted(ids) != sorted(tracks)
        ):
            raise ValueError("invalid manifest")
    return tracks


def voice_ids(root: Path):
    try:
        root.lstat()
    except FileNotFoundError:
        return None
    return sorted(scan(root, committed=True, validate=True))


def check_stage(stage, shutdown, incoming=0):
    if shutdown.is_set():
        raise asset_limits.AssetLimit(
            "Извлечение голосов остановлено при закрытии приложения."
        )
    require_disk(stage, incoming)
    scan(stage)


def publish(stage, root, shutdown):
    tracks = scan(stage, validate=True)
    for sid, path in tracks.items():
        dest = stage / f"{sid}.wav"
        if path.name != dest.name:
            path.rename(dest)
    require_disk(stage, MANIFEST_BYTES)
    with (stage / "complete.json").open("x", encoding="utf-8") as file:
        json.dump(sorted(tracks), file)
    ids = voice_ids(stage)
    check_replay_folder(root.parent)
    require_disk(stage)
    if shutdown.is_set():
        raise asset_limits.AssetLimit(
            "Извлечение голосов остановлено при закрытии приложения."
        )
    if os.path.lexists(root):
        raise FileExistsError("voice cache occupied")
    stage.rename(root)
    return ids
