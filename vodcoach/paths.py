"""Where the app keeps its files.
Installed / normal run : %LOCALAPPDATA%\\VOD Coach PRO\\{data,reports,logs}
Portable (ZIP)         : <folder with the EXE>\\VODCoachData\\{...}  — enabled by an empty 'portable.txt' next to the EXE
Override (tests, dev)  : VODCOACH_HOME environment variable"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

APP_NAME = "VOD Coach PRO"
SUBDIRS = ("data", "reports", "logs")


def exe_dir() -> Path:
    return Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent


def is_portable() -> bool:
    return (exe_dir() / "portable.txt").exists()


def home_candidates() -> list[Path]:
    env = os.environ.get("VODCOACH_HOME")
    if env:
        return [Path(env)]
    out = []
    if is_portable():
        out.append(exe_dir() / "VODCoachData")
    local = os.environ.get("LOCALAPPDATA")
    out.append((Path(local) if local else Path.home() / ".local" / "share") / APP_NAME)
    out.append(Path(tempfile.gettempdir()) / "VODCoachPRO")  # last resort: read-only portable dir etc.
    return out


def ensure_dirs() -> dict:
    """Create home/data/reports/logs; returns {'home','data','reports','logs','fallback': bool}."""
    last_err = None
    for i, home in enumerate(home_candidates()):
        try:
            for s in SUBDIRS:
                (home / s).mkdir(parents=True, exist_ok=True)
            probe = home / "logs" / ".write_test"
            probe.write_text("ok"); probe.unlink()
            return {"home": home, **{s: home / s for s in SUBDIRS}, "fallback": i > 0 and not os.environ.get("VODCOACH_HOME")}
        except OSError as e:
            last_err = e
    raise OSError(f"Не удалось создать рабочие папки: {last_err}")
