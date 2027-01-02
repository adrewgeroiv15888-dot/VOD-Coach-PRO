import json

import pytest
from fastapi.testclient import TestClient

from vodcoach import coach_evidence, llm, server
from vodcoach.store import Store


def report():
    return {
        "match_id": "m",
        "steamid": "1",
        "player_name": "player",
        "map_name": "de_test",
        "team_analysis": False,
        "findings": [],
        "role_used": "auto",
        "players": {},
        "rounds": [{"round": 1, "start_tick": 10, "end_tick": 90}],
        "personal_stats": {"adr": 50},
        "kills": [
            {"round": 1, "tick": 39, "attacker": "3", "victim": "4", "phase": "round", "is_duel": True},
            {
                "round": 1,
                "tick": 40,
                "attacker": "2",
                "victim": "1",
                "is_duel": True,
                "phase": "round",
                "thrusmoke": True,
                "attackerblind": True,
            },
            {"round": 1, "tick": 99, "attacker": "1", "victim": "2"},
        ],
    }


def test_local_grounded_review(tmp_path, monkeypatch):
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path))
    store = Store(tmp_path / "local.db")
    data = report()
    store.save(data)
    calls = []

    def mock(payload, *a):
        calls.append(payload)
        if len(calls) == 3:
            raise OSError("private")
        return json.dumps(
            {
                "text": "invented 900 ADR",
                "priorities": ["angle"],
                "references": [1 if len(calls) == 2 else 0],
            }
        )

    monkeypatch.setattr(llm, "_cloud_text", mock)
    monkeypatch.setattr(server, "_configured_ai_key", lambda cfg: "mock")
    with TestClient(server.create_app(store)) as c:

        def review(**kw):
            return c.post(
                "/api/explain-demo",
                json={
                    "analysis": {
                        "match_id": "m",
                        "steamid": "1",
                        "structured_review": True,
                        **kw,
                    }
                },
            )

        assert review(personal_stats={"adr": 900}).status_code == 409
        assert review(steamid="3").status_code == 404
        assert not calls
        r = review().json()
        assert "invented" not in str(r) and not r["local"]
        (e,) = r["episodes"]
        assert (e["player"], e["index"], e["tick"], e["through_smoke"]) == (
            "1",
            1,
            40,
            True,
        )
        assert e["flash"] == e["geometry"] == e["visibility"] == "unknown"
        assert review().json()["cache_hit"] and len(calls) == 1
        data["personal_stats"]["adr"] = 60
        store.save(data)
        invalid = review().json()
        assert invalid["local"] and "уникальные ссылки" in invalid["text"]
        failed = review().json()
        assert failed["local"] and "private" not in str(failed)
        assert not review().json()["cache_hit"] and len(calls) == 4
        monkeypatch.setattr(server, "_configured_ai_key", lambda cfg: "")
        assert review().json()["cache_hit"]
        assert review(question="new").json()["local"]
        assert store.get("m", "1")["personal_stats"]["adr"] == 60
        assert len(calls) == 4
        data["warnings"] = ["Не удалось загрузить телеметрию результата"]
        store.save(data)
        assert review().json()["local"] and len(calls) == 4


def test_partial_or_ambiguous():
    data = report()
    data["timeline"] = {"status": "partial"}
    assert coach_evidence.partial(data)
    data["rounds"] *= 2
    assert not coach_evidence.events(data)
    assert not coach_evidence.fallback(data, "partial")["episodes"]


def test_moment_player_and_source(tmp_path, monkeypatch):
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path))
    store = Store(tmp_path / "local.db")
    data = report()
    store.save(data)
    calls = []

    def mock(payload, *args):
        calls.append(payload)
        return "invented 900 ADR" if len(calls) == 1 else "trade"

    monkeypatch.setattr(llm, "_cloud_text", mock)
    monkeypatch.setattr(server, "_configured_ai_key", lambda cfg: "mock")
    ep = {"round": 1, "tick": 40, "player": "3"}
    finding = {
        "match_id": "m",
        "steamid": "1",
        "title": "contact",
        "level": "review",
        "summary": "test",
        "round": 1,
        "metrics": {"episode": ep, "tick": 40, "steamid": "1"},
        "alternatives": [],
        "evidence": [],
    }
    with TestClient(server.create_app(store)) as c:

        def review():
            return c.post("/api/explain-moment", json={"finding": finding})

        assert review().status_code == 409 and not calls
        ep["player"] = "1"
        finding["evidence"] = [data["kills"][0]]
        assert review().status_code == 409 and not calls
        finding["evidence"] = [{**data["kills"][1], "source": "kills", "player": "1"}]
        r = review().json()
        assert r["local"] and "invented" not in str(r)
        assert "размена" in review().json()["text"]
        assert review().json()["cache_hit"] and len(calls) == 2


def test_late_ot_selection_and_partial_links():
    data = report()
    data["rounds"] = [
        {"round": n, "start_tick": n * 100, "end_tick": n * 100 + 99}
        for n in range(1, 42)
    ]
    data["kills"] = [
        {"round": n, "tick": n * 100 + j, "attacker": "1", "victim": "2", "phase": "round", "is_duel": True}
        for n in range(1, 42)
        for j in range(4)
    ]
    data["kills"][158]["thrusmoke"] = True
    data["kills"][160]["attackerblind"] = True
    data["kills"][163].update(attacker="2", victim="1")
    data["kills"].extend(
        [dict(data["kills"][163], tick=4200), dict(data["kills"][163], victim="3")]
    )
    cards = coach_evidence.fallback(data, "")["round_reviews"]
    assert len(cards) == 41
    assert [e["index"] for card in cards for e in card["events"]] == list(range(164))
    data["timeline"] = {"status": "partial"}
    events, coverage = coach_evidence.selection(data)
    assert len(events) == 128 and coverage["eligible_events"] == 164
    assert coverage["sampled_rounds"] == 41
    assert events == coach_evidence.events(data)
    assert all(data["kills"][e["index"]]["tick"] == e["tick"] for e in events)
    local = coach_evidence.fallback(data, "")
    assert [e["index"] for e in local["episodes"]] == [158, 163, 0]
    assert [e["round"] for e in local["episodes"]] == [40, 41, 1]
    assert "неполная" in local["text"] and "128 из 164" in local["text"]
    data["rounds"] = []
    assert not coach_evidence.fallback(data, "")["episodes"]


def test_strict_exercise_pairs():
    import pytest

    for refs, codes in [
        ([1, 1], ["angle", "cover"]),
        ([1, 0], ["trade"]),
        ([0], ["cover", "angle"]),
        ([1], ["fake"]),
        ([], []),
    ]:
        with pytest.raises(llm.InvalidReview):
            llm.validated_review(
                json.dumps({"text": "review", "priorities": codes, "references": refs}),
                2,
            )
    assert llm._review_parts(
        '{"text":"review","priorities":["angle","cover"],"references":[1,0]}', 2
    )[1:] == (["angle", "cover"], [1, 0])


def test_local_plan_keeps_awp_and_rotation_separate_and_scoped():
    data = report()
    data["tick_rate"] = 5
    data["rounds"][0].update(freeze_end_tick=20, player_side="CT")
    data["shot_events"] = [
        {"event": "weapon_fire", "round": 1, "tick": t, "fields": {"weapon": "awp", "steamid": sid}}
        for t, sid in ((12, "1"), (22, "2"), (35, "1"))
    ]
    data["bomb_events"] = [{"event_type": "planted", "round": 1, "tick": 30}]
    data["map_snapshots"] = [
        {"round": 1, "tick": t, "is_alive": True, "steamid": "1", "side": "CT", "x": x, "y": 2}
        for t, x in [(30, 0), (70, 1000)]
    ]
    data["kills"][1].update(attacker="1", victim="2", is_duel=True)
    view = coach_evidence.desktop_report(data)
    assert "local_coach" not in data
    plan = view["local_coach"]
    assert [(e["index"], e["player"], e["tick"]) for e in plan["steps"]] == [(1, "1", 40)]
    row = plan["rounds"]["1"]
    assert row["weapon"]["name"] == "awp" and row["weapon"]["index"] == 2
    assert row["position"]["hypothesis"] == "rotator" and row["position"]["distance"] == 1000
    data["map_snapshots"][1]["is_alive"] = False
    assert "position" not in coach_evidence.round_evidence(data)["1"]
    for weapon in ("ak-47", "galil ar", "m4a4"):
        data["shot_events"][2]["fields"]["weapon"] = weapon
        assert coach_evidence.round_evidence(data)["1"]["weapon"]["name"] == weapon
    data["timeline"] = {"status": "partial"}
    assert coach_evidence.round_evidence(data) == {}
    data["kills"][1]["tick"] = 99
    assert coach_evidence.desktop_report(data)["local_coach"]["steps"] == []


def test_opening_local_coach_never_invokes_provider(tmp_path, monkeypatch):
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path))
    store = Store(tmp_path / "view.db")
    data = report()
    store.save(data)
    monkeypatch.setattr(llm, "_cloud_text", lambda *a: (_ for _ in ()).throw(AssertionError()))
    with TestClient(server.create_app(store)) as c:
        result = c.get("/api/analyses/m/1").json()
        assert result["local_coach"]["steps"][0]["source"] == "kills"
        assert "local_coach" not in store.get("m", "1")
        assert c.get("/api/analyses/m/2").status_code == 404
        payload = {"match_id": "m", "steamid": "1", "structured_review": True,
                   "weapon_roles": {"1": "rotator"}}
        assert c.post("/api/explain-demo", json={"analysis": payload}).status_code == 422


def test_saved_round_review_and_episode_no_provider(tmp_path, monkeypatch):
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path))
    store = Store(tmp_path / "local.db")
    data = report()
    data["tick_rate"] = 10
    data["kills"].pop(1)
    data["kills"].extend(dict(round=1, tick=t, attacker="1", victim=str(i + 2), is_duel=True, phase="round")
                         for i, t in enumerate((20, 30, 50, 55, 80)))
    data["kills"].append(dict(round=1, tick=81, attacker="1", victim="9", phase="post"))
    store.save(data)
    monkeypatch.setattr(llm, "explain_moment", lambda *a, **k: (_ for _ in ()).throw(AssertionError()))
    ep = dict(round=1, tick=55, player="1")
    f = dict(match_id="m", steamid="1", scope="round", round=1,
             metrics=dict(episode=ep, tick=55, steamid="1"))
    with TestClient(server.create_app(store)) as c:
        result = c.post("/api/explain-moment", json={"finding": f}).json()
        assert result["local"] and "убийств 5, смертей 0" in result["text"]
        assert "№ 3 и № 4 — 0.50 с" in result["text"]
        assert "№ 4 из 5" in coach_evidence.duel_review(data, 1, 55)
        assert "убийств 5" in coach_evidence.fallback(data, "")["facts"]
        f["metrics"]["tick"] = 56
        assert c.post("/api/explain-moment", json={"finding": f}).status_code == 409


def test_same_frame_awp_series_does_not_infer_shot_count():
    data = report()
    data["tick_rate"] = 64
    data["kills"] = [dict(round=1, tick=t, attacker="1", victim=str(i+2), weapon="AWP", phase="round", is_duel=True)
                     for i, t in enumerate([20, 35, 35, 55, 80])]
    text = coach_evidence.duel_review(data, 1, 35)
    assert "убийств 5" in text and "№ 2 и № 3 записаны в одном кадре" in text
    assert "10 выходов с AWP" in text and "пауза" not in text


def test_full_review_offline_same_frame_victims_trade_and_sparse_rounds(tmp_path, monkeypatch):
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path))
    monkeypatch.setattr(server, "_configured_ai_key", lambda cfg: "")
    monkeypatch.setattr(llm, "_cloud_text", lambda *a: pytest.fail("unexpected provider"))
    data = report()
    data["tick_rate"] = 20
    data["rounds"] = [
        {"round": n, "start_tick": n * 100, "freeze_end_tick": n * 100 + 10, "end_tick": n * 100 + 99}
        for n in range(1, 42)
    ]
    data["kills"] = [
        {"round": 8, "tick": t, "attacker": "1", "victim": str(i+2), "weapon": "awp", "phase": "round",
         "is_duel": True, "attacker_side": "CT", "victim_side": "T", "penetrated": int(i == 2)}
        for i, t in enumerate([830, 840, 840, 860, 890])
    ]
    data["kills"].append({"round": 8, "tick": 875, "attacker": "6", "victim": "7",
                          "attacker_side": "T", "victim_side": "CT", "is_duel": True})
    data["damage_events"] = [
        {"event": "player_hurt", "tick": 840, "round": 8,
         "fields": {"attacker_steamid": "1", "victim_steamid": v, "health_before": hp, "health_after": 0}}
        for v, hp in [("3", 42), ("4", 93), ("4", 92), ("5", 70)]
    ]
    store = Store(tmp_path / "coach.db")
    store.save(data)
    with TestClient(server.create_app(store)) as c:
        response = c.post("/api/explain-demo", json={"analysis": {
            "match_id": "m", "steamid": "1", "structured_review": True}})
        result = response.json()
        assert result["local"]
        assert [x["round"] for x in result["round_reviews"]] == list(range(1, 42))
        assert not result["round_reviews"][-1]["events"]
        assert "0.75 с" in result["facts"] and "с пробитием" in result["facts"]
        card = result["round_reviews"][7]
        assert "42 HP" in card["timeline"][1] and "HP" not in card["timeline"][2]
        assert "+0:01" in card["reason"] and "AWP" in card["alternative"]
        assert "10 выходов с AWP" in card["drill"] and card["drill"] in result["facts"]
        assert "№ 2 и № 3 записаны в одном кадре" in card["reason"]
        assert "+0:04" in card["drill"] and "Тик" not in card["drill"]
        assert card["events"][-1]["tick"] == 890
    data["rounds"][7].pop("freeze_end_tick")
    assert "время неизвестно" in coach_evidence.duel_review(data, 8)
    data["timeline"] = {"status": "partial"}
    assert coach_evidence.round_reviews(data) == []


def test_coach_round_no_personal_frag_keeps_assist_and_excludes_freeze_post():
    data = report()
    data["rounds"][0]["freeze_end_tick"] = 20
    data["tick_rate"] = 10
    event = {"round": 1, "tick": 40, "attacker": "3", "victim": "2", "assister": "1", "is_duel": True}
    data["kills"] = [event, {**event, "tick": 12, "attacker": "1"},
                     {**event, "tick": 70, "phase": "post", "attacker": "1"}]
    card, = coach_evidence.round_reviews(data)
    assert not card["events"]
    assert "помощником · +0:02" in coach_evidence.duel_review(data, 1)
    data["rounds"] *= 2
    assert not coach_evidence.round_reviews(data)


def test_offline_drill_is_bound_to_personal_frag_across_views(tmp_path, monkeypatch):
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path))
    monkeypatch.setattr(server, "_configured_ai_key", lambda cfg: "")
    monkeypatch.setattr(llm, "_cloud_text", lambda *a: pytest.fail("external request"))
    data = report()
    data.update(tick_rate=10, kills=[
        dict(round=1, tick=40, attacker="1", victim=v, weapon="weapon_ak47", is_duel=True)
        for v in ("2", "3")
    ])
    data["rounds"][0]["freeze_end_tick"] = 20
    data["kills"].append(dict(round=1, tick=51, attacker="4", victim="1",
                              weapon="awp", is_duel=True, thrusmoke=True))
    store = Store(tmp_path / "local.db")
    store.save(data)
    with TestClient(server.create_app(store)) as c:
        card, = c.get("/api/analyses/m/1").json()["local_coach"]["reviews"]
        assert [e["index"] for e in card["events"]] == [0, 1, 2]
        assert card["quick"] and not card["awp"]
        assert "AK47" in card["drill"] and "10" in card["drill"] and "+0:02" in card["drill"]
        assert "AWP" not in card["drill"] and "1.10 с" in card["reason"]
        assert "в одном кадре" in card["reason"]
        request = dict(match_id="m", steamid="1", structured_review=True)
        for roles in ({}, {"1": "awper"}):
            full = c.post("/api/explain-demo", json={"analysis": {**request, "weapon_roles": roles}}).json()
            assert full["local"] and full["round_reviews"] == [card]
            assert card["drill"] in full["facts"]
        finding = dict(match_id="m", steamid="1", scope="round", round=1,
                       metrics=dict(episode=dict(round=1, tick=40, player="1"), tick=40, steamid="1"),
                       evidence=[{**k, "source": "kills", "player": "1"} for k in data["kills"][:2]])
        result = c.post("/api/explain-moment", json={"finding": finding}).json()
        assert result["local"] and card["drill"] in result["text"]
        finding["evidence"].pop()
        assert c.post("/api/explain-moment", json={"finding": finding}).status_code == 409
        finding["evidence"] = []
        finding["metrics"]["episode"]["player"] = "2"
        assert c.post("/api/explain-moment", json={"finding": finding}).status_code == 409


def test_no_weapon_drill_from_opponent_unknown_or_late_event():
    data = report()
    data["kills"][1].update(weapon="awp")
    data["kills"][2].update(weapon="ak47")
    card, = coach_evidence.round_reviews(data)
    assert not card["drill"] and "после выстрела" not in card["alternative"]
    data["kills"][1].update(attacker="1", victim="2", weapon="unknown")
    assert not coach_evidence.round_reviews(data)[0]["drill"]
    data["kills"][1].update(weapon="awp")
    assert "время неизвестно" in coach_evidence.round_reviews(data)[0]["drill"]
    data["timeline"] = {"status": "partial"}
    assert not coach_evidence.round_reviews(data)


def test_same_tick_conflicting_weapons_keep_both_events_without_guessing_drill():
    data = report()
    data["kills"] = [dict(round=1, tick=40, attacker="1", victim=v, weapon=w, phase="round", is_duel=True)
                     for v, w in (("2", "awp"), ("3", "ak47"))]
    card, = coach_evidence.round_reviews(data)
    assert len(card["events"]) == 2 and not card["drill"]
    assert coach_evidence.duel_review(data, 1, 40).count("Выбранный кадр") == 2


@pytest.mark.parametrize("bad", [{"phase": "post"}, {"teamkill": True}, {"tick": 15},
                                  {"is_duel": False}, {"attacker_side": "CT", "victim_side": "CT"}])
def test_rejected_duel_cannot_anchor_saved_review(bad):
    data = report()
    data["rounds"][0]["freeze_end_tick"] = 20
    kill = {**data["kills"][1], **bad}
    data["kills"] = [kill]
    ep = dict(round=1, tick=kill["tick"], player="1")
    f = dict(round=1, metrics=dict(episode=ep, tick=ep["tick"], steamid="1"),
             evidence=[{**kill, "source": "kills", "player": "1"}])
    assert not coach_evidence.matches_moment(data, f)
    assert not coach_evidence.round_reviews(data)[0]["events"]


def test_legacy_duel_needs_positive_evidence_not_a_timeline_status():
    from vodcoach.timeline import timeline

    data = report()
    rd = data["rounds"][0]
    rd.update(freeze_end_tick=20, player_side="CT")
    kill = dict(round=1, tick=40, attacker="1", victim="2", attacker_side="CT", victim_side="T")
    data["kills"] = [kill]
    # Before is_duel was serialized the two sides and round bounds were sufficient.
    assert "timeline" not in data and len(coach_evidence.events(data)) == 1
    data["timeline"] = timeline(data)
    assert "status" not in data["timeline"] and not coach_evidence.partial(data)
    assert len(coach_evidence.round_reviews(data)[0]["events"]) == 1
    for bad in (None, [], {"status": "unknown"}, {"unavailable": "telemetry_sidecar"}):
        damaged = {**data, "timeline": bad}
        assert coach_evidence.partial(damaged)
        plan = coach_evidence.desktop_report(damaged)["local_coach"]
        assert plan["partial"] and not plan["reviews"] and plan["steps"][0]["tick"] == 40
    rd.pop("freeze_end_tick")
    assert not coach_evidence.events(data)
    data["kill_events"] = [dict(kill, phase="round")]
    card, = coach_evidence.round_reviews(data)
    assert "время неизвестно" in card["timeline"][0]
    rd.pop("end_tick")
    assert not coach_evidence.events(data)


@pytest.mark.parametrize("bad", [
    {"phase": None}, {"phase": "unknown"}, {"victim_side": None}, {"attacker_side": "?"},
    {"victim_side": "CT"}, {"attacker_side": "T", "victim_side": "CT"}, {"is_duel": 1},
])
def test_unconfirmed_duel_cannot_anchor_a_card_or_drill(bad):
    data = report()
    data["rounds"][0].update(freeze_end_tick=20, player_side="CT")
    k = dict(round=1, tick=40, attacker="1", victim="2", attacker_side="CT", victim_side="T",
             is_duel=True, weapon="awp")
    for suspect in ({**k, **bad}, dict(round=1, tick=40, attacker="1", victim="2")):
        data["kills"] = [suspect]
        plan = coach_evidence.desktop_report(data)["local_coach"]
        assert not plan["steps"] and not plan["duel_indices"]
        card, = plan["reviews"]
        assert not card["events"] and not card["drill"]
        assert "Недостаточно данных" in card["reason"]


def test_duplicate_death_is_not_a_multikill_and_conflict_does_not_erase_other_victim():
    data = report()
    data["rounds"] = [dict(round=8, start_tick=10, freeze_end_tick=20, end_tick=90)]
    k = dict(round=8, tick=40, attacker="1", victim="2", is_duel=True, weapon="awp")
    data["kills"] = [k, k.copy()]
    plan = coach_evidence.desktop_report(data)["local_coach"]
    assert [e["index"] for e in plan["steps"]] == [0]
    assert "фрагов 2" not in plan["reviews"][0]["reason"]
    other = dict(k, victim="3")
    data["kills"].append(other)
    assert [e["index"] for e in coach_evidence.events(data)] == [0, 2]
    assert coach_evidence.duel_review(data, 8, 40).count("Выбранный кадр") == 2
    for conflict in (dict(k, attacker="7"), dict(k, weapon="ak47"), dict(k, phase="post_round")):
        data["kills"][1] = conflict
        plan = coach_evidence.desktop_report(data)["local_coach"]
        assert plan["duel_indices"] == [2] and plan["uncertain_rounds"] == [8]
        assert [(e["index"], e["tick"]) for e in plan["steps"]] == [(2, 40)]
        assert "Недостаточно данных" in plan["reviews"][0]["reason"]
        assert not plan["reviews"][0]["drill"]
    data["kills"][1] = k.copy()
    data["kill_events"] = [dict(k, phase="post_round"), dict(other, phase="round")]
    assert [e["index"] for e in coach_evidence.events(data)] == [2]
    data["kill_events"][0].update(phase="round", attacker="7")
    assert [e["index"] for e in coach_evidence.events(data)] == [2]
    data["steamid"] = "7"
    assert not coach_evidence.events(data)


def test_missing_foreign_death_prevents_opening_claim_but_keeps_personal_link():
    data = report()
    own = data["kills"][1]
    data.update(kills=[own], kill_events=[data["kills"][0], own])
    plan = coach_evidence.desktop_report(data)["local_coach"]
    assert [e["tick"] for e in plan["steps"]] == [40]
    assert plan["uncertain_rounds"] == [1] and not plan["reviews"][0]["drill"]
    ep = dict(round=1, tick=40, player="1")
    finding = dict(steamid="7", round=1, metrics=dict(episode=ep, tick=40, steamid="1"))
    assert not coach_evidence.matches_moment(data, finding)


def test_legacy_contact_does_not_prove_live_phase_for_coach():
    data = report()
    kill = dict(round=1, tick=40, attacker="1", victim="2", attacker_side="CT", victim_side="T")
    data["kills"] = [kill]
    contact, = coach_evidence._verified(data, contact_only=True)
    assert (contact["index"], contact["tick"], contact["player"]) == (0, 40, "1")
    assert not coach_evidence._verified(data)
    assert not coach_evidence.desktop_report(data)["local_coach"]["steps"]
    for bad in ({"phase": None}, {"phase": "post_round"}, {"victim_side": None}, {"victim_side": "CT"}):
        data["kills"] = [{**kill, **bad}]
        assert not coach_evidence._verified(data, contact_only=True)


def test_reply_is_one_pair_even_when_another_frag_intervenes():
    data = report()
    data["tick_rate"] = 10
    data["kills"] = [
        {"round": 1, "tick": t, "attacker": a, "victim": v, "attacker_side": side,
         "victim_side": "T" if side == "CT" else "CT", "phase": "round", "is_duel": True}
        for t, a, v, side in [(30, "2", "3", "T"), (35, "4", "5", "CT"), (42, "1", "2", "CT")]
    ]
    card, = coach_evidence.round_reviews(data)
    note, = card["replies"]
    assert note.count("время неизвестно") == 2 and "тик" not in note and "1.20 с" in note
    data["rounds"][0]["freeze_end_tick"] = 20
    assert "+0:01" in coach_evidence.duel_review(data) and "+0:02" in coach_evidence.duel_review(data)
    assert "по одному" not in note
    data["kills"][2]["victim"] = "6"
    assert not coach_evidence.round_reviews(data)[0]["replies"]


def test_quick_series_measures_elapsed_time_only():
    data = report()
    data["tick_rate"] = 10
    data["kills"] = [
        {"round": 1, "tick": t, "attacker": "1", "victim": str(v), "phase": "round", "is_duel": True}
        for v, t in enumerate((20, 33, 48), 2)
    ]
    card, = coach_evidence.round_reviews(data)
    assert "Первые три фрага разделяют 2.80 с." in card["reason"]
    assert "перестроение" not in card["reason"]


def test_deepseek_view_bound_selection_cache_and_late_report_change(tmp_path, monkeypatch):
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path))
    monkeypatch.setattr(server, "_configured_ai_key", lambda cfg: "test-only")
    store = Store(tmp_path / "local.db")
    data = report()
    data.update(tick_rate=10, analysis_version=8)
    data["rounds"][0]["freeze_end_tick"] = 20
    store.save(data)
    calls = []
    handle = None

    def mock(payload, key, model, timeout, provider, url):
        assert provider == "deepseek" and key == "test-only"
        assert handle not in str(payload)
        calls.append(provider)
        if len(calls) == 2:
            data["player_name"] = "replacement"
            store.save(data)
        if len(calls) == 4:
            return ""
        return json.dumps({"text": "arbitrary model prose", "priorities": ["trade"], "references": [0]})

    monkeypatch.setattr(llm, "_cloud_text", mock)
    with TestClient(server.create_app(store)) as c:
        def view():
            return c.get("/api/analyses/m/1").headers["X-VOD-Report-Context"]

        def review(**extra):
            return c.post("/api/explain-demo", headers={"X-VOD-Report-Context": handle},
                          json={"analysis": {"match_id": "m", "steamid": "1", "structured_review": True, **extra}})

        handle = "unknown"
        assert review().status_code == 409
        handle = view()
        assert review(steamid="2").status_code == review(match_id="other").status_code == 409
        assert not calls
        result = review().json()
        assert not result["local"] and "arbitrary model prose" not in str(result)
        episode, = result["episodes"]
        assert (episode["review_topic"], episode["round"], episode["tick"]) == ("trade", 1, 40)
        assert "00:02" in result["text"]
        assert review().json()["cache_hit"] and len(calls) == 1
        assert review(question="late").status_code == 409
        assert review().status_code == 409 and len(calls) == 2
        handle = view()
        assert not review().json()["cache_hit"] and len(calls) == 3
        assert review(question="empty").json()["local"] and len(calls) == 4
