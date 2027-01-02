"""Conservative firing-cadence facts from CS2 demo events.

The demo does not contain raw mouse/keyboard input. Sparse position samples cannot
reliably classify counter-strafing or weapon firing modes, so this module reports
only observed shot timing and does not infer tap/burst/spray intent.
"""
from __future__ import annotations

from statistics import median


def _shot_fields(event):
    fields = event.get("fields") or {}
    steamid = (
        fields.get("steamid") or fields.get("player_steamid")
        or fields.get("attacker_steamid") or ""
    )
    return str(steamid), int(event.get("tick") or 0), str(fields.get("weapon") or "").removeprefix("weapon_")


def build_micro_analysis(match, steamid: str) -> dict:
    """Summarize shot cadence without claiming to measure aim or movement inputs."""
    shots = []
    for event in match.shot_events or []:
        player_id, tick, weapon = _shot_fields(event)
        if player_id == str(steamid) and tick > 0:
            shots.append({
                "round": int(event.get("round") or 0),
                "tick": tick,
                "weapon": weapon or None,
            })
    shots.sort(key=lambda row: (row["round"], row["tick"]))

    tick_rate = max(1.0, float(getattr(match, "tick_rate", 64) or 64))
    max_gap_ticks = tick_rate * 0.45
    sequences = []
    for shot in shots:
        if (
            not sequences
            or sequences[-1]["round"] != shot["round"]
            or sequences[-1]["weapon"] != shot["weapon"]
            or shot["tick"] - sequences[-1]["last_tick"] > max_gap_ticks
        ):
            sequences.append({
                "round": shot["round"],
                "first_tick": shot["tick"],
                "last_tick": shot["tick"],
                "shots": 1,
                "weapon": shot["weapon"],
                "intervals": [],
            })
            continue
        sequence = sequences[-1]
        sequence["intervals"].append((shot["tick"] - sequence["last_tick"]) / tick_rate)
        sequence["last_tick"] = shot["tick"]
        sequence["shots"] += 1

    for sequence in sequences:
        sequence["duration_seconds"] = round(
            (sequence["last_tick"] - sequence["first_tick"]) / tick_rate, 3
        )
        sequence["median_intershot_seconds"] = (
            round(median(sequence["intervals"]), 3) if sequence["intervals"] else None
        )
        sequence.pop("intervals", None)

    return {
        "available": bool(shots),
        "source": "demo_weapon_fire_events",
        "summary": {
            "shots": len(shots),
            "firing_sequences": len(sequences),
            "multi_shot_sequences": sum(1 for sequence in sequences if sequence["shots"] > 1),
        },
        "shots": shots[:200],
        "sequences": sequences[:100],
        "limitations": [
            "DEMO фиксирует события выстрелов, но не исходные нажатия клавиш и движения мыши.",
            "Позиционные снимки дискретны и не позволяют надёжно определить точный counter-strafe в момент выстрела.",
            "Tap, burst и spray не классифицируются: интервалы выстрелов сами по себе не доказывают выбранный режим или его правильность.",
            "Качество прицеливания, crosshair placement и причину промаха нельзя установить по одним событиям WeaponFire.",
        ],
    }
