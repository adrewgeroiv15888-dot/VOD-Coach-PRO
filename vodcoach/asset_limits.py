"""Local replay and Source2Viewer outputs. No eviction of published revisions."""
import os
import stat
import threading
import time
from pathlib import Path

from .demo_files import require_disk

MODEL_BYTES = 256 << 20
EFFECT_BYTES = 8 << 20
CACHE_BYTES = 4 << 30
LIST_BYTES = 4 << 20
DATA_BYTES = 16 << 20
LOG_BYTES = 1 << 20
POLL_SECONDS = 0.1


class AssetLimit(RuntimeError):
    """A hard failure for the request, never a missing optional clip."""


class ProcessDeadline(AssetLimit):
    """The bounded subprocess exceeded its wall-clock budget."""


def _size(root: Path, limit: int, message: str, *, entries_limit=50000, maps=False) -> int:
    total = entries = 0
    pending = [root]
    while pending:
        with os.scandir(pending.pop()) as items:
            for entry in items:
                entries += 1
                if entries > entries_limit:
                    raise AssetLimit("Слишком много файлов в кэше ресурсов 3D.")
                try:
                    # Windows DirEntry.stat may report zero links even for regular files.
                    info = os.lstat(entry.path) if maps and os.name == "nt" else entry.stat(follow_symlinks=False)
                except FileNotFoundError:
                    continue  # The extractor can rename a file between scans.
                if (stat.S_ISLNK(info.st_mode) or
                        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                    raise AssetLimit("Перенаправление пути в кэше ресурсов 3D.")
                if stat.S_ISDIR(info.st_mode):
                    pending.append(entry.path)
                elif stat.S_ISREG(info.st_mode):
                    if maps and (info.st_nlink != 1 or
                                 (entry.name.lower().endswith(".gltf") and info.st_size > GLTF_BYTES)):
                        raise AssetLimit("Недопустимая ссылка или слишком большой glTF карты.")
                    total += info.st_size
                    if total > limit:
                        raise AssetLimit(message)
                else:
                    raise AssetLimit("Недопустимый объект в кэше ресурсов 3D.")
    return total


_CACHE_FULL = "Достигнут лимит кэша ресурсов 3D (4 ГиБ). Новый экспорт остановлен. Сохранённые ресурсы доступны."


class ExportBudget:
    """Hold the extractor lock from preflight through publication."""
    def __init__(self, cache: Path, temp: Path, limit: int, shutdown=None):
        self.shutdown = shutdown
        self.root = cache.parent
        self.temp = temp
        self.limit = limit
        remaining = CACHE_BYTES - _size(self.root, CACHE_BYTES, _CACHE_FULL)
        if remaining < limit + 32:
            raise AssetLimit(_CACHE_FULL)
        self._disk(limit)

    def _disk(self, incoming):
        try:
            require_disk(self.temp, incoming)
        except OSError as exc:
            raise AssetLimit("Недостаточно места для экспорта 3D. Освободите место и повторите.") from exc

    def check(self):
        self._disk(0)
        _size(self.temp, self.limit, f"Временный экспорт превышает {self.limit >> 20} МиБ. Извлечение остановлено.")

    def finish(self):
        self.check()
        # Recheck shared usage after the last write, including other app instances.
        _size(self.root, CACHE_BYTES - 32, _CACHE_FULL)
        if self.shutdown is not None and self.shutdown.is_set():
            raise AssetLimit("Экспорт отменён при закрытии приложения.")


MAP_BYTES = 2 << 30
MAP_CACHE_BYTES = 16 << 30
MAP_ENTRIES = 20000
GLTF_BYTES = 16 << 20
MAP_START_BYTES = 256 << 20
_MAP_FULL = "Кэш карт заполнен (16 ГиБ). Сохранённые карты доступны. Проверьте место перед повтором."


class MapBudget(ExportBudget):
    """The stage is part of the shared map tree. Reserve room for normalization too."""
    def __init__(self, root, temp, shutdown):
        self.root, self.temp, self.shutdown = root, temp, shutdown
        remaining = MAP_CACHE_BYTES - _size(root, MAP_CACHE_BYTES, _MAP_FULL, entries_limit=150000)
        if remaining < MAP_START_BYTES:
            raise AssetLimit(_MAP_FULL)
        self.limit = min(MAP_BYTES, remaining)
        self._disk(MAP_START_BYTES)

    def check(self, extra=0):
        if self.shutdown.is_set():
            raise AssetLimit("Подготовка карты остановлена при закрытии приложения.")
        self._disk(extra)
        _size(self.temp, self.limit - extra,
              _MAP_FULL if self.limit < MAP_BYTES else "Экспорт карты превышает 2 ГиБ.",
              entries_limit=MAP_ENTRIES, maps=True)

    def finish(self):
        self.check()
        _size(self.root, MAP_CACHE_BYTES, _MAP_FULL, entries_limit=150000)
        self.check()


def collect(process, args, timeout, shutdown, check=None):
    """Drain both binary pipes concurrently, also on Windows. The caller reaps on failure."""
    deadline = time.monotonic() + timeout
    out_limit = LIST_BYTES if "-l" in args else DATA_BYTES if "--block" in args else LOG_BYTES
    failed = threading.Event()
    wake = threading.Event()
    errors = []
    stdout, stderr = bytearray(), bytearray()

    def drain(pipe, buf, limit, label):
        try:
            with pipe:
                while not failed.is_set():
                    chunk = pipe.read(65536)
                    if not chunk:
                        return
                    if len(buf) + len(chunk) > limit:
                        raise AssetLimit(f"Внешний процесс превысил лимит {label} ({limit >> 20} МиБ).")
                    buf.extend(chunk)
        except (AssetLimit, OSError, ValueError, MemoryError) as exc:
            errors.append(exc)
            failed.set()
        finally:
            wake.set()

    readers = [
        threading.Thread(target=drain, daemon=True, args=(process.stdout, stdout, out_limit, "stdout")),
        threading.Thread(target=drain, daemon=True, args=(process.stderr, stderr, LOG_BYTES, "stderr")),
    ]
    try:
        for reader in readers:
            reader.start()
        while True:
            if failed.is_set():
                raise errors[0]
            if shutdown.is_set():
                raise AssetLimit("Операция остановлена при закрытии приложения.")
            if check:
                check()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ProcessDeadline("Истекло время выполнения внешнего процесса. Повторите операцию.")
            if process.poll() is not None and not any(r.is_alive() for r in readers):
                if errors:
                    raise errors[0]
                if check:
                    check()
                return stdout.decode("utf-8", "replace"), stderr.decode("utf-8", "replace")
            wake.wait(min(POLL_SECONDS, remaining))
            wake.clear()
    finally:
        failed.set()
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        for reader in readers:
            if reader.ident is not None:
                reader.join(timeout=1)
