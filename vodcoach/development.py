"""Small, per-player historical projections. No snapshot archive is opened."""

from __future__ import annotations

import math

from .timeline import decisions


def project(report: dict) -> dict:
    sid = report["steamid"]
    stats = report.get("personal_stats") or {}
    situations = stats.get("situations") or {}
    rounds = {r["round"]: r for r in report.get("rounds", [])}
    if len(rounds) != len(report["rounds"]) or any(
        type(n) is not int
        or n <= 0
        or type(r.get("start_tick")) is not int
        or type(r.get("end_tick")) is not int
        or not 0 <= r["start_tick"] < r["end_tick"]
        for n, r in rounds.items()
    ):
        raise ValueError("Invalid round boundaries")
    clips = decisions(report)
    outcomes = {}
    evidence = []
    opportunities = {
        side: {"lead": 0, "after_plant": 0, "spacing": 0, "opening_loss": 0}
        for side in ("CT", "T")
    }
    first = {side: [0, 0] for side in opportunities}
    for side in ("CT", "T"):
        sample = [
            r
            for r in rounds.values()
            if r.get("player_side") == side and isinstance(r.get("won"), bool)
        ]
        outcomes[side] = [sum(r["won"] for r in sample), len(sample)]

    def record(kind, item, value=None):
        rd = rounds.get(item.get("round"))
        tick = item.get("tick")
        if rd and type(tick) is int and rd["start_tick"] <= tick <= rd["end_tick"]:
            evidence.append(
                {
                    "kind": kind,
                    "round": rd["round"],
                    "tick": tick,
                    "side": rd.get("player_side") or item.get("side"),
                    "value": value,
                }
            )

    for clip in clips:
        rd = rounds[clip["round"]]
        side = rd.get("player_side")
        if side not in opportunities or side != clip["side"]:
            continue
        if clip["kind"] in ("opening_win", "opening_loss"):
            opportunities[side]["opening_loss"] += 1
            if clip["kind"] == "opening_loss":
                record("opening_loss", clip)
            first[side][1] += 1
            first[side][0] += int(clip["kind"] == "opening_win")
        if clip["kind"] == "opening_win" and type(rd.get("won")) is bool:
            opportunities[side]["lead"] += 1
            if not rd["won"]:
                record("lead", clip)
        if clip["kind"] == "trade":
            record("reply", clip, clip["response_seconds"])
    postplant = {"CT": [0, 0], "T": [0, 0]}
    plants = set()
    for event in report.get("postplants") or []:
        rd = rounds.get(event.get("round"))
        side = event.get("side")
        if (
            not rd
            or type(event.get("tick")) is not int
            or not rd["start_tick"] <= event["tick"] <= rd["end_tick"]
            or rd["round"] in plants
            or rd.get("player_side") not in (None, side)
            or (rd.get("won") is not None and rd["won"] is not event.get("won"))
            or event.get("player") != sid
            or event.get("alive") is not True
            or side not in postplant
            or not isinstance(event.get("won"), bool)
        ):
            continue
        plants.add(rd["round"])
        opportunities[side]["after_plant"] += 1
        postplant[side][1] += 1
        if event["won"]:
            postplant[side][0] += 1
        else:
            record("after_plant", event)
    victim_ticks = {
        (k.get("round"), k.get("tick"))
        for k in report.get("kills", [])
        if k.get("victim") == sid and k.get("phase", "round") == "round"
    }
    for death in stats.get("death_reviews") or []:
        key = (death.get("round"), death.get("tick"))
        rd = rounds.get(key[0])
        if (
            not rd
            or key not in victim_ticks
            or rd.get("player_side") not in opportunities
        ):
            continue
        if type(key[1]) is not int or not rd["start_tick"] <= key[1] <= rd["end_tick"]:
            continue
        pos = death.get("position_context") or {}
        distance = pos.get("nearest_teammate_distance")
        age = pos.get("snapshot_age_seconds")
        if (
            number(distance)
            and number(age)
            and 0 <= age <= 1
            and death.get("trade_status") in ("traded", "untraded")
        ):
            victim_ticks.remove(key)
            opportunities[rd["player_side"]]["spacing"] += 1
            if death["trade_status"] == "untraded" and distance >= 650:
                record("spacing", death, distance)
    # A missing victim event alone cannot establish survival in partial reports.
    deaths = {
        k["round"]
        for k in report.get("kills", [])
        if k.get("victim") == sid
        and k.get("phase", "round") == "round"
        and k.get("round") in rounds
        and rounds[k["round"]]["start_tick"]
        <= k["tick"]
        <= rounds[k["round"]]["end_tick"]
    }
    played = stats.get("rounds_played")
    complete = (
        type(played) is int
        and type(stats.get("deaths")) is int
        and played == len(rounds)
        and stats.get("deaths") == len(deaths)
        and "kills" in report
    )
    return {
        "opportunities": opportunities,
        "first": first,
        "kills": stats.get("kills"),
        "deaths": stats.get("deaths"),
        "clutch_wins": situations.get("clutch_wins"),
        "clutches": situations.get("clutch_rounds"),
        "trades": sum(d["kind"] == "trade" for d in clips)
        if report.get("tick_rate") and complete
        else None,
        "utility": (stats.get("utility") or {}).get("utility_damage")
        if (stats.get("utility") or {}).get("utility_damage_known") is not False
        else None,
        "survived": played - len(deaths) if complete else None,
        "played": played,
        "outcomes": outcomes,
        "postplant": postplant if "postplants" in report else None,
        "evidence": evidence,
    }


def number(x):
    return type(x) in (float, int) and math.isfinite(x) and x >= 0


def period(rows):
    """Match means and pooled counts have different, explicit denominators."""

    def counts(pairs, ratio=False):
        pairs = [
            (a, b)
            for a, b in pairs
            if type(a) is int
            and type(b) is int
            and a >= 0
            and b >= 0
            and (ratio or (b > 0 and a <= b))
        ]
        if not pairs:
            return None
        return [sum(a for a, _ in pairs), sum(b for _, b in pairs), len(pairs)]

    def mean(key):
        values = [r[key] for r in rows if number(r.get(key))]
        return [round(sum(values) / len(values), 2), len(values)] if values else None

    metrics = {k: mean(k) for k in ("adr", "trades", "utility")}
    for name, a, b in (
        ("kd", "kills", "deaths"),
        ("opening", "openings", "attempts"),
        ("clutch", "clutch_wins", "clutches"),
        ("survival", "survived", "played"),
    ):
        metrics[name] = counts(((r.get(a), r.get(b)) for r in rows), name == "kd")
    for side in ("CT", "T"):
        for key in ("outcomes", "first", "postplant"):
            metrics[key + side] = counts(
                (r.get(key) or {}).get(side, (None, None)) for r in rows
            )
    return {"ids": [r["match_id"] for r in rows], "metrics": metrics}


def cohorts(matches):
    groups = {}
    for row in matches.values():
        key = row["map_name"], row["role_used"]
        if all(
            isinstance(v, str) and v.strip().lower() not in ("", "unknown", "auto")
            for v in key
        ):
            groups.setdefault(key, []).append(row)
    result = []
    for (name, role), rows in groups.items():
        # SQLite supplies analysis order, including a deterministic tie break.
        size = min(5, max(1, len(rows) // 2))
        result.append(
            {
                "map": name,
                "role": role,
                "recent": period(rows[:size]),
                "prior": period(rows[size:]),
            }
        )
    return result


def anchored_issues(report):
    """Legacy recurring API may only cite events involving this player."""
    sid = report["steamid"]
    rounds = {r["round"]: r for r in report["rounds"]}
    sources = {}
    for source in ("kills", "observations", "postplants"):
        for event in report.get(source) or []:
            n, t = event.get("round"), event.get("tick")
            if type(n) is not int or type(t) is not int or n not in rounds:
                continue
            rd = rounds[n]
            if not rd["start_tick"] <= t <= rd["end_tick"]:
                continue
            if source == "kills":
                if (
                    sid not in (event.get("attacker"), event.get("victim"))
                    or event.get("phase", "round") != "round"
                ):
                    continue
            elif event.get("player") != sid:
                continue
            sources.setdefault((n, t), source)
    found = {}
    for f in report.get("findings") or []:
        if not f.get("is_issue") or not f.get("key") or f["key"] in found:
            continue
        evidence = []
        for e in f.get("evidence") or []:
            key = e.get("round"), e.get("tick")
            if not all(type(v) is int for v in key) or key not in sources:
                continue
            if f.get("side") and f["side"] != rounds[key[0]].get("player_side"):
                continue
            evidence.append(
                {"round": key[0], "tick": key[1], "source": sources[key], "player": sid}
            )
        if evidence:
            found[f["key"]] = {
                **f,
                "evidence": evidence,
                "match_id": report["match_id"],
            }
    return list(found.values())
