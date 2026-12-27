"""Compact index into existing arrays. No second copy of positions or event payloads."""

import math

TIMELINE_VERSION = 2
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
    counts = {}
    skipped = 0
    for source, kind in SOURCES.items():
        reasons = {}
        counts[source] = stats = {"indexed": 0, "skipped": 0, "reasons": reasons}
        for index, row in enumerate(report.get(source) or []):
            fields = row.get("fields") or {}
            tick = row.get("tick", row.get("start_tick", row.get("throw_tick")))
            if tick is None and row.get("points"):
                tick = row["points"][0].get("tick")
            number = row.get("round")
            rd = rounds.get(number) if type(number) is int else None
            reason = None
            if rd is None:
                reason = "unknown_round" if number is not None else "missing_round"
            elif type(tick) is not int:
                reason = "invalid_tick" if tick is not None else "missing_tick"
            elif (type(rd.get("start_tick")) is not int or type(rd.get("end_tick")) is not int
                  or rd["start_tick"] > rd["end_tick"]):
                reason = "invalid_bounds"
            elif not rd["start_tick"] <= tick <= rd["end_tick"]:
                reason = "outside_round"
            if reason:
                reasons[reason] = reasons.get(reason, 0) + 1
                stats["skipped"] += 1
                skipped += 1
                continue
            stats["indexed"] += 1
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
        "version": TIMELINE_VERSION,
        "diagnostics": {"indexed": len(events), "skipped": skipped, "sources": counts},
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
    from .analyzers.context import TRADE_WINDOW_S

    for kill in report.get("kills", []):
        if kill.get("phase", "round") != "round":
            continue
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
                and type(k.get("tick")) is int
                and rd["start_tick"] <= k["tick"] <= rd["end_tick"]
            ),
            key=lambda k: k["tick"],
        )
        for i, k in enumerate(events):
            won = sid == k.get("attacker")
            if not sid or sid not in (k.get("attacker"), k.get("victim")):
                continue
            previous = (
                next(
                    (
                        other
                        for other in reversed(events[:i])
                        if other.get("attacker")
                        and other["attacker"] == k.get("victim")
                        and other.get("victim") != sid
                        and other["victim_side"] == k["attacker_side"]
                        and k["tick"] - other["tick"] <= int(rate * TRADE_WINDOW_S)
                    ),
                    None,
                )
                if won
                else None
            )
            if i == 0:
                title = "Первый фраг" if won else "Первая смерть"
                if won and rd.get("won") is False:
                    title += " · раунд проигран"
                advice = "Проверь, как команда использовала пространство после контакта и был ли путь отхода."
            elif previous:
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
                    "kind": "trade"
                    if previous
                    else ("opening_win" if won else "opening_loss"),
                    "side": k["attacker_side"] if won else k["victim_side"],
                    "response_seconds": round((tick - previous["tick"]) / rate, 3)
                    if previous
                    else None,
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
