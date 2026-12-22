"""Evidence-grounded micro mechanics from CS2 demo telemetry.

This module deliberately separates measurable facts (speed at shot, cadence, shot mode)
from coaching hypotheses (whether a tap/burst/spray was optimal). A demo does not contain
raw mouse/keyboard input, so it cannot prove hand movement or intent.
"""
from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from statistics import median


# Approximate standing max speeds in Source units/sec. Used only to normalize movement;
# weapon-specific values are deliberately conservative and can be calibrated later.
WEAPON_MAX_SPEED = {
    "ak47": 215.0, "m4a1": 225.0, "m4a1_silencer": 225.0, "famas": 220.0,
    "galilar": 215.0, "aug": 220.0, "sg556": 215.0, "awp": 200.0,
    "ssg08": 230.0, "scar20": 215.0, "g3sg1": 215.0,
    "deagle": 230.0, "usp_silencer": 240.0, "hkp2000": 240.0,
    "glock": 240.0, "p250": 240.0, "tec9": 240.0, "fiveseven": 240.0,
    "mp9": 240.0, "mac10": 240.0, "mp7": 220.0, "mp5sd": 235.0,
    "ump45": 230.0, "p90": 230.0, "bizon": 240.0,
}


def _weapon_name(value):
    return str(value or "").lower().removeprefix("weapon_").replace(" ", "")


def _shot_fields(event):
    fields = event.get("fields") or {}
    return str(fields.get("steamid") or fields.get("player_steamid") or
               fields.get("attacker_steamid") or ""), int(event.get("tick") or 0), _weapon_name(fields.get("weapon"))


def _sample_speed(frame):
    if frame is None or frame.get("velocity_known") is False:
        return None
    vx, vy = frame.get("velocity_x"), frame.get("velocity_y")
    if vx is None or vy is None:
        return None
    return (float(vx) ** 2 + float(vy) ** 2) ** 0.5


def build_micro_analysis(match, steamid: str) -> dict:
    """Summarize measurable individual mechanics without inventing target intent."""
    frames_by_round = defaultdict(list)
    for frame in getattr(match, "micro_frames", []) or getattr(match, "map_snapshots", []):
        if str(frame.get("steamid") or "") == str(steamid):
            frames_by_round[int(frame.get("round") or 0)].append(frame)
    frame_ticks = {}
    for rnd, frames in frames_by_round.items():
        frames.sort(key=lambda row: int(row.get("tick") or 0))
        frame_ticks[rnd] = [int(row.get("tick") or 0) for row in frames]

    shots = []
    for event in match.shot_events or []:
        sid, tick, weapon = _shot_fields(event)
        if sid == str(steamid) and tick:
            shots.append((int(event.get("round") or 0), tick, weapon, dict(event.get("fields") or {})))
    shots.sort(key=lambda row: row[1])

    measured = []
    unknown_speed = 0
    for rnd, tick, weapon, shot_fields in shots:
        candidates = frames_by_round.get(rnd, [])
        ticks = frame_ticks.get(rnd, [])
        index = bisect_right(ticks, tick) - 1
        frame = candidates[index] if index >= 0 else None
        age = tick - ticks[index] if index >= 0 else None
        speed = _sample_speed(frame)
        previous_frame = candidates[index - 1] if index >= 1 else None
        previous_speed = _sample_speed(previous_frame)
        previous_gap = tick - int(previous_frame.get("tick") or 0) if previous_frame else None
        max_speed = WEAPON_MAX_SPEED.get(weapon)
        threshold = max_speed * 0.34 if max_speed else None
        sample_fresh = age is not None and age <= max(4, int(match.tick_rate / 8))
        moving = speed is not None and threshold is not None and speed > threshold and sample_fresh
        row = {
            "round": rnd, "tick": tick, "weapon": weapon or None,
            "view_yaw": shot_fields.get("yaw"), "view_pitch": shot_fields.get("pitch"),
            "eye_position_available": bool(shot_fields.get("has_eye_position")),
            "horizontal_speed": round(speed, 1) if speed is not None else None,
            "movement_threshold": round(threshold, 1) if threshold is not None else None,
            "moving_at_shot": moving if speed is not None and threshold is not None and sample_fresh else None,
            "speed_before_shot": round(previous_speed, 1) if previous_speed is not None else None,
            "braking_before_shot": (previous_speed > threshold and speed <= threshold and previous_gap is not None and previous_gap <= int(match.tick_rate * 0.2)) if previous_speed is not None and speed is not None and threshold is not None and sample_fresh else None,
            "sample_age_ticks": age,
            "sample_quality": "nearby" if age is not None and age <= max(4, int(match.tick_rate / 8)) else "stale_or_missing",
            "evidence": "measured player velocity from demo frame" if speed is not None else "velocity unavailable",
        }
        if speed is None:
            unknown_speed += 1
        measured.append(row)

    moving_shots = sum(1 for row in measured if row["moving_at_shot"] is True)
    known_shots = sum(1 for row in measured if row["moving_at_shot"] is not None)
    shots_with_speed = sum(1 for row in measured if row["horizontal_speed"] is not None)
    # Group consecutive shots into firing sequences. This labels the observed cadence,
    # not whether the player should have chosen that cadence in the situation.
    sequences = []
    for row in measured:
        if not sequences or sequences[-1]["round"] != row["round"] or (row["tick"] - sequences[-1]["last_tick"]) / max(1.0, match.tick_rate) > 0.28:
            sequences.append({"round": row["round"], "first_tick": row["tick"], "last_tick": row["tick"], "shots": 1, "weapon": row["weapon"]})
        else:
            sequences[-1]["last_tick"] = row["tick"]
            sequences[-1]["shots"] += 1
    for seq in sequences:
        seq["mode_observed"] = "tap" if seq["shots"] == 1 else "short_burst" if seq["shots"] <= 4 else "spray_sequence"
        seq["duration_seconds"] = round((seq["last_tick"] - seq["first_tick"]) / max(1.0, match.tick_rate), 3)

    return {
        "available": bool(shots and frames_by_round),
        "source": "demo_telemetry",
        "limitations": [
            "DEMO не содержит исходные движения мыши и нажатия клавиш.",
            "Скорость в момент выстрела оценивается по ближайшему предшествующему frame; точность зависит от частоты кадров.",
            "Tap/burst/spray описывают наблюдаемую последовательность выстрелов, но не доказывают, какой режим был оптимален.",
            "Без POV и надёжной информации о видимой цели нельзя уверенно оценить качество crosshair placement или причину промаха.",
        ],
        "summary": {
            "shots": len(measured),
            "shots_with_speed": shots_with_speed,
            "shots_with_movement_assessment": known_shots,
            "shots_without_movement_assessment": len(measured) - known_shots,
            "shots_without_speed": unknown_speed,
            "moving_shots": moving_shots,
            "shots_with_observed_braking": sum(1 for row in measured if row.get("braking_before_shot") is True),
            "shots_without_observed_braking": sum(1 for row in measured if row.get("braking_before_shot") is False),
            "moving_shot_pct": round(100 * moving_shots / known_shots, 1) if known_shots else None,
            "firing_sequences": len(sequences),
            "tap_sequences": sum(1 for row in sequences if row["mode_observed"] == "tap"),
            "burst_sequences": sum(1 for row in sequences if row["mode_observed"] == "short_burst"),
            "spray_sequences": sum(1 for row in sequences if row["mode_observed"] == "spray_sequence"),
            "median_horizontal_speed_at_shot": round(median([row["horizontal_speed"] for row in measured if row["horizontal_speed"] is not None]), 1) if any(row["horizontal_speed"] is not None for row in measured) else None,
        },
        "shots": measured,
        "sequences": sequences,
    }
