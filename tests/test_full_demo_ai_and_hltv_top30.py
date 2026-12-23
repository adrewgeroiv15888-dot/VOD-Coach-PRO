from vodcoach import llm
from tools import hltv_research
from vodcoach.parser import project_match_to_radar


def test_full_demo_coach_batches_every_round_and_reports_coverage(monkeypatch):
    calls = []

    def fake_cloud(payload, api_key, model, timeout, provider, url):
        calls.append(payload["prompt"])
        return f"review-{len(calls)}"

    monkeypatch.setattr(llm, "_cloud_text", fake_cloud)
    rounds = [
        {"round": n, "player_side": "T", "won": False, "winner_side": "CT",
         "kills": [{"tick": n * 100, "attacker": f"P{n}", "victim": "P1",
                    "weapon": "ak47", "involves_player": True}],
         "flags": [f"round-evidence-{n}-" + ("x" * 19000)]}
        for n in range(1, 4)
    ]
    result = llm.explain_demo({
        "map_name": "de_mirage", "steamid": "1", "player_name": "P1",
        "rounds": rounds, "map_snapshots": [{"round": 1, "tick": 100, "steamid": "1", "x": 12.5, "y": 45.0, "side": "T", "health": 90}], "grenade_trajectories": [],
        "item_events": [], "findings": [], "personal_stats": {},
        "shot_events": [{"round": 1, "tick": 100, "fields": {"weapon": "ak47"}}],
        "damage_events": [{"round": 1, "tick": 101, "fields": {"damage_health": 30}},
                          {"round": None, "tick": 999, "fields": {"damage_health": 5}}],
        "bomb_events": [{"round": 1, "tick": 120, "fields": {"site": "A"}}],
        "blind_events": [{"round": 1, "tick": 125, "fields": {"duration": 2.0}}],
        "chat_events": [{"round": 1, "tick": 130, "fields": {"message": "go"}}],
        "raw_events": [{"round": 1, "tick": 140, "event": "weapon_fire", "fields": {}}],
        "event_counts": {"bomb_planted": 1},
        "capabilities": {"grenades": False}, "warnings": [],
        "shared_reference_cases": [{"source": "HLTV", "map": "de_mirage"}],
        "error_timeline": [{"round": 1, "tick": 100, "id": "moment-1", "source": "finding",
            "kind": "analysis_finding", "title": "Проверка таймлайна", "summary": "Есть позиция",
            "level": "conclusion", "confidence": 0.9, "severity": 0.8, "is_error": True,
            "position": {"x": 12.5, "y": 45.0},
            "replay": {"match_id": "m1", "round": 1, "tick": 100, "steamid": "1"}}],
    }, api_key="test", provider="groq")

    assert result["coverage"]["rounds_total"] == 3
    assert result["coverage"]["rounds_reviewed"] == 3
    assert result["coverage"]["rounds"] == [1, 2, 3]
    assert result["coverage"]["batches"] == 3
    assert result["coverage"]["position_samples"] == 1
    assert len(calls) == 4  # three round batches plus final synthesis
    for n in range(1, 4):
        assert any(f"round-evidence-{n}" in prompt for prompt in calls[:3])
    assert "round_coverage" in calls[-1]
    assert "position_samples" in calls[0]
    assert "replay_linked_moments" in calls[0]
    assert "moment-1" in calls[0]
    assert "Проверка таймлайна" in calls[0]


def test_hltv_team_id_extraction_is_unique_and_top30_filter_is_explicit(monkeypatch):
    ranking = "".join(
        f'<a href="/team/{n}/team-{n}">Team {n}</a>' for n in range(1, 36)
    )
    assert hltv_research._team_ids(ranking) == [str(n) for n in range(1, 36)]

    pages = {
        "https://www.hltv.org/matches/": (
            '<a href="/matches/100/match-a">A</a>'
            '<a href="/matches/101/match-b">B</a>'
        ),
        "https://www.hltv.org/matches/100/": (
            '<a href="/team/1/team-one">One</a>'
            '<a href="/team/2/team-two">Two</a>'
            '<a href="/download/demo/555">Demo</a>'
        ),
        "https://www.hltv.org/matches/101/": (
            '<a href="/team/2/team-two">Two</a>'
            '<a href="/team/31/team-31">Thirty one</a>'
            '<a href="/download/demo/556">Demo</a>'
        ),
    }
    monkeypatch.setattr(hltv_research, "fetch", lambda url, limit=hltv_research.MAX_RESPONSE: pages[url].encode())
    monkeypatch.setattr(hltv_research.time, "sleep", lambda *_: None)
    matches = hltv_research.discover_matches(2, ["1", "2", "3"])
    assert [m["match_id"] for m in matches] == ["100"]
    assert matches[0]["team_ids"] == ["1", "2"]
    assert matches[0]["demo_urls"] == ["https://www.hltv.org/download/demo/555"]


def test_hltv_ranking_failure_is_written_as_explicit_status(tmp_path, monkeypatch):
    output = tmp_path / "knowledge.json"
    output.write_text(
        '{"schema_version":1,"matches":[{"source":"HLTV","source_match_id":"old","rounds":[{"kind":"round_context"}]}]}',
        encoding="utf-8",
    )
    monkeypatch.setattr(
        hltv_research, "discover_top30_teams",
        lambda: (_ for _ in ()).throw(RuntimeError("HLTV HTTP 403")),
    )
    result = hltv_research.run(10, output)
    assert result["last_run"]["processed"] == 0
    assert result["last_run"]["failed"][0]["stage"] == "ranking_snapshot"
    assert result["last_run"]["failed"][0]["error"] == "HLTV HTTP 403"
    assert result["matches"][0]["source_match_id"] == "old"


def test_canonical_radar_projection_is_applied_to_players_and_utility():
    from types import SimpleNamespace
    match = SimpleNamespace(
        map_name="de_mirage",
        map_snapshots=[{"x": 10.0, "y": 20.0}],
        grenade_trajectories=[{"points": [{"x": 30.0, "y": 40.0}]}],
    )
    def projector(map_name, value, axis):
        assert map_name == "de_mirage"
        return value + (100 if axis == "x" else 200)
    project_match_to_radar(match, projector=projector)
    assert match.map_snapshots[0]["radar_x"] == 110.0
    assert match.map_snapshots[0]["radar_y"] == 220.0
    assert match.grenade_trajectories[0]["points"][0]["radar_x"] == 130.0
    assert match.grenade_trajectories[0]["points"][0]["radar_y"] == 240.0
