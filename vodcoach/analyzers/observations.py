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


def postplants(report, *, team_context=False):
    """Player context at confirmed plants. No inference about intent or line of sight."""
    rate, sid = report.get("tick_rate"), report.get("steamid")
    if (
        (not sid and not team_context)
        or not isinstance(rate, (int, float))
        or not isfinite(rate)
        or rate <= 0
    ):
        return []
    rounds = {r["round"]: r for r in report.get("rounds") or []}
    planted = {}
    for e in report.get("bomb_events") or []:
        n, t = e.get("round"), e.get("tick")
        rd = rounds.get(n)
        if (
            rd
            and e.get("event_type") == "planted"
            and isinstance(t, int)
            and rd["start_tick"] <= t <= rd["end_tick"]
            and (n not in planted or t < planted[n]["tick"])
        ):
            planted[n] = e
    if not planted:
        return []
    frames = defaultdict(dict)
    for p in report.get("map_snapshots") or []:
        n, t = p.get("round"), p.get("tick")
        if (
            n in planted
            and isinstance(t, int)
            and rounds[n]["start_tick"] <= t
            and 0 <= planted[n]["tick"] - t <= rate / 4
            and p.get("steamid")
        ):
            frames[n].setdefault(t, {})
            frames[n][t][p["steamid"]] = p

    rows = []
    for n, plant in sorted(planted.items()):
        tick, rd = plant["tick"], rounds[n]
        end = rd["end_tick"]
        side = rd.get("player_side")
        sample = max(frames[n], default=None)
        players = frames[n].get(sample, {})
        me = players.get(sid, {})
        deaths = {
            k["victim"]
            for k in report.get("kills") or []
            if k.get("round") == n
            and k.get("victim")
            and isinstance(k.get("tick"), int)
            and rd["start_tick"] <= k["tick"] <= tick
        }
        alive = False if sid in deaths else me.get("is_alive")

        def living(team, players=players, deaths=deaths):
            group = [p for p in players.values() if p.get("side") == team]
            if len(group) == 5 and all(
                isinstance(p.get("is_alive"), bool) for p in group
            ):
                return sum(p["is_alive"] and p["steamid"] not in deaths for p in group)
            return None

        if team_context:
            rows.append(
                {
                    "round": n,
                    "tick": tick,
                    "site": plant.get("site"),
                    "ct": living("CT"),
                    "t": living("T"),
                }
            )
            continue
        contacts = []
        for hit in report.get("damage_events") or []:
            f = hit.get("fields") or {}
            t = hit.get("tick")
            if (
                hit.get("round") == n
                and isinstance(t, int)
                and tick <= t <= end
                and {f.get("attacker_side"), f.get("victim_side")} == {"CT", "T"}
                and sid in (f.get("attacker_steamid"), f.get("victim_steamid"))
                and (f.get("dmg_health") or 0) > 0
            ):
                contacts.append(t)
        defuses = [
            e["tick"]
            for e in report["bomb_events"]
            if e.get("round") == n
            and e.get("event_type") == "defuse_start"
            and e.get("player_steamid") == sid
            and isinstance(e.get("tick"), int)
            and tick <= e["tick"] <= end
        ]
        rows.append(
            {
                "round": n,
                "tick": tick,
                "player": sid,
                "side": side,
                "site": plant.get("site"),
                "sample_tick": sample,
                "alive": alive,
                "ct": living("CT"),
                "t": living("T"),
                "kit": me.get("has_defuser") if side == "CT" and alive else None,
                "first_damage_s": round((min(contacts) - tick) / rate, 2)
                if contacts and alive
                else None,
                "defuse_starts": len(set(defuses)),
                "won": rd.get("won"),
            }
        )
    return rows
