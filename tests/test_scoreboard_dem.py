"""Optional independent check for a completed 64 Hz 5v5 with stable rosters."""

import csv
import io
import os
from collections import Counter

import pytest


def opposing(attacker, victim):
    # Nullable CSV columns can encode the same team as "2.0" and "2".
    return {float(attacker or 0), float(victim or 0)} == {2, 3}


def test_rust_csv_side_identity():
    assert not opposing("2.0", "2")
    assert not opposing("", "3")
    assert opposing("3.0", "2")


@pytest.mark.skipif(
    not os.getenv("VODCOACH_SCORE_DEMO"), reason="private DEM not configured"
)
def test_independent_scoreboard():
    from demoparser2 import DemoParser

    from vodcoach.engine import analyze
    from vodcoach.parser import load_demo

    path = os.environ["VODCOACH_SCORE_DEMO"]
    match = load_demo(path)
    parser = DemoParser(path)

    def rows(df):
        # Keep nullable event IDs as strings without converting SteamIDs to float.
        return list(csv.DictReader(io.StringIO(df.to_csv(index=False))))

    ends = rows(parser.parse_event("round_end"))
    starts = rows(parser.parse_event("round_start"))
    deaths = rows(parser.parse_event("player_death", player=["team_num"]))
    fields = ["kills_total", "deaths_total", "assists_total", "damage_total"]
    scores = rows(
        parser.parse_ticks(
            fields + ["team_num", "team_rounds_total", "is_alive"],
            ticks=[int(e["tick"]) for e in ends],
        )
    )
    final = {x["steamid"]: x for x in scores if x["tick"] == ends[-1]["tick"]}
    assert len(final) == 10
    score = sorted(
        int(next(x["team_rounds_total"] for x in final.values() if x["team_num"] == t))
        for t in ("2", "3")
    )
    n = sum(score)
    # Discard knife/restart events using the independent final team totals.
    assert n == len(match.rounds) and n > 0
    assert [r.winner_side for r in match.rounds] == [e["winner"] for e in ends[-n:]]
    report = analyze(match, next(iter(final))).to_dict()
    assert sorted(Counter(r["won"] for r in report["rounds"]).values()) == score

    kast = Counter()
    for end in ends[-n:]:
        t = int(end["tick"])
        start = max(int(x["tick"]) for x in starts if int(x["tick"]) < t)
        credited = {
            x["steamid"]
            for x in scores
            if int(x["tick"]) == t and x["is_alive"] == "True"
        }
        duels = [
            x
            for x in deaths
            if start <= int(x["tick"]) <= t
            and x["attacker_steamid"] in final
            and opposing(x["attacker_team_num"], x["user_team_num"])
        ]
        for x in duels:
            credited.update([x["attacker_steamid"], x["assister_steamid"]])
            if any(
                y["user_steamid"] == x["attacker_steamid"]
                and y["attacker_steamid"] != x["user_steamid"]
                and 0 < int(y["tick"]) - int(x["tick"]) <= 336
                for y in duels
            ):
                credited.add(x["user_steamid"])
        kast.update(credited)
    for sid, row in final.items():
        stats = report["player_stats"][sid]
        assert stats["rounds_played"] == n
        assert [stats[k] for k in ("kills", "deaths", "assists", "total_damage")] == [
            int(row[k]) for k in fields
        ]
        assert stats["adr"] == pytest.approx(int(row["damage_total"]) / n)
        assert stats["kast_rounds"] == kast[sid]
        assert stats["kast"] == round(100 * kast[sid] / n, 1)

    # Compare DEM server ticks by round ordinal, not Go frame numbers.
    freezes = rows(parser.parse_event("round_freeze_end"))[-n:]
    assert len(freezes) == n
    inventory = rows(parser.parse_ticks(
        ["team_num", "current_equip_value"], ticks=[int(x["tick"]) for x in freezes],
    ))
    for rd, freeze in zip(match.rounds, freezes):
        expected = {x["steamid"]: int(x["current_equip_value"]) for x in inventory
                    if x["tick"] == freeze["tick"] and x["team_num"] in ("2", "3")}
        observed = {x["fields"]["steamid"]: x["fields"]["equipment_value"]
                    for x in match.item_events if x["event"] == "round_buy"
                    and x["round"] == rd.num and x["tick"] == rd.freeze_end_tick}
        assert len(expected) == 10 and observed == expected, rd.num
