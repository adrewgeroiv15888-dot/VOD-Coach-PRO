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
        "map_snapshots": [
            {"round": 1, "tick": tick, "steamid": sid, "health": hp, "is_alive": hp > 0,
             "side": "CT" if sid == "1" else "T", "x": x, "y": 0}
            for tick, sid, hp, x in [
                (130, "1", 95, 0), (139, "1", 90, 40), (141, "1", 65, 40),
                (179, "1", 38, 120), (181, "1", 0, 120),
                (130, "2", 100, 80), (139, "2", 100, 85),
                (130, "3", 100, 60), (139, "3", 100, 130),
                (141, "4", 100, 190), (179, "4", 100, 210),
            ]
        ],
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
    """Explicit controls for the synthetic distance and displacement comparisons."""
    kill = action == "kill"
    event = "фраг" if kill else "гибел"
    q, d = question.lower(), drill.lower()
    question_checks = (
        "ближе друг к другу" in q if kill else "сместилась дальше" in q,
        q.endswith("?") and "между а и б" in q and "соперник" in q,
        event in q,
    )
    drill_checks = (
        "расстояния между центрами" in d if kill else "смещения по прямой" in d,
        bool(re.search(r"до (?:пяти|5)\b", d)) and "число «да» из проверенных" in d and "пропуски" in d,
        ("фрагов" if kill else "гибелей") in d,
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
            a, b = (141, 179) if action == "death" else (130, 139)
            assert card["stops"] == [f"2D · R1 · пауза А · тик {a}", f"2D · R1 · пауза Б · тик {b}"]
            assert not any(token in card["question"] for token in ("выиграла", "30 секунд", "100 HP"))
            assert not card["disabled"]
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
    print("Replay comparisons: question 2/2 | drill 2/2 | contrast controls 4/4")
    print("Regression only | Holdout Unset | Expert/blind review Unset")


def test_prescored_signal_and_diversity(monkeypatch):
    # Target: the confirmed smoke event, utility check. IDs below are sample offsets.
    raw = synthetic_report()
    raw["rounds"] = [{**raw["rounds"][0], "round": n, "start_tick": n * 200,
                      "freeze_end_tick": n * 200 + 20, "end_tick": n * 200 + 190}
                     for n in range(1, 6)]
    raw["kills"] = [
        {**raw["kills"][2 if n == 2 else 0], "round": n, "tick": n * 200 + 60,
         "thrusmoke": n == 1, "attackerblind": n == 3}
        for n in range(1, 6)
    ]
    # Source order is deliberately different from sample order.
    raw["kills"].reverse()
    evidence, coverage = coach.selection(raw)
    local = coach.fallback(raw, "")
    assert local["references"] == [0, 1, 2]
    assert [e["index"] for e in local["episodes"]] == [4, 3, 2]
    assert len({e["round"] for e in local["episodes"]}) == 3
    assert {e["action"] for e in local["episodes"]} == {"kill", "death"}

    def grade(result):
        lines = [line for line in result["text"].splitlines() if line.startswith("Проверка · ")]
        assert len(lines) == len(result["episodes"])
        targets = [line for line, event in zip(lines, result["episodes"]) if event["index"] == 4]
        return bool(targets), any(line == "Проверка · " + coach.CHECKS["utility"] for line in targets)

    assert grade(local) == (True, True)
    # A legal code can still be irrelevant. This score is specific to the stated question.
    for ref, code, score in [(0, "utility", (True, True)), (4, "utility", (False, False)),
                             (0, "angle", (True, False))]:
        answer = {"text": "review", "references": [ref], "priorities": [code]}
        monkeypatch.setattr(llm, "_cloud_text", lambda *_, value=answer: json.dumps(value))
        result = llm.run_demo(({}, {"coverage": coverage}, evidence), "", "", "", "fixture")
        assert grade(result) == score
    print("Smoke target + relevant code: local 1/1 | fixed controls 3/3")


def test_context_and_missing_evidence(fixed_selection):
    if not shutil.which("node") or not (UI / "node_modules/jsdom").exists():
        pytest.skip("Desktop scorecard needs Node 24 and the project's jsdom")
    raw = synthetic_report()
    raw["kills"][0]["thrusmoke"] = True
    raw["kills"][1]["attackerblind"] = True
    raw["kills"][2]["attackerblind"] = True  # opponent, not the reviewed player
    raw["smoke_effects"] = [{"round": 1, "tick": 120, "estimated_end": 160, "radius": 20, "center": [0, 0, 0]}]
    first, last = raw["map_snapshots"][:2]
    first["flash_active"], last["flash_active"] = False, True
    reply = {**fixed_selection[1], "match_id": "synthetic", "steamid": "1"}
    reply["episodes"][0].update(through_smoke=True, flash=True)

    def render():
        data = {"report": coach.desktop_report(raw), "reply": reply, "invalid": []}
        result = subprocess.run(["node", str(UI / "coach-scorecard.mjs")], check=True, timeout=45,
                                capture_output=True, input=json.dumps(data), encoding="utf-8")
        return json.loads(result.stdout)

    def unavailable(cards):
        assert cards
        for c in cards:
            assert "Недостаточно данных" in c["question"] and c["disabled"] and not c["drill"]
            assert len(c["links"]) == 2 and not c["stops"]

    out = render()
    unavailable(out["missing"]["cards"])
    for cards in (out["local"], out["fixed"]["cards"]):
        assert len(cards) == 3
        for c in cards:
            q, d = c["question"], c["drill"]
            assert "до пяти" in d and "число «да» из проверенных" in d and "Пропуски" in d
            assert q.endswith("?") and not c["disabled"] and len(c["stops"]) == 2
            assert not any(word in q+d for word in ("видел", "помешал", "из-за", "выиграла", "хотел"))
            if "P2" in c["subject"]:
                assert "через дым" in c["subject"] and "пунктирных кругов дыма" in q
                assert "0–2" in d and "приблизительные" in d and "ослепления" not in q
            elif "P3" in c["subject"]:
                assert "в ослеплении" in c["subject"] and "без отметки ослепления" in q
                assert "с ней" in q and "расстояния" in d and "дым" not in q
            else:
                assert "P4" in c["subject"] and "дым" not in q+c["subject"] and "ослеп" not in q+c["subject"]
                assert all(map(all, rubric(q, d, "death")))

    # Only the hidden first position changes. A inside and B outside becomes
    # both outside. All visible facts, tasks and links must remain identical.
    assert abs(first["x"]) < 20 < abs(last["x"])
    first["x"] = -50
    assert abs(first["x"]) > 20
    changed = render()
    assert changed["local"] == out["local"] and changed["fixed"]["cards"] == out["fixed"]["cards"]

    # Flags alone do not establish two smoke circles or flash sample states.
    raw["smoke_effects"][0]["round"] = 2
    last.pop("flash_active")
    raw["kills"][2]["thrusmoke"] = "true"
    raw["map_snapshots"] = [p for p in raw["map_snapshots"] if p["steamid"] != "4"]
    for c in render()["local"]:
        assert "пунктирных" not in c["question"] and "без отметки" not in c["question"]
        if "P4" in c["subject"]:
            assert "дым" not in c["question"] and "меньше HP" in c["question"]
        else:
            assert "ближе друг к другу" in c["question"]

    # A duplicate, missing, stale, wrong-side or dead first frame may not
    # silently select a different tick. The event and its two links survive.
    raw["map_snapshots"].append(dict(first))
    raw["map_snapshots"][2]["side"] = "T"
    unavailable(render()["local"])
    raw["map_snapshots"].pop()
    first["tick"] = 125
    raw["map_snapshots"][2].update(side="CT", is_alive=False)
    unavailable(render()["local"])
    raw["map_snapshots"] = synthetic_report()["map_snapshots"]
    raw["rounds"][0]["time_known"] = False
    for k in raw["kills"]:
        k["phase"] = "round"
    unavailable(render()["local"])
    print("Smoke, flash, opposite answer with identical card, unsupported comparisons | local + fixed")


def test_selection_uses_context_and_typical_timing_without_round_position():
    raw = synthetic_report()
    raw["rounds"] = [{**raw["rounds"][0], "round": n, "start_tick": n*200,
                      "freeze_end_tick": n*200+20, "end_tick": n*200+190} for n in range(1, 6)]
    raw["kills"] = [{**raw["kills"][0], "round": n, "tick": n*200+20+delta}
                    for n, delta in enumerate([30, 50, 90, 70, 80], 1)]
    assert coach.fallback(raw, "")["episodes"][0]["round"] == 4
    # A distinct previous personal frag supplies the earlier frame anchor.
    # A different victim on the same tick does not.
    raw["kills"].append({**raw["kills"][0], "victim": "3"})
    assert coach.fallback(raw, "")["episodes"][0]["round"] == 4
    raw["kills"][-1]["tick"] -= 15
    assert coach.fallback(raw, "")["episodes"][0]["tick"] == 250
    raw["kills"][-1]["tick"] = 219  # before end of freeze
    assert coach.fallback(raw, "")["episodes"][0]["round"] == 4
