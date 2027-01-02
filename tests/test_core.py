import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from conftest import CT_TEAM, T_TEAM, kill, make, tick

from vodcoach import llm, parser
from vodcoach.analyzers.context import player_side_by_round, round_timeline
from vodcoach.engine import analyze
from vodcoach.analyzers.personal import _derived_clutch_wins
from vodcoach.models import Level, Role
from vodcoach.recurring import recurring_patterns
from fixture_schema import SchemaError, norm_side, resolve
from vodcoach.stats import prob_a_greater_b, prob_rate_below
from vodcoach.store import Store
from vodcoach.sync import export_bundle, import_bundle
from vodcoach.training import build_plan


# ---------- stats ----------
def test_prob_rate_below_symmetry_and_extremes():
    assert prob_rate_below(1, 2, 0.5) == pytest.approx(0.5)      # Beta(2,2) is symmetric
    assert prob_rate_below(2, 10, 0.5) > 0.95                      # 2/10 is clearly below 50%
    assert prob_rate_below(9, 10, 0.5) < 0.05
    assert prob_rate_below(0, 0, 0.5) == 0.5


def test_prob_a_greater_b_deterministic():
    a = prob_a_greater_b(8, 10, 2, 10)
    assert a > 0.95 and a == prob_a_greater_b(8, 10, 2, 10)


# ---------- schema / parser ----------
def test_schema_missing_columns_fails_loudly():
    with pytest.raises(SchemaError) as e:
        resolve("kills", ["tick", "foo"])
    assert "attacker_steamid" in str(e.value) and "foo" in str(e.value)


def test_side_normalisation():
    assert norm_side(2) == "T" and norm_side("ct") == "CT" and norm_side("spec") is None and norm_side(None) is None


def test_parser_rejects_garbage_with_go_parser(tmp_path):
    f = tmp_path / "bad.dem"
    f.write_bytes(b"definitely not a demo" * 50)
    with pytest.raises(parser.DemoParseError) as e:
        parser.load_demo(f)
    assert "демк" in str(e.value).lower()


def test_parser_gz_roundtrip_and_errors(tmp_path):
    import gzip
    from vodcoach.go_parser import GoParserError, _prepare_demo_file

    raw = tmp_path / "x.dem.gz"
    with gzip.open(raw, "wb") as stream:
        stream.write(b"payload")
    out = _prepare_demo_file(raw, tmp_path / "unpacked.dem")
    assert out.read_bytes() == b"payload" and out.suffix == ".dem"
    with pytest.raises(GoParserError, match="Поддерживаются"):
        _prepare_demo_file(tmp_path / "a.txt", tmp_path / "unpacked.dem")


# ---------- scenario builders ----------
def weak_opening_match():
    """P1 (T) loses first duel in rounds 1-8 (untraded), wins in 9-10, others open in 11-12."""
    kills, winners = [], {}
    for r in range(1, 9):
        kills.append(kill(r, 5, "6", "1", side_att="CT", weapon="m4a1"))
        winners[r] = "CT"
    for r in (9, 10):
        kills.append(kill(r, 6, "1", "6")); winners[r] = "T"
    for r in (11, 12):
        kills.append(kill(r, 6, "2", "7")); winners[r] = "T"
    return make(12, kills, winners)


# ---------- context ----------
def test_trade_detection_and_alive_counts():
    kills = [kill(1, 10, "6", "1", side_att="CT"),     # P1 dies
             kill(1, 12, "2", "6"),                     # teammate avenges within 5.25s
             kill(1, 30, "7", "3", side_att="CT")]      # later untraded death
    m = make(1, kills, {1: "T"})
    tl = round_timeline(m, 1)
    assert tl[0].traded and not tl[2].traded
    assert (tl[0].t_before, tl[0].ct_before) == (5, 5)
    assert (tl[2].t_before, tl[2].ct_before) == (4, 4)
    assert tl[0].teammates_alive_before == 4


def test_last_player_death_is_not_tradeable():
    kills = [kill(1, 5 + i, "6", s, side_att="CT") for i, s in enumerate(T_TEAM)]
    m = make(1, kills, {1: "CT"})
    assert round_timeline(m, 1)[-1].tradeable is False


@pytest.mark.parametrize("named_team", [False, True])
def test_side_evidence_is_computed_once_per_analysis(monkeypatch, named_team):
    from unittest.mock import Mock

    from vodcoach.analyzers import context

    match = make(1, [], {1: "T"})
    for sid, player in match.players.items():
        player["team"] = ("A" if sid in T_TEAM else "B") if named_team else ""
        player.pop("match_team", None)
    match.map_snapshots = [{"steamid": "6", "round": 1, "side": "CT", "tick": tick(1, 1)}]
    observed = Mock(wraps=context._observations)
    monkeypatch.setattr(context, "_observations", observed)

    first = analyze(match, "1", Role.AWPER, team=True)
    other = analyze(match, "6", Role.AWPER, team=True)
    match.map_snapshots.append({"steamid": "1", "round": 1, "side": "T", "tick": tick(1, 1)})
    fresh = analyze(match, "1", Role.AWPER, team=True)

    # Without team names, each other player needs their own evidence for the roster.
    assert observed.call_count == 3 * (1 if named_team else len(match.players))
    assert first.unknown_side_rounds == [1] and first.rounds[0]["won"] is None
    assert other.steamid == "6" and other.rounds[0]["won"] is False
    assert fresh.steamid == "1" and fresh.rounds[0]["won"] is True
    assert not fresh.unknown_side_rounds


def test_side_inference_uses_observations_not_halftime_assumption():
    kills = [kill(1, 5, "1", "6"), kill(13, 5, "7", "1", side_att="T")]
    m = make(24, kills, {r: "T" for r in range(1, 25)})
    s = player_side_by_round(m, "1")
    assert s == {1: "T", 13: "CT"}   # rounds without any kill stay unknown (no half-time guess)


# ---------- duels ----------
def test_weak_opening_duels_conclusion_with_evidence():
    res = analyze(weak_opening_match(), "1", Role.RIFLER)
    weak = [f for f in res.findings if f.key == "opening_duels_weak:T"]
    assert len(weak) == 1
    f = weak[0]
    assert f.level == Level.CONCLUSION and f.confidence > 0.9 and f.alternatives
    assert f.metrics == {"attempts": 10, "wins": 2}
    assert {e.round for e in f.evidence} == set(range(1, 11))
    stat = next(x for x in res.findings if x.key == "opening_duels_stat:T")
    assert stat.level == Level.FACT and "10" in stat.summary


def test_balanced_opening_duels_no_issue():
    kills, winners = [], {}
    for r in range(1, 13):
        kills.append(kill(r, 6, "1", "6") if r % 2 else kill(r, 6, "6", "1", side_att="CT"))
        winners[r] = "T"
    res = analyze(make(12, kills, winners), "1", Role.RIFLER)
    assert not any(f.key.startswith("opening_duels_weak") for f in res.findings)


def test_untraded_deaths_conclusion_vs_teammates():
    kills, winners = [], {}
    for r in range(1, 11):  # P1 dies untraded; his teammate's deaths get traded
        kills += [kill(r, 8, "6", "1", side_att="CT"),
                  kill(r, 20, "6", "2", side_att="CT"), kill(r, 22, "3", "6")]
        winners[r] = "T"
    res = analyze(make(10, kills, winners), "1", Role.RIFLER)
    f = next(x for x in res.findings if x.key == "untraded_deaths_high:T")
    assert f.level == Level.CONCLUSION and f.metrics["untraded"] == 10


# ---------- AWP ----------
def awp_match():
    kills, winners, shots = [], {}, []
    for r in range(1, 4):
        kills.append(kill(r, 10, "1", "6", weapon="weapon_awp")); winners[r] = "T"
    for r in range(4, 13):
        kills.append(kill(r, 7, "6", "1", side_att="CT", weapon="ak47")); winners[r] = "CT"
    for r in range(1, 13):
        shots.append({"tick": tick(r, 3), "steamid": 1, "weapon": "weapon_awp"})
    buys = {(5, "T"): "eco", (4, "T"): "full"}
    return make(12, kills, winners, buys=buys, shots=shots)


def test_awp_auto_role_and_findings():
    m = awp_match()
    res = analyze(m, "1", Role.AUTO)
    assert res.role_used == "awper"
    summ = next(f for f in res.findings if f.key == "awp_summary")
    assert summ.metrics["awp_kills"] == 3 and summ.metrics["opening_deaths"] == 9
    assert any(f.key == "awp_opening_deaths" and f.level == Level.CONCLUSION for f in res.findings)
    chain = next(f for f in res.findings if f.key == "awp_loss_economy")
    assert chain.level == Level.HYPOTHESIS and chain.confidence is None
    assert next(f for f in res.findings if f.key == "awp_shots_per_kill").metrics["shots"] == 12


def test_role_switch_rifler_has_no_awp_findings():
    res = analyze(awp_match(), "1", Role.RIFLER)
    assert res.role_used == "rifler" and not any(f.category == "awp" for f in res.findings)


def test_non_awper_detected_as_rifler():
    assert analyze(weak_opening_match(), "1", Role.AUTO).role_used == "rifler"


# ---------- team toggle ----------
def team_match():
    kills, winners = [], {}
    # round 2: T up 5v3 (two kills fast) and still lose; round 3: T full vs CT eco, lost
    kills += [kill(2, 10, "1", "6"), kill(2, 12, "2", "7"), kill(2, 40, "8", "3", side_att="CT"), kill(2, 41, "9", "4", side_att="CT"),
              kill(2, 42, "10", "5", side_att="CT"), kill(2, 43, "8", "2", side_att="CT"), kill(2, 44, "9", "1", side_att="CT")]
    winners = {1: "T", 2: "CT", 3: "CT"}
    kills += [kill(3, 10, "6", "1", side_att="CT")]
    return make(3, kills, winners, buys={(3, "T"): "full", (3, "CT"): "eco"})


def test_derived_clutch_win_requires_last_survivor_and_round_win():
    kills = [
        kill(1, 5, "6", "2", side_att="CT"),
        kill(1, 6, "7", "3", side_att="CT"),
        kill(1, 7, "8", "4", side_att="CT"),
        kill(1, 8, "9", "5", side_att="CT"),
        kill(1, 10, "1", "6", side_att="T"),
        kill(1, 12, "1", "7", side_att="T"),
        kill(1, 14, "1", "8", side_att="T"),
        kill(1, 16, "1", "9", side_att="T"),
        kill(1, 18, "1", "10", side_att="T"),
    ]
    match = make(1, kills, {1: "T"})
    assert _derived_clutch_wins(match, "1") == 1
    assert _derived_clutch_wins(match, "2") == 0


def test_team_analysis_toggle():
    m = team_match()
    off = analyze(m, "1", Role.RIFLER, team=False)
    on = analyze(m, "1", Role.RIFLER, team=True)
    assert not any(f.category == "team" for f in off.findings)
    keys = {f.key for f in on.findings}
    assert {"team_anti_eco", "team_man_advantage", "team_buy_winrate"} <= keys
    adv = next(f for f in on.findings if f.key == "team_man_advantage")
    assert adv.level == Level.HYPOTHESIS and adv.evidence[0].round == 2
    assert next(f for f in on.findings if f.key == "team_anti_eco").evidence[0].round == 3


def test_round_review_flags():
    res = analyze(team_match(), "1", Role.RIFLER)
    r2 = next(r for r in res.rounds if r["round"] == 2)
    assert r2["won"] is False and r2["own_buy"] == "full" and len(r2["kills"]) == 7


def test_unknown_player_rejected():
    with pytest.raises(ValueError):
        analyze(weak_opening_match(), "999")


# ---------- store / recurring / plan / sync ----------
def _save_n(store, n, steam="1"):
    for i in range(n):
        m = weak_opening_match(); m.match_id = f"match{i}"
        store.save(analyze(m, steam, Role.RIFLER).to_dict(), f"m{i}.dem")


def test_recurring_requires_multiple_matches(tmp_path):
    s = Store(tmp_path / "a.sqlite"); _save_n(s, 1)
    assert recurring_patterns(s, "1")["patterns"] == []
    _save_n(s, 3)
    rec = recurring_patterns(s, "1")
    p = next(x for x in rec["patterns"] if x["key"] == "opening_duels_weak:T")
    assert p["matches_with_issue"] == 3 and p["level"] == "conclusion"


def test_two_matches_is_only_hypothesis(tmp_path):
    s = Store(tmp_path / "b.sqlite"); _save_n(s, 2)
    p = recurring_patterns(s, "1")["patterns"][0]
    assert p["level"] == "hypothesis"


def test_plan_from_recurring_and_empty(tmp_path):
    s = Store(tmp_path / "c.sqlite")
    assert build_plan(recurring_patterns(s, "1"))["empty_reason"]
    _save_n(s, 3)
    plan = build_plan(recurring_patterns(s, "1"))
    assert plan["items"][0]["source_pattern"] == "opening_duels_weak:T" and plan["items"][0]["drills"]
    assert all(not x["source_pattern"].startswith("team_") for x in plan["items"])
    assert any(x["source_pattern"] == "individual_baseline" for x in plan["items"])


def test_sync_roundtrip(tmp_path):
    a, b = Store(tmp_path / "a.sqlite"), Store(tmp_path / "b.sqlite"); _save_n(a, 2)
    n = export_bundle(a, tmp_path / "bundle.json")
    assert n == 2 and import_bundle(b, tmp_path / "bundle.json") == 2
    assert len(b.list_analyses()) == 2 and b.issue_findings("1")[0] == 2
    (tmp_path / "bad.json").write_text(json.dumps({"version": 99}))
    with pytest.raises(ValueError):
        import_bundle(b, tmp_path / "bad.json")


# ---------- Cloud AI (mocked transport; no real API key or network) ----------
def test_llm_explain_demo_sends_match_timeline_and_sanitized_positions(monkeypatch):
    seen = {"payloads": []}
    def fake_cloud(payload, api_key, model, timeout, provider="deepseek", ollama_url="http://127.0.0.1:11434"):
        seen["payloads"].append(payload)
        seen["api_key"] = api_key
        seen["model"] = model
        return "Полный разбор."
    monkeypatch.setattr(llm, "_cloud_text", fake_cloud)
    analysis = {
        "steamid": "76561198000000001", "map_name": "de_anubis", "player_name": "P1", "role_used": "rifler",
        "rounds": [{"round": 1, "player_side": "T", "won": True, "winner_side": "T",
                    "own_buy": "full", "own_equipment": 30000, "enemy_buy": "force", "enemy_equipment": 18000,
                    "kills": [{"tick": 100, "time": "0:20", "attacker": "P1", "victim": "Enemy",
                               "weapon": "ak47", "alive_before": "5T v 5CT"}], "flags": []}],
        "map_snapshots": [
            {"round": 1, "tick": 100, "steamid": "76561198000000001", "name": "P1", "side": "t",
             "x": 10, "y": 20, "yaw": 90, "health": 87, "active_weapon": "ak47"},
            {"round": 1, "tick": 100, "steamid": "2", "name": "Mate", "side": "t",
             "x": 12, "y": 22, "yaw": 0, "health": 100, "active_weapon": "m4a1"},
            {"round": 1, "tick": 100, "steamid": "3", "name": "Enemy", "side": "ct",
             "x": 14, "y": 24, "yaw": 180, "health": 55, "active_weapon": "awp"},
        ],
        "personal_stats": {"kills": 1, "deaths": 0, "kd": None, "headshots": 0, "hs_pct": 0,
            "opening": {"wins": 1, "attempts": 1}, "by_class": {}, "impact_score": 80,
            "role_profile": {"label": "Star"},
            "death_reviews": [{"round": 1, "killer": "Enemy",
                "position_context": {"nearest_teammate_distance": 100, "x": 10, "y": 20, "health": 87},
                "improvement": {"facts": ["Ближайший союзник находился примерно в 2,5 м"], "action": "Проверь тайминг."}}]},
    }
    analysis["kills"] = [
        {"round": 1, "tick": 100, "attacker": analysis["steamid"], "victim": "3", "thrusmoke": True},
        {"round": 1, "tick": 101, "attacker": "2", "victim": "3", "thrusmoke": True},
    ]
    out = llm.explain_demo(analysis, model="m", api_key="test-key")
    prompts = "\\n".join(item["prompt"] for item in seen["payloads"])
    assert all("не описывает траекторию пули" in item["system"] for item in seen["payloads"])
    assert '"through_smoke":true' in prompts and '"visibility":"unknown"' in prompts
    assert '"source":"kills"' in prompts and '"tick":101' not in prompts
    assert all("не опровергает событие" in item["system"] for item in seen["payloads"])
    assert out["text"] == "Полный разбор."
    assert out["coverage"]["rounds_reviewed"] == 1
    assert seen["api_key"] == "test-key" and seen["model"] == "m"
    assert "P1" in prompts and "Enemy" in prompts and "full" in prompts and "Star" in prompts
    assert "Ближайший союзник находился примерно" not in prompts
    assert "76561198000000001" not in prompts


def test_llm_explain_moment_uses_positive_decision_system_prompt(monkeypatch):
    seen = {}
    def fake_cloud(payload, api_key, model, timeout, provider="deepseek", ollama_url="http://127.0.0.1:11434"):
        seen["payload"] = payload
        return "Хорошая серия."
    monkeypatch.setattr(llm, "_cloud_text", fake_cloud)
    finding = {"title": "Серия из трёх фрагов", "level": "hypothesis", "summary": "Оцени решения",
               "metrics": {"kills": 3}, "alternatives": [],
               "evidence": [{"text": "Игрок сменил позицию между контактами", "round": 4}]}
    out = llm.explain_moment(finding, model="m", api_key="test-key")
    assert "не доказывает видимость" in seen["payload"]["system"]
    assert out["text"] == "Хорошая серия."
    assert "положительный игровой эпизод" in seen["payload"]["system"]
    assert "редкие" in seen["payload"]["system"] and "оптимальность" in seen["payload"]["system"]


def test_llm_explain_against_mock_cloud_transport(monkeypatch):
    seen = {}
    def fake_cloud(payload, api_key, model, timeout, provider="deepseek", ollama_url="http://127.0.0.1:11434"):
        seen["payload"] = payload
        return "Пересказ."
    monkeypatch.setattr(llm, "_cloud_text", fake_cloud)
    findings = analyze(weak_opening_match(), "1", Role.RIFLER).to_dict()["findings"]
    finding = next(x for x in findings if x["key"] == "opening_duels_weak:T")
    finding["position_context"] = {"nearest_teammate_distance": 120, "killer_distance": 640, "killer_position_sampled": True}
    out = llm.explain(finding, model="m", api_key="test-key")
    assert out["text"] == "Пересказ." and out["disclaimer"]
    assert "не описывает траекторию пули" in seen["payload"]["system"]
    assert "ТОЛЬКО" in seen["payload"]["prompt"]
    assert "killer_distance_m" in seen["payload"]["prompt"] and "не доказывают" in seen["payload"]["system"]


def test_openai_responses_transport_uses_responses_api(monkeypatch):
    captured = {}
    class FakeResponse:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self):
            return json.dumps({
                "output": [{
                    "type": "message",
                    "content": [{"type": "output_text", "text": "Проверь тайминг выхода."}],
                }]
            }).encode("utf-8")

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["headers"] = dict(request.header_items())
        captured["body"] = json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen)
    answer = llm._cloud_text(
        {"system": "Ты тренер.", "prompt": "Разбери эпизод."},
        api_key="test-secret",
        model="gpt-6-luna",
        timeout=30,
        provider="openai",
    )
    assert answer == "Проверь тайминг выхода."
    assert captured["url"] == "https://api.openai.com/v1/responses"
    assert captured["headers"]["Authorization"] == "Bearer test-secret"
    assert captured["body"]["model"] == "gpt-6-luna"
    assert captured["body"]["reasoning"]["effort"] == "low"
    assert captured["body"]["instructions"] == "Ты тренер."
    assert captured["body"]["input"] == "Разбери эпизод."



def test_settings_reject_unknown_ai_provider_and_clear_incompatible_key(tmp_path):
    from vodcoach.settings import Settings

    path = tmp_path / "settings.json"
    path.write_text(json.dumps({
        "ai_provider": "unsupported-provider",
        "ai_model": "unsupported-model",
        "ai_api_key": "provider-specific-secret",
        "role": "rifler",
    }), encoding="utf-8")
    settings = Settings(path)
    assert settings.get()["ai_provider"] == "deepseek"
    assert settings.get()["ai_model"] == "deepseek-flash"
    assert settings.get()["ai_api_key"] == ""
    assert settings.get()["role"] == "rifler"
    persisted = json.loads(path.read_text(encoding="utf-8"))
    assert persisted["ai_api_key"] == ""


def test_settings_protect_api_key_at_rest_on_windows(tmp_path):
    import os
    from vodcoach.settings import Settings

    path = tmp_path / "settings.json"
    settings = Settings(path)
    settings.update({"ai_api_key": "release-test-secret"})
    saved = json.loads(path.read_text(encoding="utf-8"))
    if os.name == "nt":
        assert saved["ai_api_key"].startswith("dpapi:v1:")
    else:
        assert saved["ai_api_key"] == "release-test-secret"
    assert Settings(path).get()["ai_api_key"] == "release-test-secret"



def test_legacy_ollama_model_is_migrated_to_ollama_setting(tmp_path):
    from vodcoach.settings import Settings

    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"ai_provider": "ollama", "ai_model": "qwen3:14b"}), encoding="utf-8")
    settings = Settings(path).get()
    assert settings["ai_provider"] == "ollama"
    assert settings["ollama_model"] == "qwen3:14b"
    assert settings["ai_model"] == "gpt-6.2-sol"


def test_ai_provider_uses_its_own_model_setting():
    from vodcoach.server import _configured_ai_model

    assert _configured_ai_model({"ai_provider": "openai", "ai_model": "gpt-6.2-sol",
                                 "ollama_model": "qwen3:14b"}) == "gpt-6.2-sol"
    assert _configured_ai_model({"ai_provider": "ollama", "ai_model": "gpt-6.2-sol",
                                 "ollama_model": "qwen3:14b"}) == "qwen3:14b"



def test_previous_default_cloud_model_moves_to_cost_efficient_sol(tmp_path):
    from vodcoach.settings import Settings

    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"ai_provider": "openai", "ai_model": "gpt-6-luna"}), encoding="utf-8")
    assert Settings(path).get()["ai_model"] == "gpt-6.2-sol"


def test_ai_cache_reuses_successful_response_and_expires(tmp_path, monkeypatch):
    from vodcoach.ai_cache import AICache
    import vodcoach.ai_cache as cache_module
    now = [1_000_000]
    monkeypatch.setattr(cache_module.time, "time", lambda: now[0])
    cache = AICache(tmp_path / "ai.sqlite3", ttl_seconds=60)
    calls = []
    compute = lambda: calls.append(1) or {"text": "cached"}
    first, hit1 = cache.get_or_compute("demo", {"match": "abc"}, compute)
    second, hit2 = cache.get_or_compute("demo", {"match": "abc"}, compute)
    assert first == second == {"text": "cached"}
    assert hit1 is False and hit2 is True and len(calls) == 1
    now[0] += 61
    third, hit3 = cache.get_or_compute("demo", {"match": "abc"}, compute)
    assert third == {"text": "cached"} and hit3 is False and len(calls) == 2

def test_ai_model_routing_uses_cheap_luna_for_single_findings_only():
    from vodcoach.server import _configured_ai_model
    config = {"ai_provider": "openai", "ai_model": "gpt-6.2-sol"}
    assert _configured_ai_model(config, "finding") == "gpt-6-luna"
    assert _configured_ai_model(config, "moment") == "gpt-6.2-sol"
    assert _configured_ai_model(config, "demo") == "gpt-6.2-sol"
    config["ai_model"] = "gpt-6.3-astra"
    assert _configured_ai_model(config, "finding") == "gpt-6.3-astra"


def test_clutch_without_final_duel_and_posthumous_kill():
    # The fourth T dies, then their grenade kills a CT. Only the fifth T
    # can win the clutch, even when they never engage another opponent.
    kills = [kill(1, n, "6", str(n), side_att="CT") for n in range(1, 5)]
    kills.append(kill(1, 6, "4", "7", side_att="T"))
    match = make(1, kills, {1: "T"})
    match.item_events = [
        {"event": "round_buy", "round": 1, "fields": {"steamid": str(n), "side": "T"}}
        for n in range(1, 6)
    ]
    assert _derived_clutch_wins(match, "5") == 1
    assert _derived_clutch_wins(match, "4") == 0
    match.item_events = []
    assert _derived_clutch_wins(match, "5") == 0
