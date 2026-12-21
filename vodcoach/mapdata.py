"""Compact, validated player snapshots for positional review and round playback."""
from __future__ import annotations

import math


_FIELDS = ("x", "y", "z", "yaw", "pitch", "health", "velocity", "active_weapon", "armor",
           "has_helmet", "has_defuser", "inventory", "primary_weapon", "secondary_weapon",
           "fire_grenades", "smoke_grenades", "he_grenades", "flashbangs", "decoy_grenades",
           "equipment_value", "money", "has_bomb", "is_scoped")

_ALIASES = {
    "x": ("x", "X"), "y": ("y", "Y"), "z": ("z", "Z"),
    "yaw": ("yaw", "eye_yaw"), "pitch": ("pitch", "eye_pitch"),
    "health": ("health", "hp", "m_iHealth"),
    "velocity": ("velocity", "speed"),
    "active_weapon": ("active_weapon", "weapon"),
    "armor": ("armor", "armor_value", "m_ArmorValue"),
    "has_helmet": ("has_helmet", "helmet", "m_bHasHelmet", "m_pItemServices.m_bHasHelmet"),
    "has_defuser": ("has_defuser", "defuser", "m_bHasDefuser", "m_pItemServices.m_bHasDefuser"),
    "inventory": ("inventory", "weapons"),
    "primary_weapon": ("primary_weapon", "primary"),
    "secondary_weapon": ("secondary_weapon", "secondary"),
    "fire_grenades": ("fire_grenades", "molotovs", "incendiaries"),
    "smoke_grenades": ("smoke_grenades", "smokes"),
    "he_grenades": ("he_grenades", "he"),
    "flashbangs": ("flashbangs", "flashes"),
    "decoy_grenades": ("decoy_grenades", "decoys"),
    "equipment_value": ("equipment_value", "current_equipment_value"),
    "money": ("money", "account"),
    "has_bomb": ("has_bomb", "c4"),
    "is_scoped": ("is_scoped", "scoped"),
}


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


def _pick(raw, field):
    return next((raw[key] for key in _ALIASES.get(field, (field,))
                 if key in raw and raw[key] is not None), None)


def _boolean(value):
    if value is None:
        return None
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("", "none", "null", "unknown", "nan"):
            return None
        if lowered in ("0", "false", "no", "off"):
            return False
        if lowered in ("1", "true", "yes", "on"):
            return True
    if isinstance(value, (int, float)):
        return bool(value) if math.isfinite(float(value)) else None
    return bool(value)


def normalize_snapshots(frames, rounds, tick_rate):
    """Merge periodic and event snapshots, retaining live-round player state.

    Armor/helmet are nullable facts: absent parser fields remain unknown, never
    silently become zero/false. This matters for old, truncated and partial demos.
    """
    by_key = {}
    ordered_rounds = sorted(rounds, key=lambda r: r.start_tick)
    for frame in frames:
        for raw in _rows(frame):
            try:
                tick = int(raw.get("tick"))
                sid = str(raw.get("steamid") or "").strip()
                x, y = _number(_pick(raw, "x")), _number(_pick(raw, "y"))
                if not sid or sid in ("0", "None") or x is None or y is None:
                    continue
                rd = next((r for r in ordered_rounds if r.start_tick <= tick <= r.end_tick), None)
                if rd is None:
                    continue
                row = {"round": rd.num, "tick": tick, "steamid": sid,
                       "user_id": raw.get("user_id") or raw.get("userid") or raw.get("userID"),
                       "name": str(raw.get("name") or sid),
                       "side": str(raw.get("side") or "").lower() or None,
                       "x": x, "y": y}
                for field in _FIELDS[2:]:
                    value = _pick(raw, field)
                    if field in ("active_weapon", "inventory", "primary_weapon", "secondary_weapon"):
                        row[field] = (", ".join(map(str, value)) if isinstance(value, (list, tuple, set))
                                      else str(value)) if value not in (None, "") else None
                    elif field in ("has_helmet", "has_defuser", "has_bomb", "is_scoped"):
                        row[field] = _boolean(value)
                    else:
                        row[field] = _number(value)
                row["armor_known"] = row.get("armor") is not None
                row["helmet_known"] = row.get("has_helmet") is not None
                by_key[(tick, sid)] = row
            except (TypeError, ValueError):
                continue
    return sorted(by_key.values(), key=lambda r: (r["round"], r["tick"], r["steamid"]))
