"""Stage A regression tests: one per known defect (D1-D8) + D9 (README/code contradiction about confidence).
They use only public APIs so they can be run against the OLD code to reproduce the defect (see README / report)."""
import pytest
from conftest import frames, kill, make, tick
from fastapi.testclient import TestClient

from vodcoach.engine import analyze
from vodcoach.models import Level, Role
from vodcoach.schema import build_match
from vodcoach.server import create_app
from vodcoach.stats import prob_rate_below
from vodcoach.store import Store


def keys(res):
    return {f.key for f in res.findings}


def byk(res, k):
    return next(f for f in res.findings if f.key == k)


def world(rnd, sec, vic, side):
    return {"tick": tick(rnd, sec), "attacker_steamid": vic, "victim_steamid": vic, "attacker_side": side,
            "victim_side": side, "weapon": "world", "headshot": False}


def awp_like():
    kills, winners, shots = [], {}, []
    for r in range(1, 4):
        kills.append(kill(r, 10, "1", "6", weapon="weapon_awp")); winners[r] = "T"
    for r in range(4, 13):
        kills.append(kill(r, 7, "6", "1", side_att="CT", weapon="ak47")); winners[r] = "CT"
    for r in range(1, 13):
        shots.append({"tick": tick(r, 3), "steamid": 1, "weapon": "weapon_awp"})
    return make(12, kills, winners, buys={(5, "T"): "eco", (4, "T"): "full"}, shots=shots)


# D1 ---------------------------------------------------------------------------------------------
def test_d1_world_suicide_does_not_hide_first_real_duel():
    m = make(1, [world(1, 3, "6", "CT"), kill(1, 10, "1", "7")], {1: "T"})
    res = analyze(m, "1", Role.RIFLER, team=True)
    assert byk(res, "opening_duels_stat:T").metrics == {"attempts": 1, "wins": 1}
    assert byk(res, "team_opening:T").metrics == {"won": 1, "total": 1}


# D2 ---------------------------------------------------------------------------------------------
def test_d2_world_death_and_teamkill_are_not_untraded_deaths():
    suicide = {"tick": tick(1, 10), "attacker_steamid": "1", "victim_steamid": "1", "attacker_side": "T",
               "victim_side": "T", "weapon": "world", "headshot": False}
    teamkill = {"tick": tick(2, 10), "attacker_steamid": "2", "victim_steamid": "1", "attacker_side": "T",
                "victim_side": "T", "weapon": "ak47", "headshot": False}
    res = analyze(make(2, [suicide, teamkill], {1: "CT", 2: "CT"}), "1", Role.RIFLER)
    assert "untraded_deaths_stat:T" not in keys(res)


# D3 ---------------------------------------------------------------------------------------------
def test_d3_missing_weapon_column_means_insufficient_data():
    fr = frames(3, [kill(r, 10, "1", "6", weapon="awp") for r in (1, 2, 3)], {1: "T", 2: "T", 3: "T"})
    for k in fr["kills_df"]:
        k.pop("weapon")
    m = build_match(match_id="x", map_name="t", tick_rate=64, **fr)
    res = analyze(m, "1", Role.AWPER)
    assert "awp_insufficient_data" in keys(res) and "awp_no_data" not in keys(res)
    assert "не найдено" not in " ".join(f.summary for f in res.findings if f.category == "awp")


# D4 ---------------------------------------------------------------------------------------------
def test_d4_unknown_freeze_end_gives_no_time():
    fr = frames(1, [kill(1, 30, "1", "6")], {1: "T"})
    fr["rounds_df"][0]["freeze_end_tick"] = None
    m = build_match(match_id="x", map_name="t", tick_rate=64, **fr)
    res = analyze(m, "1", Role.RIFLER)
    assert any("freeze_end" in w for w in res.warnings)
    assert byk(res, "opening_duels_stat:T").evidence[0].time_in_round is None
    assert res.rounds[0]["kills"][0]["time"] == "?"


# D5 ---------------------------------------------------------------------------------------------
def test_d5_post_round_and_out_of_round_kills_are_kept_and_reported():
    post = {"tick": 9200, "attacker_steamid": "7", "victim_steamid": "1", "attacker_side": "CT",
            "victim_side": "T", "weapon": "m4a1", "headshot": False}            # after round 1 end_tick, before official end
    gap = {"tick": 9700, "attacker_steamid": "7", "victim_steamid": "2", "attacker_side": "CT",
           "victim_side": "T", "weapon": "m4a1", "headshot": False}             # after official end, before round 2 starts
    fr = frames(2, [kill(1, 10, "1", "6"), post, gap, kill(2, 10, "1", "6")], {1: "T", 2: "T"})
    fr["rounds_df"][0]["official_end_tick"] = 9400
    m = build_match(match_id="x", map_name="t", tick_rate=64, **fr)
    assert len(m.kills) + len(m.post_round_kills) + len(m.unassigned_kills) == 4      # nothing silently lost
    assert [k.round for k in m.post_round_kills] == [1] and len(m.unassigned_kills) == 1
    assert any("после конца раунда" in w for w in m.warnings)
    res = analyze(m, "1", Role.RIFLER)
    assert "untraded_deaths_stat:T" not in keys(res)              # post-round death is not an in-round death
    assert len(res.rounds[0]["post_round_kills"]) == 1


# D6 ---------------------------------------------------------------------------------------------
def test_d6_awp_texts_do_not_claim_death_with_awp_and_confidence_is_computed():
    res = analyze(awp_like(), "1", Role.AWPER)
    text = " ".join(f.title + f.summary + " ".join(e.text for e in f.evidence) for f in res.findings if f.category == "awp")
    assert "с AWP на руках" not in text and "умирал с AWP" not in text
    f = byk(res, "awp_opening_deaths")
    assert f.level == Level.CONCLUSION and f.confidence == pytest.approx(prob_rate_below(3, 12, 0.5), abs=1e-3)


# D7 ---------------------------------------------------------------------------------------------
def test_d7_overtime_side_from_teammates_and_unknown_is_reported():
    ks = [kill(1, 5, "1", "6"),                       # round 1: P1 is T
          kill(13, 5, "7", "1", side_att="T"),        # round 13: P1 is CT (halftime swap)
          kill(25, 5, "2", "6", side_att="CT"),       # round 25 (OT): teammate 2 is CT -> P1 is CT
          kill(26, 5, "1", "6")]                      # round 26: P1 is T; round 27: no kills at all
    m = make(27, ks, {r: "T" for r in range(1, 28)})
    res = analyze(m, "1", Role.RIFLER, team=True)
    side = {x["round"]: x["player_side"] for x in res.rounds}
    assert side[25] == "CT" and side[26] == "T" and side[27] is None
    assert any("27" in w and "неизвест" in w for w in res.warnings)


# D8 ---------------------------------------------------------------------------------------------
def test_d8_browse_api_lists_demos_and_dirs(tmp_path):
    d = tmp_path / "demos"; d.mkdir()
    (d / "sub").mkdir()
    (d / "a.dem").write_bytes(b"x"); (d / "b.dem.zst").write_bytes(b"x"); (d / "c.txt").write_text("x")
    c = TestClient(create_app(Store(tmp_path / "s.sqlite"), loader=lambda p: None))
    r = c.get("/api/browse", params={"path": str(d)}).json()
    assert {e["name"]: e["type"] for e in r["entries"]} == {"sub": "dir", "a.dem": "file", "b.dem.zst": "file"}
    assert r["entries"][0]["type"] == "dir" and r["parent"] == str(tmp_path)      # folders first, parent link present
    assert c.get("/api/browse", params={"path": str(d / "a.dem")}).json()["path"] == str(d)   # a file path -> its folder
    assert c.get("/api/browse", params={"path": str(d / "nope")}).status_code == 404
    assert "entries" in c.get("/api/browse").json()


# D9 (README said conclusions use posterior probabilities; hypotheses carried made-up numbers) ------
def test_d9_hypotheses_have_no_fake_probability_and_conclusions_have_computed_one():
    for m in (awp_like(),):
        for role in (Role.AWPER, Role.RIFLER):
            for f in analyze(m, "1", role, team=True).findings:
                if f.level == Level.HYPOTHESIS:
                    assert f.confidence is None, f.key
                if f.level == Level.CONCLUSION:
                    assert f.confidence is not None and 0.5 < f.confidence <= 1.0, f.key
