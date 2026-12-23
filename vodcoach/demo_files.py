"""Bounded CS2 demo decompression shared by analysis and 3D replay paths."""
from __future__ import annotations

import bz2
import gzip
from pathlib import Path
from typing import BinaryIO

MAX_DEMO_UNPACKED_BYTES = 4 * 1024 * 1024 * 1024
CHUNK_SIZE = 1024 * 1024


class DemoSizeLimitError(ValueError):
    """Raised when a raw or decompressed demo exceeds the supported safety limit."""


def _copy_bounded(source: BinaryIO, destination: BinaryIO, limit: int | None = None) -> int:
    limit = MAX_DEMO_UNPACKED_BYTES if limit is None else limit
    total = 0
    while True:
        chunk = source.read(CHUNK_SIZE)
        if not chunk:
            return total
        total += len(chunk)
        if total > limit:
            raise DemoSizeLimitError(
                f"Распакованная демка превышает безопасный лимит {limit // (1024 ** 3)} GiB."
            )
        destination.write(chunk)


def prepare_demo_file(source: str | Path, destination: str | Path) -> Path:
    """Return a raw .dem or stream-decompress a supported archive into destination.

    The output limit applies to both raw and compressed inputs, preventing a small
    compressed upload from expanding without bound and exhausting the user's disk.
    """
    source = Path(source).expanduser().resolve()
    destination = Path(destination)
    name = source.name.lower()
    if name.endswith(".dem"):
        if source.stat().st_size > MAX_DEMO_UNPACKED_BYTES:
            raise DemoSizeLimitError("Файл демки превышает безопасный лимит 4 GiB.")
        return source

    try:
        if name.endswith(".dem.gz"):
            with gzip.open(source, "rb") as stream, destination.open("wb") as output:
                _copy_bounded(stream, output)
        elif name.endswith(".dem.bz2"):
            with bz2.open(source, "rb") as stream, destination.open("wb") as output:
                _copy_bounded(stream, output)
        elif name.endswith((".dem.zst", ".dem.zstd")):
            import zstandard
            with (
                source.open("rb") as compressed,
                zstandard.ZstdDecompressor().stream_reader(compressed) as stream,
                destination.open("wb") as output,
            ):
                _copy_bounded(stream, output)
        else:
            raise ValueError("Поддерживаются .dem, .dem.gz, .dem.bz2 и .dem.zst")
        return destination
    except Exception as exc:
        destination.unlink(missing_ok=True)
        if isinstance(exc, (DemoSizeLimitError, ValueError, OSError, EOFError)):
            raise
        raise ValueError(f"Не удалось распаковать демку: {exc}") from exc
