"""Compact, validated player snapshots for positional review and round playback."""
from __future__ import annotations

import math


_FIELDS = ("x", "y", "z", "yaw", "pitch", "health", "velocity", "active_weapon", "armor", "has_helmet", "has_defuser", "inventory", "primary_weapon", "secondary_weapon", "fire_grenades", "smoke_grenades", "he_grenades", "flashbangs", "decoy_grenades", "equipment_value", "money", "has_bomb", "is_scoped")


def _rows(frame):
    if frame is None:
        return []
    if isinstance(frame, list):
        return frame
    if hasattr(frame, "to_dicts"):
        return frame.to_dicts()
    if hasattr(frame, "to_dict"):
        return frame.to_dict("records")
    raise TypeError(f"Unsupported snapshot frame: {type(frame).__name__}")


def _number(value):
    try:
        n = float(value)
        return n if math.isfinite(n) else None
    except (TypeError, ValueError):
        return None


def normalize_snapshots(frames, rounds, tick_rate):
    """Merge periodic and event snapshots, retaining only live-round player coordinates."""
    by_key = {}
    ordered_rounds = sorted(rounds, key=lambda r: r.start_tick)
    for frame in frames:
        for raw in _rows(frame):
            try:
                tick = int(raw.get("tick"))
                sid = str(raw.get("steamid") or "").strip()
                x, y = _number(raw.get("x")), _number(raw.get("y"))
                if not sid or sid in ("0", "None") or x is None or y is None:
                    continue
                rd = next((r for r in ordered_rounds if r.start_tick <= tick <= r.end_tick), None)
                if rd is None:
                    continue
                row = {"round": rd.num, "tick": tick, "steamid": sid,
                       "name": str(raw.get("name") or sid),
                       "side": str(raw.get("side") or "").lower() or None,
                       "x": x, "y": y}
                for field in _FIELDS[2:]:
                    value = raw.get(field)
                    if value is None and field == "armor":
                        value = raw.get("armor_value")
                    if value is None and field == "active_weapon":
                        value = raw.get("weapon")
                    if value is None and field == "has_helmet":
                        value = raw.get("helmet")
                    if value is None and field == "inventory":
                        value = raw.get("weapons")
                    if field in ("active_weapon", "inventory", "primary_weapon", "secondary_weapon"):
                        row[field] = (", ".join(map(str, value)) if isinstance(value, (list, tuple, set)) else str(value)) if value not in (None, "") else None
                    elif field in ("has_helmet", "has_defuser", "has_bomb", "is_scoped"):
                        row[field] = bool(value) if value is not None else None
                    else:
                        row[field] = _number(value)
                by_key[(tick, sid)] = row
            except (TypeError, ValueError):
                continue
    return sorted(by_key.values(), key=lambda r: (r["round"], r["tick"], r["steamid"]))
