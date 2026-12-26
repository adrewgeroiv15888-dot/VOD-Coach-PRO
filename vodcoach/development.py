"""Small, per-player historical projections. No snapshot archive is opened."""

from __future__ import annotations

from .timeline import decisions


def project(report: dict) -> dict:
    sid = report["steamid"]
    stats = report.get("personal_stats") or {}
    situations = stats.get("situations") or {}
    rounds = {r["round"]: r for r in report.get("rounds", [])}
    clips = decisions(report)
    outcomes = {}
    evidence = []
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
        if rd and isinstance(tick, int) and rd["start_tick"] <= tick <= rd["end_tick"]:
            evidence.append(
                {
                    "kind": kind,
                    "round": rd["round"],
                    "tick": tick,
                    "side": rd.get("player_side"),
                    "value": value,
                }
            )

    for clip in clips:
        if clip["kind"] == "opening_win" and rounds[clip["round"]].get("won") is False:
            record("lead", clip)
        if clip["kind"] == "trade":
            record("reply", clip, clip["response_seconds"])
    postplant = {"CT": [0, 0], "T": [0, 0]}
    for event in report.get("postplants") or []:
        side = event.get("side")
        if (
            event.get("player") != sid
            or event.get("alive") is not True
            or side not in postplant
            or not isinstance(event.get("won"), bool)
        ):
            continue
        postplant[side][1] += 1
        if event["won"]:
            postplant[side][0] += 1
        else:
            record("after_plant", event)
    for death in stats.get("death_reviews") or []:
        pos = death.get("position_context") or {}
        distance = pos.get("nearest_teammate_distance")
        age = pos.get("snapshot_age_seconds")
        if (
            isinstance(distance, (float, int))
            and distance >= 650
            and isinstance(age, (float, int))
            and 0 <= age <= 1
            and death.get("trade_status") == "untraded"
        ):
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
        played == len(rounds)
        and stats.get("deaths") == len(deaths)
        and "kills" in report
    )
    return {
        "clutch_wins": situations.get("clutch_wins"),
        "clutches": situations.get("clutch_rounds"),
        "trades": sum(d["kind"] == "trade" for d in clips)
        if report.get("tick_rate") and "kills" in report
        else None,
        "utility": (stats.get("utility") or {}).get("utility_damage"),
        "survived": played - len(deaths) if complete else None,
        "played": played,
        "outcomes": outcomes,
        "postplant": postplant if "postplants" in report else None,
        "evidence": evidence,
    }
