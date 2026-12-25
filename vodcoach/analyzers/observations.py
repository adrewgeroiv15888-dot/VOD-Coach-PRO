"""Round-specific observations. Never infer visibility, intent or a failed play."""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from math import hypot, isfinite

GRENADES = {
    "flashbang",
    "smoke grenade",
    "molotov",
    "incendiary grenade",
    "he grenade",
    "decoy grenade",
}


def observations(report):
    player = report.get("steamid")
    rate = report.get("tick_rate")
    if not player or not rate or rate <= 0:
        return []
    rounds = {r["round"]: r for r in report.get("rounds", [])}
    frames = defaultdict(list)
    for p in report.get("map_snapshots") or []:
        if (
            p.get("round") in rounds
            and p.get("steamid") == player
            and p.get("is_alive")
            and isinstance(p.get("tick"), int)
        ):
            frames[p.get("round")].append(p)
    times = {}
    for number, rows in frames.items():
        rows.sort(key=lambda p: p["tick"])
        times[number] = [p["tick"] for p in rows]

    result = []

    def add(number, tick, kind, **facts):
        rd = rounds.get(number)
        if rd and isinstance(tick, int) and rd["start_tick"] <= tick <= rd["end_tick"]:
            result.append(
                {
                    "round": number,
                    "tick": tick,
                    "kind": kind,
                    "player": player,
                    "side": rd.get("player_side"),
                    **facts,
                }
            )

    deaths = {}
    for kill in report.get("kills") or []:
        number, tick = kill.get("round"), kill.get("tick")
        if (
            kill.get("victim") != player
            or kill.get("phase", "round") != "round"
            or number not in times
        ):
            continue
        if (
            not isinstance(tick, int)
            or not rounds[number]["start_tick"] <= tick <= rounds[number]["end_tick"]
        ):
            continue
        deaths[number] = min(tick, deaths.get(number, tick))
        index = bisect_left(times[number], tick) - 1
        if index < 0:
            continue
        before = frames[number][index]
        inventory = before.get("inventory")
        if tick - before["tick"] <= rate / 4 and isinstance(inventory, str):
            grenades = [
                name.strip()
                for name in inventory.split(",")
                if name.strip().lower() in GRENADES
            ]
            if grenades:
                add(
                    number,
                    tick,
                    "inventory",
                    grenades=grenades,
                    sample_tick=before["tick"],
                )

    for event in report.get("shot_events") or []:
        f = event.get("fields") or {}
        number, tick = event.get("round"), event.get("tick")
        if (f.get("steamid") or f.get("player_steamid")) != player or str(
            f.get("weapon")
        ).lower().removeprefix("weapon_") != "awp":
            continue
        if number not in rounds or not isinstance(tick, int):
            continue
        ticks = times.get(number, [])
        start = bisect_right(ticks, tick) - 1
        end = bisect_left(ticks, tick + 2 * rate)
        details = {}
        if (
            start >= 0
            and end < len(ticks)
            and tick - ticks[start] <= rate / 4
            and ticks[end] - tick <= 2.25 * rate
            and ticks[end] <= rounds[number]["end_tick"]
            and ticks[end] < deaths.get(number, float("inf"))
        ):
            p, q = frames[number][start], frames[number][end]
            if all(
                isinstance(r.get(k), (float, int)) and isfinite(r[k])
                for r in (p, q)
                for k in ("x", "y")
            ):
                details = {
                    "distance_xy": round(hypot(q["x"] - p["x"], q["y"] - p["y"])),
                    "samples": [ticks[start], ticks[end]],
                    "elapsed": round((ticks[end] - ticks[start]) / rate, 2),
                }
        add(number, tick, "awp_shot", **details)

    for event in report.get("bomb_events") or []:
        if event.get("player_steamid") == player and event.get("event_type") in {
            "planted",
            "defuse_start",
            "defused",
            "defuse_aborted",
        }:
            add(
                event.get("round"),
                event.get("tick"),
                event["event_type"],
                site=event.get("site"),
            )
    for event in report.get("grenade_trajectories") or []:
        if event.get("thrower_steamid") == player and event.get("points"):
            add(
                event.get("round"),
                event.get("start_tick"),
                "throw",
                grenade=event.get("type"),
            )
    return sorted(result, key=lambda r: (r["round"], r["tick"]))
