"""Lossless index into existing arrays. No second copy of positions or event payloads."""
import math

SOURCES = {"kills": "kill", "shot_events": "shot", "damage_events": "damage",
           "grenade_trajectories": "grenade", "bomb_events": "bomb", "blind_events": "blind"}


def timeline(report):
    rate = report.get("tick_rate")
    if not isinstance(rate, (float, int)) or not math.isfinite(rate) or rate <= 0:
        rate = None
    rounds = {r["round"]: r for r in report.get("rounds", []) if "round" in r}
    events = []
    for source, kind in SOURCES.items():
        for index, row in enumerate(report.get(source) or []):
            fields = row.get("fields") or {}
            tick = row.get("tick", row.get("start_tick", row.get("throw_tick")))
            if tick is None and row.get("points"):
                tick = row["points"][0].get("tick")
            rd = rounds.get(row.get("round"))
            if not rd or not isinstance(tick, int) or not rd.get("start_tick", 0) <= tick <= rd.get("end_tick", -1):
                continue
            player = (row.get("attacker") or row.get("thrower_steamid") or row.get("steamid")
                      or fields.get("attacker_steamid") or fields.get("steamid"))
            events.append(dict(round_id=rd["round"], tick=tick, player_id=player,
                               timestamp=(tick-rd["start_tick"])/rate if rate else None,
                               source=source, index=index, kind=kind))
    events.sort(key=lambda e: (e["round_id"], e["tick"]))
    return dict(version=1, match_id=report.get("match_id"), tick_rate=rate,
                unavailable=None if rate else "unknown tick rate", events=events)
