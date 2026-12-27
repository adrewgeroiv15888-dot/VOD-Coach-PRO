"""Read-only preflight before Settings/Store can migrate a local profile."""

import gzip
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import uuid
from contextlib import closing, contextmanager
from pathlib import Path

from . import __version__
from .settings import DEFAULTS


class ProfileError(RuntimeError):
    pass


def build_id():
    # Windows releases can share __version__. Identify the installed PE itself.
    if getattr(sys, "frozen", False):
        with open(sys.executable, "rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    return f"source-{__version__}-1"


def _copy_db(source, target, history=False):
    target.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + 15

    def progress(status, remaining, total):
        if (
            status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
            and time.monotonic() > deadline
        ):
            raise TimeoutError("SQLite busy")

    with (
        closing(
            sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
        ) as src,
        closing(sqlite3.connect(target)) as dst,
    ):
        src.backup(dst, pages=512, progress=progress)
        dst.execute("PRAGMA journal_mode=DELETE")
        if dst.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("SQLite integrity")
        if not history:
            return
        origin = source.with_name(source.name + ".telemetry")
        folder = target.with_name(target.name + ".telemetry")
        for (payload,) in dst.execute("SELECT payload FROM analyses"):
            report = json.loads(payload)
            if not isinstance(report, dict):
                raise TypeError("invalid report")
            if "_telemetry_file" not in report:
                continue
            name = report["_telemetry_file"]
            if (
                not isinstance(name, str)
                or not name.endswith(".json.gz")
                or any(c in name for c in "/\\:")
            ):
                raise ValueError("invalid telemetry reference")
            path = origin / name
            try:
                if (
                    path.is_symlink()
                    or not path.is_file()
                    or path.resolve().parent != origin.resolve()
                ):
                    raise ValueError("missing sidecar")
                folder.mkdir(exist_ok=True)
                shutil.copyfile(path, folder / name)
                with gzip.open(folder / name, "rt", encoding="utf-8") as stream:
                    data = json.load(stream)
                if (
                    not isinstance(data, dict)
                    or not data
                    or not isinstance(data.get("map_snapshots", []), list)
                ):
                    raise ValueError("invalid telemetry")
                del data
            except Exception as exc:
                raise ProfileError(
                    f"Не удалось сохранить или проверить телеметрию {path}. Восстановите файл из копии этого профиля и проверьте свободное место."
                ) from exc


def _snapshot(dirs, build):
    home, data = dirs["home"], dirs["data"]
    root = home / "backups"
    settings = home / "settings.json"
    raw = (
        json.loads(settings.read_text(encoding="utf-8-sig"))
        if settings.exists()
        else {}
    )
    if not isinstance(raw, dict):
        raise TypeError("invalid settings")
    custom = str(raw.get("database_path") or "").strip()
    db = Path(custom).expanduser().resolve() if custom else data / "vodcoach.sqlite"
    if custom and not db.is_file():
        raise ProfileError(
            f"База истории недоступна: {db}. Подключите диск или восстановите базу вместе с папкой .telemetry."
        )
    extra = [
        data / n
        for n in (
            "pro_knowledge.sqlite3",
            "coach_library.sqlite3",
            "local_training.sqlite3",
            "shared_knowledge.sqlite3",
        )
    ]
    if not (settings.exists() or db.exists() or any(p.exists() for p in extra)):
        return None
    root.mkdir(mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp) / "profile"
        stage.mkdir()
        if db.exists():
            _copy_db(db, stage / "data/vodcoach.sqlite", True)
        for path in extra:
            if path.exists():
                _copy_db(path, stage / "data" / path.name)
        # A restored copy must not point back to the original database or contain credentials.
        safe = {
            k: v
            for k, v in raw.items()
            if k in DEFAULTS and not k.endswith(("_key", "_url"))
        }
        safe["database_path"] = ""
        (stage / "settings.json").write_text(
            json.dumps(safe, ensure_ascii=False), encoding="utf-8"
        )
        (stage / "restore.txt").write_text(
            f"Сборка {build}\nБаза {db}\nЗакройте приложение. Скопируйте data и settings.json в новую папку. "
            "Укажите её в VODCOACH_HOME и откройте историю. Ключи и адреса сервисов задайте заново. "
            "Не заменяйте файлы исходного профиля.",
            encoding="utf-8",
        )
        dest = root / (time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:10])
        stage.rename(dest)
        return dest


@contextmanager
def protect_profile(dirs):
    home = dirs["home"]
    marker = home / ".profile-build"
    backup = None
    try:
        build = build_id()
        if marker.is_file() and marker.read_text(encoding="ascii") == build:
            yield
            return
        backup = _snapshot(dirs, build)
        yield
        temp = home / (".profile-build-" + uuid.uuid4().hex)
        temp.write_text(build, encoding="ascii")
        os.replace(temp, marker)
    except Exception as exc:
        reason = str(exc) if isinstance(exc, ProfileError) else type(exc).__name__
        location = backup or home / "backups"
        raise ProfileError(
            f"Запуск профиля {home} остановлен. {reason} Копии: {location}. "
            "Закройте приложение. Для восстановления откройте restore.txt в завершённой копии."
        ) from exc
