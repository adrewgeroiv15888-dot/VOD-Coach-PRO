from vodcoach.store import Store


def test_history_survives_unreadable_report(tmp_path):
    store = Store(tmp_path / "data.sqlite")
    store.db.execute(
        "INSERT INTO analyses(match_id,steamid,payload) VALUES('a','1','{')"
    )
    (row,) = store.list_analyses()
    assert row["version"] is None and row["rounds"] is None


def test_timeline_orders_sources_and_preserves_null_time():
    from vodcoach.timeline import timeline

    data = {
        "rounds": [{"round": 1, "start_tick": 64, "end_tick": 160}],
        "kills": [{"round": 1, "tick": 128}, {"round": 1, "tick": 170}],
        "grenade_trajectories": [{"round": 1, "points": [{"tick": 65}]}],
    }
    assert timeline(data)["events"][0]["timestamp"] is None
    rows = timeline(dict(data, tick_rate=64))["events"]
    assert [r["tick"] for r in rows] == [65, 128]
    assert rows[-1]["timestamp"] == 1


def test_unknown_side_does_not_invent_score():
    from test_core import awp_match

    from vodcoach.analyzers.rounds import review_rounds

    match = awp_match()
    match.rounds[0].winner_side = None
    match.rounds[0].win_reason = "Time"
    rows = review_rounds(match, next(iter(match.players)))
    assert rows[0]["win_reason"] == "Time"
    assert all(r["score"] is None for r in rows)


def test_replay_controls():
    from pathlib import Path

    html = Path("vodcoach/web/index.html").read_text(encoding="utf8")
    for speed in ("0.5", "1", "1.5", "2", "4", "8"):
        assert f'data-speed="{speed}"' in html
    assert html.index("CT SIDE</b>") < html.index('T SIDE</b>\'+roster("t")')


def test_replay_bridge_checks_identity():
    from pathlib import Path

    ui = Path("vodcoach/web/index.html").read_text(encoding="utf8")
    assert "analysis.match_id!==d.matchId" in ui
    assert "event.origin!==location.origin" in ui
    assert 'event.source!==$("#viewerFrame").contentWindow' in ui


def test_opening_is_evidence_not_blame():
    from vodcoach.timeline import decisions

    report = {
        "steamid": "1",
        "tick_rate": 64,
        "rounds": [{"round": 1, "start_tick": 0, "end_tick": 250, "won": False}],
        "kills": [
            {
                "round": 1,
                "tick": 100,
                "attacker": "1",
                "victim": "2",
                "attacker_side": "CT",
                "victim_side": "T",
            }
        ],
    }
    (clip,) = decisions(report)
    assert clip["start"] == 0 and clip["end"] == 250 and clip["level"] == "fact"
    assert clip["title"] == "Первый фраг · раунд проигран"


def test_review_rejects_nonexistent_evidence():
    import pytest

    from vodcoach.llm import validated_review

    answer = '{"text":"R2","priorities":["cover"],"references":[1]}'
    assert validated_review(answer, 2)[1] == [1]
    with pytest.raises(ValueError):
        validated_review(answer, 1)


def test_history_role_and_opening(tmp_path):
    from test_store_telemetry import _result

    store = Store(tmp_path / "report.db")
    result = _result()
    result["personal_stats"] = {"kd": 2, "opening": {"wins": 2, "attempts": 4}}
    store.save(result, "demo.dem")
    (item,) = store.list_analyses()
    assert (item["openings"], item["attempts"], item["source_path"]) == (
        2,
        4,
        "demo.dem",
    )


def test_notes_separate_from_evidence(tmp_path):
    from test_pro_knowledge import fake_match

    from vodcoach.pro_knowledge import ProKnowledge

    db = ProKnowledge(tmp_path / "k.db", tmp_path / "dem")
    demo = tmp_path / "match.dem"
    demo.write_bytes(b"fixture")
    db.learn_file(str(demo), fake_match())
    episode = db.list_episodes()[0]
    assert episode["origin"] == "player_analysis"
    db.annotate(episode["episode_id"], "hypothesis", "private")
    assert db.notes()[episode["episode_id"]]["note"] == "private"
    assert "private" not in str(db.list_episodes())


def test_episode_review_does_not_depend_on_whole_match(monkeypatch):
    from vodcoach import llm

    supplied = {}

    def capture(payload, *args):
        supplied.update(payload)
        return "R1"

    monkeypatch.setattr(llm, "_cloud_text", capture)
    finding = {
        "title": "First contact",
        "level": "fact",
        "summary": "R1",
        "metrics": {},
        "alternatives": [],
        "evidence": [],
    }
    assert llm.explain_moment(finding)["text"] == "R1"
    assert "First contact" in supplied["prompt"]


def test_windows_assets_and_restart():
    from pathlib import Path

    assert '"vodcoach/web"' in Path("vodcoach.spec").read_text(encoding="utf8")
    workflow = Path(".github/workflows/build.yml").read_text(encoding="utf8")
    assert "after_upgrade.json" in workflow and "Тест установки VOD" in workflow


def test_hidden_3d_stops_shared_animation_loop():
    from pathlib import Path

    root = Path("tools/cs2-replay-viewer")
    player = (root / "frontend/src/main.ts").read_text(encoding="utf8")
    renderer = (root / "src/lib/renderer/ReplayScene.ts").read_text(encoding="utf8")
    visibility = player.split("function setVisible(", 1)[1].split("window.addEventListener", 1)[0]
    assert "scene.setRendering(active)" in visibility and "pausePlayback()" in visibility
    assert "scene.beforeRender = advancePlayback" in player
    assert "requestAnimationFrame(animationFrame)" not in player
    rendering = renderer.split("setRendering(active: boolean)", 1)[1].split("dispose():", 1)[0]
    assert "cancelAnimationFrame(this.animationFrame)" in rendering
    assert "this.animationFrame = 0" in rendering
    assert "this.beforeRender?.(now)" in renderer


def test_map_covers_served_as_webp(tmp_path):
    from fastapi.testclient import TestClient

    from vodcoach.server import create_app

    with TestClient(create_app(Store(tmp_path / "reports.sqlite"))) as client:
        atlas = client.get("/covers.webp")
        assert atlas.status_code == 200 and atlas.content[8:12] == b"WEBP"
        response = client.get("/mirage.webp")
        assert response.status_code == 200
        assert response.headers["content-type"] == "image/webp"
        assert response.content[:4] == b"RIFF"
        assert response.content[8:12] == b"WEBP"


def test_trade_is_reply_not_original_kill():
    from vodcoach.timeline import decisions

    first = {
        "round": 1,
        "tick": 100,
        "attacker": "x",
        "victim": "a",
        "attacker_side": "CT",
        "victim_side": "T",
        "traded": True,
    }
    reply = {
        "round": 1,
        "tick": 436,
        "attacker": "b",
        "victim": "x",
        "attacker_side": "T",
        "victim_side": "CT",
    }
    report = {
        "steamid": "b",
        "tick_rate": 64,
        "kills": [reply, first],
        "rounds": [{"round": 1, "start_tick": 0, "end_tick": 600}],
    }
    (event,) = decisions(report)
    assert (event["kind"], event["tick"], event["response_seconds"]) == (
        "trade",
        436,
        5.25,
    )
    assert decisions({**report, "steamid": "x"})[0]["kind"] == "opening_win"
    reply["tick"] += 1
    assert not decisions(report)
    reply.update(tick=200, phase="post_round")
    assert not decisions(report)


def test_legacy_trade_recount_preserves_cached_payload(tmp_path):
    import json

    store = Store(tmp_path / "history.sqlite")
    raw = json.dumps(
        {
            "steamid": "p",
            "tick_rate": 64,
            "decisions": [],
            "personal_stats": {"situations": {"trade_kills": 0}},
            "rounds": [
                {
                    "round": 1,
                    "start_tick": 0,
                    "end_tick": 400,
                    "kills": [{"tick": 150, "involves_player": True}],
                }
            ],
            "kills": [
                {
                    "round": 1,
                    "tick": 100,
                    "attacker": "x",
                    "victim": "a",
                    "attacker_side": "CT",
                    "victim_side": "T",
                },
                {
                    "round": 1,
                    "tick": 150,
                    "attacker": "p",
                    "victim": "x",
                    "attacker_side": "T",
                    "victim_side": "CT",
                },
            ],
        }
    )
    store.db.execute(
        "INSERT INTO analyses(match_id,steamid,payload) VALUES('m','p',?)", (raw,)
    )
    result = store.get("m", "p")
    assert result["personal_stats"]["situations"]["trade_kills"] == 1
    assert result["rounds"][0]["kills"][0]["trade_kill"]
    assert store.db.execute("SELECT payload FROM analyses").fetchone()[0] == raw


def test_invalid_round_assignments(tmp_path):
    from fastapi.testclient import TestClient
    from vodcoach.server import create_app

    with TestClient(create_app(Store(tmp_path / "local.db"))) as client:
        for roles in ({"2": "entry"}, {"1": "unknown"}, {"1": "auto"}, []):
            analysis = {"rounds": [{"round": 1}], "round_roles": roles}
            assert client.post("/api/explain-demo", json={"analysis": analysis}).status_code == 422


def test_timeline_bounds_keep_original_indices():
    from vodcoach.timeline import timeline

    result = timeline({
        "rounds": [{"round": 1, "start_tick": 10, "end_tick": 20}],
        "shot_events": [{"round": 1, "tick": t} for t in (9, 20, 21, 10)],
    })
    assert [(e["index"], e["tick"]) for e in result["events"]] == [(3, 10), (1, 20)]
    assert result["diagnostics"]["sources"]["shot_events"] == {
        "indexed": 2, "skipped": 2, "reasons": {"outside_round": 2}
    }


def test_timeline_missing_round_and_tick():
    from vodcoach.timeline import timeline

    result = timeline({
        "rounds": [{"round": 1, "start_tick": 0, "end_tick": 20}],
        "kills": [{"tick": 1}, {"round": 9, "tick": 1}],
        "damage_events": [{"round": 1}, {"round": 1, "tick": False}],
        "grenade_trajectories": [{"round": 1, "points": [{"tick": 0}]}],
    })
    d = result["diagnostics"]
    assert (d["indexed"], d["skipped"]) == (1, 4)
    assert d["sources"]["kills"]["reasons"] == {"missing_round": 1, "unknown_round": 1}
    assert d["sources"]["damage_events"]["reasons"] == {"missing_tick": 1, "invalid_tick": 1}
    assert result["events"][0]["tick"] == 0


def test_timeline_v1_rebuilt_from_saved_sidecar(tmp_path):
    store = Store(tmp_path / "history.sqlite")
    store.save({
        "match_id": "m", "steamid": "1", "player_name": "p", "map_name": "de_nuke",
        "role_used": "rifler", "team_analysis": False, "findings": [], "tick_rate": 64,
        "rounds": [{"round": 1, "start_tick": 10, "end_tick": 100}],
        "timeline": {"version": 1, "events": []},
        "shot_events": [{"round": 1}, {"round": 1, "tick": 74}],
        "observations": [], "postplants": [], "tactical_episodes": [],
    })
    result = store.get("m", "1")["timeline"]
    assert result["version"] == 2 and result["diagnostics"]["skipped"] == 1
    assert result["events"][0]["index"] == 1 and result["events"][0]["timestamp"] == 1
    assert store.get("m", "1")["timeline"] == result
