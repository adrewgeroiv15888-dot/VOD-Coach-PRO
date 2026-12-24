"""Lossless index into existing arrays. No second copy of positions or event payloads."""

import math

SOURCES = {
    "kills": "kill",
    "shot_events": "shot",
    "damage_events": "damage",
    "grenade_trajectories": "grenade",
    "bomb_events": "bomb",
    "blind_events": "blind",
}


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
            if (
                not rd
                or not isinstance(tick, int)
                or not rd.get("start_tick", 0) <= tick <= rd.get("end_tick", -1)
            ):
                continue
            player = (
                row.get("attacker")
                or row.get("thrower_steamid")
                or row.get("steamid")
                or fields.get("attacker_steamid")
                or fields.get("steamid")
            )
            events.append(
                {
                    "round_id": rd["round"],
                    "tick": tick,
                    "player_id": player,
                    "timestamp": (tick - rd["start_tick"]) / rate if rate else None,
                    "source": source,
                    "index": index,
                    "kind": kind,
                }
            )
    events.sort(key=lambda e: (e["round_id"], e["tick"]))
    return {
        "version": 1,
        "match_id": report.get("match_id"),
        "tick_rate": rate,
        "unavailable": None if rate else "unknown tick rate",
        "events": events,
    }


def decisions(report):
    """Observed contacts only. A round result never implies fault."""
    rate = report.get("tick_rate")
    if not rate or rate <= 0:
        return []
    sid = report.get("steamid")
    result = []
    by_round = {}
    for kill in report.get("kills", []):
        by_round.setdefault(kill.get("round"), []).append(kill)
    for rd in report.get("rounds", []):
        events = sorted(
            (
                k
                for k in by_round.get(rd["round"], ())
                if k.get("is_duel") is not False
                and k.get("attacker_side") in ("T", "CT")
                and k.get("victim_side") in ("T", "CT")
                and k["attacker_side"] != k["victim_side"]
                and rd["start_tick"] <= k["tick"] <= rd["end_tick"]
            ),
            key=lambda k: k["tick"],
        )
        for i, k in enumerate(events):
            won = sid == k.get("attacker")
            if not sid or sid not in (k.get("attacker"), k.get("victim")):
                continue
            if i == 0:
                title = "Первый фраг" if won else "Первая смерть"
                if won and rd.get("won") is False:
                    title += " · раунд проигран"
                advice = "Проверь, как команда использовала пространство после контакта и был ли путь отхода."
            elif won and k.get("traded"):
                title = "Размен"
                advice = "Сравни расстояние до напарника и время повторного контакта."
            else:
                continue
            tick = k["tick"]
            result.append(
                {
                    "round": rd["round"],
                    "tick": tick,
                    "title": title,
                    "player": sid,
                    "start": max(rd["start_tick"], tick - 6 * rate),
                    "end": min(rd["end_tick"], tick + 5 * rate),
                    "attacker": k.get("attacker"),
                    "victim": k.get("victim"),
                    "weapon": k.get("weapon"),
                    "source": "kills",
                    "level": "fact",
                    "review": advice,
                }
            )
    return result
