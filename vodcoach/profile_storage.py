"""Fixed profile targets only. Return logical byte counts, never paths or file names."""

import os
import shutil
import stat
import time
from contextlib import contextmanager
from pathlib import Path

from . import asset_limits, demo_files, replay_cache, voice_cache

MAX_ENTRIES = 60000
MAX_GROUP = 20000
MAX_DEPTH = 12
SECONDS = 2.0
_AUX = (
    "pro_knowledge.sqlite3",
    "coach_library.sqlite3",
    "local_training.sqlite3",
    "shared_knowledge.sqlite3",
    "ai_cache.sqlite3",
)


class _Limit(Exception):
    pass


def _safe(info):
    return not (
        stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _directory(path):
    if (
        not path.is_absolute()
        or len(path.parts) > 128
        or ".." in path.parts
        or path.anchor.startswith(("\\\\", "//"))
    ):
        raise ValueError
    if os.name == "nt":
        import ctypes

        if ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 6):
            raise ValueError
    for parent in (*reversed(path.parents), path):
        info = parent.lstat()
        if not _safe(info) or not stat.S_ISDIR(info.st_mode):
            raise ValueError
    return info


@contextmanager
def _entries(path, before):
    # Pin the directory on POSIX. On Windows recheck the directory on exit.
    if os.scandir in os.supports_fd:
        fd = os.open(path, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
        try:
            if not os.path.samestat(before, os.fstat(fd)):
                raise ValueError
            with os.scandir(fd) as entries:
                yield entries
        finally:
            os.close(fd)
    else:
        if not os.path.samestat(before, _directory(path)):
            raise ValueError
        with os.scandir(path) as entries:
            yield entries


def snapshot(home: Path, data: Path, database: str):
    deadline = time.monotonic() + SECONDS
    remaining = MAX_ENTRIES
    groups = {}

    def measure(key, root, databases=None):
        nonlocal remaining
        row = groups[key] = {"state": "unknown", "bytes": None, "free": None}
        total = count = 0
        partial = False
        observed = False

        def budget():
            nonlocal count, remaining
            if count >= MAX_GROUP or remaining <= 0 or time.monotonic() >= deadline:
                raise _Limit
            count += 1
            remaining -= 1

        def add(info):
            nonlocal total, partial, observed
            if _safe(info) and stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                total += info.st_size
                observed = True
            else:
                partial = True

        def walk(path, before, depth):
            nonlocal partial, observed
            if depth > MAX_DEPTH:
                partial = True
                return
            with _entries(path, before) as entries:
                for entry in entries:
                    budget()
                    try:
                        child = path / entry.name
                        # Windows DirEntry.stat can omit the link count.
                        info = (
                            child.lstat()
                            if os.name == "nt"
                            else entry.stat(follow_symlinks=False)
                        )
                        if _safe(info) and stat.S_ISDIR(info.st_mode):
                            if info.st_dev != before.st_dev:
                                partial = True
                            else:
                                walk(child, info, depth + 1)
                        else:
                            add(info)
                    except (OSError, ValueError):
                        partial = True
            after = path.lstat()
            if (
                not _safe(after)
                or not os.path.samestat(before, after)
                or before.st_mtime_ns != after.st_mtime_ns
            ):
                partial = True
            if time.monotonic() >= deadline:
                raise _Limit
            if not partial:
                observed = True

        try:
            budget()
            if root is None:
                return
            try:
                info = _directory(root)
            except FileNotFoundError:
                if databases is None:
                    _directory(root.parent)
                    row["state"] = "missing"
                    row["free"] = shutil.disk_usage(root.parent).free
                return
            try:
                row["free"] = shutil.disk_usage(root).free
            except OSError:
                pass
            if time.monotonic() >= deadline:
                raise _Limit
            if databases is None:
                walk(root, info, 0)
            else:
                for db in databases:
                    for suffix in ("", "-wal", "-shm", "-journal"):
                        budget()
                        try:
                            add((root / (db + suffix)).lstat())
                        except FileNotFoundError:
                            continue
                        except OSError:
                            partial = True
                if not observed and not partial:
                    row["state"] = "missing"
                    return
        except (OSError, ValueError, _Limit):
            partial = True
        if observed:
            row.update(state="partial" if partial else "ok", bytes=total)

    db = Path(database).absolute() if database and database != ":memory:" else None
    measure("history", db.parent if db else None, (db.name,) if db else ())
    measure("aux", data, _AUX)
    measure("telemetry", db.with_name(db.name + ".telemetry") if db else None)
    for key in ("replay", "maps", "agents", "voice"):
        measure(key, data / ("3d_" + key))
    measure("backups", home / "backups")
    return {
        "groups": groups,
        "limits": {
            "reserve": demo_files.DISK_RESERVE,
            "demo": demo_files.MAX_DEMO_UNPACKED_BYTES,
            "replay": replay_cache.REPLAY_BYTES,
            "maps": asset_limits.MAP_CACHE_BYTES,
            "map": asset_limits.MAP_BYTES,
            "mapStart": asset_limits.MAP_START_BYTES,
            "agents": asset_limits.CACHE_BYTES,
            "model": asset_limits.MODEL_BYTES,
            "effect": asset_limits.EFFECT_BYTES,
            "voice": voice_cache.SET_BYTES,
            "tracks": voice_cache.MAX_TRACKS,
            "track": voice_cache.TRACK_BYTES,
        },
    }
