from __future__ import annotations

import logging
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOGGER = "vodcoach"


def setup_logging(logs_dir: Path, level=logging.INFO) -> Path:
    """Rotating file log (1 MB x 5). Also routes uncaught exceptions (main + threads) into the log. Idempotent."""
    logs_dir.mkdir(parents=True, exist_ok=True)
    path = logs_dir / "vodcoach.log"
    lg = logging.getLogger(LOGGER)
    lg.setLevel(level)
    if not any(isinstance(h, RotatingFileHandler) and h.baseFilename == str(path.resolve()) for h in lg.handlers):
        h = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=5, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        lg.addHandler(h)

    def hook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            return
        lg.critical("Необработанное исключение", exc_info=(exc_type, exc, tb))

    sys.excepthook = hook
    threading.excepthook = lambda a: lg.critical("Исключение в потоке %s", getattr(a.thread, "name", "?"),
                                                 exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
    return path


def show_fatal(message: str, log_path: Path | None = None) -> None:
    """User-visible error for the windowed EXE (no console): a native message box on Windows."""
    text = message + (f"\n\nПодробности в журнале:\n{log_path}" if log_path else "")
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, text, "VOD Coach PRO — ошибка", 0x10)
            return
        except (OSError, AttributeError) as exc:
            logging.getLogger(LOGGER).debug("Не удалось показать системное окно ошибки: %s", exc)
    print(text, file=sys.stderr)
