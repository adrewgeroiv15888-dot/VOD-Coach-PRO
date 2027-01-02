"""Bounded CS2 demo decompression shared by analysis and 3D replay paths."""

from __future__ import annotations

import bz2
import errno
import gzip
import hashlib
import json
import os
import shutil
from pathlib import Path
from typing import BinaryIO, NamedTuple

try:
    from pydantic_core import from_json
except ImportError:  # The standalone parser can run without the desktop dependencies.
    from_json = None

MAX_DEMO_UNPACKED_BYTES = 4 * 1024 * 1024 * 1024
CHUNK_SIZE = 1024 * 1024


DISK_RESERVE = 128 * 1024**2
MAX_JOB_JSON = 2 * 1024**3


def require_disk(folder: Path, incoming: int = 0) -> None:
    if shutil.disk_usage(folder).free < DISK_RESERVE + incoming:
        raise OSError(
            errno.ENOSPC,
            "Недостаточно места для обработки. Освободите место на диске и повторите.",
        )


def source_stamp(path):
    """Veto path replacement during a job. Never use metadata as positive proof."""
    st = os.stat(path)
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def check_input(source: Path, limit: int | None = None) -> int:
    size = source.stat().st_size
    maximum = MAX_DEMO_UNPACKED_BYTES if limit is None else limit
    if size > maximum:
        raise DemoSizeLimitError(
            f"Файл демки превышает безопасный лимит {maximum // (1024**3)} GiB."
        )
    return size


def check_json(path: Path) -> None:
    if path.stat().st_size > MAX_JOB_JSON:
        raise DemoSizeLimitError("Временный результат превышает лимит 2 GiB.")


class SnapshotSpan(NamedTuple):
    """Produced by the encoder and sent through the worker queue, never read from disk."""
    start: int
    end: int
    digest: bytes


class EncodedSnapshots(NamedTuple):
    """Immutable slice of this job's verified JSON, for the telemetry writer only."""
    data: memoryview


def _decode_job_json(data: bytes) -> dict:
    if from_json is not None:
        try:
            return from_json(data, cache_strings="keys", allow_partial=False)
        except TypeError:  # Older pydantic-core lacks the decoder options.
            pass
    return json.loads(data.decode("utf-8"))


def _snapshot_digest(digest, start, end):
    # Bind both offsets to the exact bytes emitted by this worker.
    digest.update(f"|{start}:{end}".encode("ascii"))
    return digest.digest()


def read_job_json(path: Path, *, snapshots: SnapshotSpan | None = None, digest=None) -> dict:
    """Read one complete document produced by write_job_json, after the size gate."""
    check_json(path)
    if snapshots is None and from_json is None and digest is None:
        with path.open("r", encoding="utf-8") as stream:
            return json.load(stream)
    raw = path.read_bytes()
    if len(raw) > MAX_JOB_JSON:
        raise DemoSizeLimitError("Временный результат превышает лимит 2 GiB.")
    if snapshots is None:
        if digest is not None:
            digest.update(raw)
        return _decode_job_json(raw)

    # The array was validated in the worker before encoding. Verify the *whole*
    # IPC file against that worker's message before trusting any byte ranges.
    start, end, digest = snapshots
    key = b'"map_snapshots":'
    if not (len(key) < start < end < len(raw) and raw.startswith(key + b"[", start - len(key))
            and raw[end - 1:end] == b"]" and _snapshot_digest(hashlib.sha256(raw), start, end) == digest):
        raise ValueError("Повреждён временный результат анализа.")
    view = memoryview(raw)
    result = _decode_job_json(b"".join((view[:start], b"null", view[end:])))
    if result["map_snapshots"] is not None:
        raise ValueError("Неверные границы кадров анализа.")
    result["map_snapshots"] = EncodedSnapshots(view[start:end])
    return result


def _job_chunks(data, encoder, mark_snapshots=None):
    """Use the fast JSON encoder on bounded slices of the two dense frame streams."""
    if not isinstance(data, dict) or not all(isinstance(k, str) for k in data):
        yield from encoder.iterencode(data)
        return
    yield "{"
    for index, (key, value) in enumerate(data.items()):
        if index:
            yield ","
        yield encoder.encode(key)
        yield ":"
        if key == "match":  # Parsed cache wraps the streams one level deeper.
            yield from _job_chunks(value, encoder)
        elif key in ("micro_frames", "map_snapshots") and isinstance(value, list):
            if mark_snapshots and key == "map_snapshots":
                mark_snapshots()
            yield "["
            for start in range(0, len(value), 128):
                if start:
                    yield ","
                yield encoder.encode(value[start:start + 128])[1:-1]
            yield "]"
            if mark_snapshots and key == "map_snapshots":
                mark_snapshots()
        else:
            yield from encoder.iterencode(value)
    yield "}"


def write_job_json(path: Path, data: dict, *, track_snapshots: bool = False, digest=None) -> SnapshotSpan | None:
    # Batch small encoder tokens. Check actual UTF-8 bytes before each write.
    total = 0
    buf = bytearray()
    bounds = []
    if track_snapshots and digest is None:
        digest = hashlib.sha256()

    def mark():
        bounds.append(total)

    def flush():
        require_disk(path.parent, len(buf))
        if digest is not None:
            digest.update(buf)
        stream.write(buf)
        buf.clear()

    with path.open("xb") as stream:
        encoder = json.JSONEncoder(ensure_ascii=False, separators=(",", ":"))
        for chunk in _job_chunks(data, encoder, mark if track_snapshots else None):
            raw = chunk.encode()
            total += len(raw)
            if total > MAX_JOB_JSON:
                raise DemoSizeLimitError("Временный результат превышает лимит 2 GiB.")
            buf.extend(raw)
            if len(buf) >= CHUNK_SIZE:
                flush()
        flush()
    # Keep the regular reader if excluding the frames would still copy most of the file.
    if digest is not None and len(bounds) == 2 and bounds[1] - bounds[0] > total // 2:
        return SnapshotSpan(*bounds, _snapshot_digest(digest, *bounds))
    return None


class DemoSizeLimitError(ValueError):
    """Raised when a raw or decompressed demo exceeds the supported safety limit."""


def _copy_bounded(
    source: BinaryIO, destination: BinaryIO, limit: int | None = None
) -> int:
    limit = MAX_DEMO_UNPACKED_BYTES if limit is None else limit
    total = 0
    while True:
        chunk = source.read(CHUNK_SIZE)
        if not chunk:
            return total
        total += len(chunk)
        if total > limit:
            raise DemoSizeLimitError(
                f"Распакованная демка превышает безопасный лимит {limit // (1024**3)} GiB."
            )
        require_disk(Path(destination.name).parent, len(chunk))
        destination.write(chunk)


def prepare_demo_file(source: str | Path, destination: str | Path) -> Path:
    """Return a raw .dem or stream-decompress a supported archive into destination.

    The output limit applies to both raw and compressed inputs, preventing a small
    compressed upload from expanding without bound and exhausting the user's disk.
    """
    source = Path(source).expanduser().resolve()
    destination = Path(destination)
    name = source.name.lower()
    if not name.endswith((".dem", ".dem.gz", ".dem.bz2", ".dem.zst", ".dem.zstd")):
        raise ValueError("Поддерживаются .dem, .dem.gz, .dem.bz2 и .dem.zst")
    check_input(source)
    if name.endswith(".dem"):
        return source

    created = False
    try:
        with destination.open("xb") as output:
            created = True
            if name.endswith((".dem.gz", ".dem.bz2")):
                opener = gzip.open if name.endswith(".gz") else bz2.open
                with opener(source, "rb") as stream:
                    _copy_bounded(stream, output)
            else:
                import zstandard

                with (
                    source.open("rb") as compressed,
                    zstandard.ZstdDecompressor().stream_reader(compressed) as stream,
                ):
                    _copy_bounded(stream, output)
        return destination
    except Exception as exc:
        if created:
            destination.unlink(missing_ok=True)
        if isinstance(exc, (ValueError, OSError, EOFError)):
            raise
        raise ValueError(f"Не удалось распаковать демку: {exc}") from exc
