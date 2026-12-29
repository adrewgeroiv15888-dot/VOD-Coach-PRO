"""Read-only diagnosis of interrupted local imports. Never open a leftover database."""

import hashlib
import os
import re
import stat
import tempfile
from contextlib import contextmanager
from pathlib import Path

_NAME = re.compile(r"\.transfer-[a-z0-9_]{8}")
_SIDE = re.compile(r"[0-9a-f]{64}-[0-9a-f]{32}\.json\.gz")


def _identity(store, folder):
    db = Path(store.path).resolve()
    info = db.stat()
    key = f"{os.path.normcase(str(db))}|{info.st_dev}|{info.st_ino}|{folder.name}"
    return hashlib.sha256(key.encode()).hexdigest().encode()


def _lock(stream):
    # Held until close, including while publishing. Released by the OS on exit.
    stream.seek(0)
    if os.name == "nt":
        import msvcrt

        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextmanager
def staging(store):
    parent = store.telemetry_dir.parent if store else None
    with tempfile.TemporaryDirectory(dir=parent, prefix=".transfer-") as name:
        folder = Path(name)
        if not store or store.path == ":memory:":
            yield folder, None
            return
        with (folder / "import.owner").open("xb") as marker:
            _lock(marker)
            marker.write(_identity(store, folder))
            marker.flush()
            yield folder, marker


def _plain(path, directory=False):
    info = path.lstat()
    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return False
    return (
        stat.S_ISDIR(info.st_mode)
        if directory
        else stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    )


def inspect_transfers(store):
    """Report one sidecar as a hint only. Absence cannot prove rollback."""
    if store.path == ":memory:":
        return []
    parent = store.telemetry_dir.parent
    found = []
    with os.scandir(parent) as entries:
        for entry in entries:
            if not _NAME.fullmatch(entry.name):
                continue
            folder = parent / entry.name
            path = folder / "import.owner"
            try:
                if not _plain(folder, True) or not _plain(path):
                    continue
                with path.open("rb") as marker:
                    _lock(marker)
                    header, _, sample = marker.read(256).partition(b"\n")
                    if header != _identity(store, folder):
                        continue
                    probe = sample.decode("ascii")
                    if probe and not _SIDE.fullmatch(probe):
                        continue
                    found.append({"folder": folder.name, "probe": probe})
            except (OSError, UnicodeError):
                continue  # active, inaccessible, or ambiguous
            if len(found) == 20:
                break
    if not found:
        return []
    with store._lock:
        rows = store.db.execute("""SELECT CASE WHEN json_valid(payload)
              THEN json_extract(payload,'$._telemetry_file') END FROM analyses""")
        probes = {item["probe"] for item in found if item["probe"]}
        referenced = {row[0] for row in rows if row[0] in probes}
    return [
        {"folder": item["folder"], "referenced": item["probe"] in referenced}
        for item in found
    ]
