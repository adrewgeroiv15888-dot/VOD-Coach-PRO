"""Independent CS2 tick-data diagnostics powered by the Rust demoparser2 engine.

This is deliberately a verification path: the Go parser remains authoritative for
event ordering and the current replay schema until both engines are compared on
real match demos.
"""
from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any


def diagnose_demo(path: str | Path) -> dict[str, Any]:
    demo = Path(path)
    if not demo.is_file() or demo.suffix.lower() != ".dem":
        raise ValueError("demoparser2 diagnostics currently require an unpacked .dem file")

    from demoparser2 import DemoParser

    parser = DemoParser(str(demo))
    frame = parser.parse_ticks(["X", "Y", "Z", "yaw", "pitch", "health", "is_alive"])
    if frame is None or len(frame) == 0:
        return {
            "engine": "demoparser2",
            "version": _version(),
            "frames": 0,
            "players": 0,
            "moving_players": 0,
            "tick_min": None,
            "tick_max": None,
            "median_tick_gap": None,
            "warning": "Rust parser returned no tick rows",
        }

    required = {"tick", "steamid", "X", "Y", "Z"}
    missing = required.difference(frame.columns)
    if missing:
        raise RuntimeError("demoparser2 missing expected fields: " + ", ".join(sorted(missing)))

    import pandas as pd

    valid = frame.dropna(subset=["tick", "steamid", "X", "Y", "Z"]).copy()
    if valid.empty:
        raise RuntimeError("demoparser2 returned no rows with valid player coordinates")

    valid["tick"] = pd.to_numeric(valid["tick"], errors="coerce")
    valid["X"] = pd.to_numeric(valid["X"], errors="coerce")
    valid["Y"] = pd.to_numeric(valid["Y"], errors="coerce")
    valid["Z"] = pd.to_numeric(valid["Z"], errors="coerce")
    valid = valid.dropna(subset=["tick", "X", "Y", "Z"])
    valid = valid.sort_values(["steamid", "tick"])
    groups = valid.groupby("steamid", sort=False)
    gaps = groups["tick"].diff().dropna()
    dx = groups["X"].diff().fillna(0)
    dy = groups["Y"].diff().fillna(0)
    dz = groups["Z"].diff().fillna(0)
    moving = (dx.abs() + dy.abs() + dz.abs()) > 0.05
    moving_players = int(valid.loc[moving].groupby("steamid").ngroups)

    return {
        "engine": "demoparser2",
        "version": _version(),
        "frames": int(len(valid)),
        "players": int(valid["steamid"].nunique()),
        "moving_players": moving_players,
        "tick_min": int(valid["tick"].min()),
        "tick_max": int(valid["tick"].max()),
        "median_tick_gap": float(gaps.median()) if len(gaps) else None,
        "coordinate_rows": int(len(valid)),
        "warning": None,
    }


def _version() -> str:
    try:
        return version("demoparser2")
    except PackageNotFoundError:
        return "unknown"
