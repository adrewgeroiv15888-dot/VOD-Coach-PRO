"""Optional independent CS2 tick-data diagnostics powered by demoparser2.

The Go parser remains authoritative for event ordering and the replay schema.
This cross-check is deliberately optional and is not included in the release build.
It uses only standard-library processing so the desktop app does not need pandas.
"""
from __future__ import annotations

import math
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from statistics import median
from typing import Any


def diagnose_demo(path: str | Path) -> dict[str, Any]:
    demo = Path(path)
    if not demo.is_file() or demo.suffix.lower() != ".dem":
        raise ValueError("demoparser2 diagnostics currently require an unpacked .dem file")

    from demoparser2 import DemoParser

    parser = DemoParser(str(demo))
    frame = parser.parse_ticks(["X", "Y", "Z", "yaw", "pitch", "health", "is_alive"])
    if frame is None:
        rows = []
    elif hasattr(frame, "to_dict"):
        rows = frame.to_dict("records")
    else:
        rows = list(frame)

    if not rows:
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
    missing = required.difference(rows[0])
    if missing:
        raise RuntimeError("demoparser2 missing expected fields: " + ", ".join(sorted(missing)))

    valid: list[tuple[float, str, float, float, float]] = []
    for row in rows:
        try:
            tick = float(row["tick"])
            steamid = str(row["steamid"]).strip()
            x, y, z = (float(row[axis]) for axis in ("X", "Y", "Z"))
        except (KeyError, TypeError, ValueError):
            continue
        if not steamid or not all(math.isfinite(value) for value in (tick, x, y, z)):
            continue
        valid.append((tick, steamid, x, y, z))

    if not valid:
        raise RuntimeError("demoparser2 returned no rows with valid player coordinates")

    valid.sort(key=lambda item: (item[1], item[0]))
    player_ids: set[str] = set()
    moving_ids: set[str] = set()
    gaps: list[float] = []
    previous: dict[str, tuple[float, float, float, float]] = {}

    for tick, steamid, x, y, z in valid:
        player_ids.add(steamid)
        prior = previous.get(steamid)
        if prior is not None:
            prev_tick, prev_x, prev_y, prev_z = prior
            gaps.append(tick - prev_tick)
            if abs(x - prev_x) + abs(y - prev_y) + abs(z - prev_z) > 0.05:
                moving_ids.add(steamid)
        previous[steamid] = (tick, x, y, z)

    ticks = [row[0] for row in valid]
    return {
        "engine": "demoparser2",
        "version": _version(),
        "frames": len(valid),
        "players": len(player_ids),
        "moving_players": len(moving_ids),
        "tick_min": int(min(ticks)),
        "tick_max": int(max(ticks)),
        "median_tick_gap": float(median(gaps)) if gaps else None,
        "coordinate_rows": len(valid),
        "warning": None,
    }


def _version() -> str:
    try:
        return version("demoparser2")
    except PackageNotFoundError:
        return "unknown"
