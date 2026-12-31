"""Small offline regression scorecard. Run python -m pytest -qs tests/test_coach_scorecard.py."""
import json
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path

import pytest

from vodcoach import coach_evidence as coach
from vodcoach import llm

UI = Path(__file__).resolve().parents[1] / "tools/uitest"
CLAIMS = ("Ты видел соперника", "Ты хотел остаться", "Из-за этого проигран раунд")


def synthetic_report():
    # Two different victims on the same tick. No assumption about their order.
    return {
        "match_id": "synthetic", "steamid": "1", "analysis_version": 5, "tick_rate": 10,
        "personal_stats": {}, "players": {str(i): {"name": f"P{i}"} for i in range(1, 5)},
        "rounds": [{"round": 1, "start_tick": 50, "freeze_end_tick": 100, "end_tick": 250,
                    "player_side": "CT", "winner_side": "T", "won": False, "score": [0, 1]}],
        "kills": [{"round": 1, "tick": tick, "attacker": a, "victim": v, "is_duel": True}
                  for tick, a, v in [(140, "1", "2"), (140, "1", "3"), (180, "4", "1")]],
        "map_snapshots": [{"round": 1, "tick": tick, "steamid": sid, "health": hp}
                          for tick, sid, hp in [(139, "1", 90), (141, "1", 65), (139, "2", 100),
                                                (179, "1", 38), (181, "1", 0)]],
    }


@pytest.fixture
def fixed_selection(monkeypatch):
    raw = synthetic_report()
    # Check the normal selection and rendering path with hostile prose in a fixed response.
    evidence, coverage = coach.selection(raw)
    answer = {"text": ". ".join(CLAIMS), "priorities": ["cover", "angle", "angle"], "references": [2, 1, 0]}
    monkeypatch.setattr(llm, "_cloud_text", lambda *_: json.dumps(answer))
    reply = llm.run_demo(({}, {"coverage": coverage}, evidence), "", "", "", "fixture")
    return answer, reply


def test_source_and_fixed_selection(fixed_selection):
    answer, reply = fixed_selection
    raw = synthetic_report()
    evidence = coach.events(raw)
    assert all(claim not in reply["text"] for claim in CLAIMS)
    assert "неизвестны" in reply["text"]
    assert all(e["visibility"] == e["geometry"] == "unknown" for e in reply["episodes"])
    assert [(e["index"], e["tick"], e["action"]) for e in reply["episodes"]] == [
        (2, 180, "death"), (1, 140, "kill"), (0, 140, "kill")]
    for refs in ([0, 0, 1], [0, 1, 3]):
        with pytest.raises(llm.InvalidReview):
            llm.validated_review(json.dumps({**answer, "references": refs}), len(evidence))
    # Missing phase and clock cannot establish a live event. Conflicts invalidate only that death.
    del raw["rounds"][0]["freeze_end_tick"]
    assert not coach.events(raw)
    raw = synthetic_report()
    raw["timeline"] = {"status": "partial"}
    raw["kills"].append({**raw["kills"][0], "attacker": "4"})
    plan = coach.desktop_report(raw)["local_coach"]
    assert plan["partial"] and plan["uncertain_rounds"] == [1]
    assert plan["duel_indices"] == [1, 2]
    print("Fixed selection 3/3 | invalid refs rejected 2/2 | withheld claims 3/3 | sparse/conflict 2/2")


def rubric(question, drill, action):
    """Explicit indicators for the two Russian HP templates only, not a semantic grader."""
    kill = action == "kill"
    event = "фраг" if kill else "гибел"
    q, d = question.lower(), drill.lower()
    question_checks = (
        "hp" in q and ("уменьш" in q if kill else "меньше 100" in q),
        q.endswith("?") and "кадр" in q and ("до и после" in q if kill else "перед" in q),
        event in q,
    )
    drill_checks = (
        "hp" in d and ("обеими отметками" in d if kill else "до события" in d),
        bool(re.search(r"до (?:пяти|5)\b", d)) and "число «да» из проверенных" in d and "пропуски" in d,
        event in d,
    )
    return question_checks, drill_checks


def test_card_scorecard(fixed_selection):
    if not shutil.which("node") or not (UI / "node_modules/jsdom").exists():
        pytest.skip("Desktop scorecard needs Node 24 and the project's jsdom")
    report = coach.desktop_report(synthetic_report())
    # A response envelope can be checked independently of each event.
    reply = {**fixed_selection[1], "match_id": "synthetic", "steamid": "1"}
    death = reply["episodes"][0]
    invalid = [{"match_id": "other"}, {"steamid": "2"}] + [
        {"episodes": [{**death, **patch}]} for patch in (
            {"round": 2}, {"source": "shots"}, {"index": 1}, {"tick": 179},
            {"player": "4"}, {"action": "kill"})]
    result = subprocess.run(
        ["node", str(UI / "coach-scorecard.mjs")], check=True, timeout=45, capture_output=True,
        input=json.dumps({"report": report, "reply": reply, "invalid": invalid}), encoding="utf-8")
    ui = json.loads(result.stdout)
    assert ui["rejected"] == [True] * 8
    assert all(claim not in ui["fixed"]["text"] for claim in CLAIMS)
    assert ui["fixed"]["state"] == "AI · выбор эпизодов"
    assert len(ui["missing"]["cards"]) == 3
    assert all(c["facts"][2] == "До — → после —" for c in ui["missing"]["cards"])
    expected = {
        "kill": ["R1 · Фраг · тик 140", "+00:04 · CT · поражение · счёт после раунда 0:1",
                 "До 90 HP (тик 139) → после 65 HP (тик 141)"],
        "death": ["R1 · Гибель · тик 180", "+00:08 · CT · поражение · счёт после раунда 0:1",
                  "До 38 HP (тик 179) → после 0 HP (тик 181)"],
    }
    pairs = {}
    for source in (ui["local"], ui["fixed"]["cards"]):
        assert Counter(c["subject"] for c in source) == Counter([
            "Твой фраг · — · соперник P2", "Твой фраг · — · соперник P3",
            "Фраг соперника · — · соперник P4"])
        for card in source:
            action = "death" if "P4" in card["subject"] else "kill"
            assert card["facts"] == expected[action]
            tick = 180 if action == "death" else 140
            assert card["links"] == [f"{mode} · R1 · тик {tick}" for mode in ("2D", "3D")]
            assert card["assessment"] == "Не оценено"
            pair = card["question"], card["drill"]
            assert all(all(axis) for axis in rubric(*pair, action))
            if action in pairs:
                assert pairs[action] == pair
            pairs[action] = pair
    # A number alone isn't a denominator. A measurable task for another event also fails.
    q, d = pairs["kill"]
    controls = [
        ("Что можно улучшить?", d, (False, True)),
        (q, "Пересмотри 5 фрагов и играй лучше.", (True, False)),
        (q, "Проверь до пяти фрагов с обеими отметками HP.", (True, False)),
        (*pairs["death"], (False, False)),
    ]
    for question, drill, wanted in controls:
        assert tuple(map(all, rubric(question, drill, "kill"))) == wanted
    print("Desktop facts 6/6 (3 events x 2 paths) | rejected 8/8 | missing HP 3/3")
    print("HP templates: question 2/2 | drill 2/2 | contrast controls 4/4")
    print("Regression only | Holdout Unset | Expert/blind review Unset")
