import json

from fastapi.testclient import TestClient

from vodcoach.engine import ANALYSIS_VERSION
from vodcoach.server import create_app
from vodcoach.store import Store


def match(mid, sid="p", won=False, side="CT", **kw):
    other = "T" if side == "CT" else "CT"
    return {
        "match_id": mid,
        "steamid": sid,
        "player_name": sid,
        "analysis_version": ANALYSIS_VERSION,
        "map_name": "de_test",
        "role_used": "entry",
        "team_analysis": False,
        "findings": [],
        "rounds": [
            {
                "round": 1,
                "player_side": side,
                "won": won,
                "start_tick": 10,
                "end_tick": 100,
            }
        ],
        "tick_rate": 64,
        "kills": [
            {
                "round": 1,
                "tick": 50,
                "attacker": sid,
                "victim": "x",
                "attacker_side": side,
                "victim_side": other,
            }
        ],
        "personal_stats": {
            "rounds_played": 1,
            "adr": 80,
            "adr_status": "complete",
            "kills": 1,
            "deaths": 0,
            "opening": {"wins": 1, "attempts": 1},
        },
        **kw,
    }


def test_comparison_and_proof(tmp_path, monkeypatch):
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path / "profile"))
    store = Store(tmp_path / "history.sqlite")
    store.save(match("old", side="T"))
    store.save(match("old", "q"))
    store.save(match("role", role_used="awper"))
    store.save(match("map", map_name="de_else"))
    store.save(
        match(
            "mid",
            personal_stats={
                "adr": 100,
                "adr_status": "partial",
                "opening": {"attempts": 2},
                "utility": {"utility_damage": 0, "utility_damage_known": False},
            },
        )
    )
    store.save(match("new", map_snapshots=[{"tick": 50, "round": 1, "steamid": "p"}]))
    with store.db:
        store.db.execute(
            "UPDATE analyses SET analyzed_at=CASE match_id WHEN 'old' THEN 1 WHEN 'mid' THEN 2 ELSE 3 END"
        )
    with TestClient(create_app(store)) as c:
        series = c.get("/api/development/p").json()
        g = next(
            g
            for g in series["groups"]
            if g["map"] == "de_test" and g["role"] == "entry"
        )
        assert len(series["groups"]) == 3
        assert g["recent"]["ids"] == ["new"] and g["prior"]["ids"] == ["mid", "old"]
        prev = g["prior"]["metrics"]
        assert prev["opening"] == [1, 1, 1] and prev["adr"] == [80, 1]
        assert prev["utility"] is None and prev["firstT"] == [1, 1, 1]
        assert g["recent"]["metrics"]["kd"] == [1, 0, 1]
        assert g["recent"]["metrics"]["firstT"] is None
        row = series["matches"]["new"]
        assert row["telemetry"] == "unverified"
        url = "/api/development/p/proof/new"
        params = {
            "revision": row["revision"],
            "kind": "lead",
            "round_number": 1,
            "tick": 50,
        }
        assert c.get(url, params=params).status_code == 200
        assert c.get(url, params={**params, "tick": 49}).status_code == 409
        payload = json.loads(
            store.db.execute(
                "SELECT payload FROM analyses WHERE match_id='new'"
            ).fetchone()[0]
        )
        path = store.telemetry_dir / payload["_telemetry_file"]
        raw = path.read_bytes()
        path.write_bytes(raw[:-6])
        assert c.get(url, params=params).status_code == 409
        path.write_bytes(raw)
        store.save(match("new"))
        assert c.get(url, params=params).status_code == 409
        assert (
            c.get("/api/development/p").json()["matches"]["new"]["revision"]
            != row["revision"]
        )


def test_projection_outside_writer_lock(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    from vodcoach import development

    store = Store(tmp_path / "history.sqlite")
    store.save(match("one"))
    original = development.project
    with ThreadPoolExecutor(1) as pool:

        def project(report):
            pool.submit(store.save, match("two")).result(timeout=3)
            return original(report)

        monkeypatch.setattr(development, "project", project)
        assert list(store.development("p")["matches"]) == ["one"]
    store.close()


def test_training_repeats_and_reassessment(tmp_path, monkeypatch):
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path / "home"))
    path = tmp_path / "db.sqlite"
    store = Store(path)
    store.save(match("a"))
    store.save(match("a"))
    store.save(match("b", side="T"))
    store.save(match("q", "q"))
    store.save(match("diff", role_used="awper"))
    with TestClient(create_app(store)) as c:

        def plans():
            return [
                p
                for g in c.get("/api/development/p").json()["groups"]
                for p in g["plans"]
            ]

        assert not plans()
        store.save(match("c"))
        (task,) = plans()
        assert {e["match_id"] for e in task["proofs"]} == {"a", "c"}
        assert task["baseline"] == {"hits": 2, "total": 2, "matches": 2, "affected": 2}
        url = "/api/development/p/complete/" + task["id"]
        assert c.post(url.replace("/p/", "/q/")).status_code == 409
        assert c.post(url).is_success and c.post(url).is_success
        assert plans()[0]["done"]
        store.save(match("a"))
        assert plans()[0]["done"] and plans()[0]["id"] == task["id"]
        assert not c.get("/api/development/q").json()["history"]
    store = Store(path)
    with TestClient(create_app(store)) as c:

        def after():
            (item,) = c.get("/api/development/p").json()["history"]
            return item["after"]

        store.save(match("a", won=True))
        store.save(match("b", won=True))
        store.save(match("d", won=True, side="T"))
        store.save(match("e", won=True, map_name="de_else"))
        store.save(match("f", won=True, role_used="awper"))
        store.save(match("g", "q", won=True))
        assert after()["matches"] == 0
        store.save(match("new", won=True))
        assert after()["matches"] == 1 and "lower" not in after()
        store.save(match("new2"))
        assert after() == {
            "matches": 2,
            "hits": 1,
            "total": 2,
            "affected": 1,
            "lower": True,
        }
        assert c.post(url).is_success


def test_spacing_requires_player_death_and_postplant_unique():
    from vodcoach.development import project

    report = match("one")
    report["personal_stats"]["death_reviews"] = [
        {
            "round": 1,
            "tick": 50,
            "trade_status": "untraded",
            "position_context": {
                "snapshot_age_seconds": 0.5,
                "nearest_teammate_distance": 701,
            },
        }
    ]
    plant = {
        "player": "p",
        "alive": True,
        "won": False,
        "tick": 80,
        "round": 1,
        "side": "CT",
    }
    report["postplants"] = [plant, dict(plant), {**plant, "tick": 300}]
    data = project(report)
    assert [e["kind"] for e in data["evidence"]] == ["lead", "after_plant"]
    assert data["opportunities"]["CT"] == {
        "lead": 1,
        "after_plant": 1,
        "spacing": 0,
        "opening_loss": 1,
    }


def test_recurring_uses_distinct_anchored_cohorts(tmp_path):
    from vodcoach.recurring import recurring_patterns
    from vodcoach.training import build_plan

    store = Store(tmp_path / "training.sqlite")
    issue = {
        "key": "opening_duels_weak:CT",
        "is_issue": True,
        "side": "CT",
        "title": "opening",
        "category": "duels",
        "summary": "test",
        "confidence": 0.8,
        "severity": 0.4,
        "level": "hypothesis",
        "evidence": [{"round": 1, "tick": 50}],
    }
    store.save(match("one", findings=[issue, issue]))
    store.save(match("other", "q", findings=[issue]))
    store.save(match("role", role_used="awper", findings=[issue]))
    store.save(match("map", map_name="de_else", findings=[issue]))
    store.save(
        match("wrong", findings=[dict(issue, evidence=[{"round": 1, "tick": 51}])])
    )
    store.save(match("old", analysis_version=1, findings=[issue]))
    data = recurring_patterns(store, "p", min_matches=1)
    assert not data["patterns"] and not build_plan(data)["items"]
    store.save(match("two", findings=[issue]))
    data = recurring_patterns(store, "p")
    (pattern,) = data["patterns"]
    assert pattern["matches_with_issue"] == 2 and pattern["matches_total"] == 3
    assert {e["match_id"] for e in pattern["occurrences"]} == {"one", "two"}
    assert all(e["episodes"][0]["player"] == "p" for e in pattern["occurrences"])
    assert build_plan(data)["items"][0]["occurrences"] == pattern["occurrences"]
    store.close()


def test_real_analyzer_fixture_first_duel_proofs(tmp_path):
    from test_core import _save_n

    store = Store(tmp_path / "analysis.sqlite")
    _save_n(store, 2)
    series = store.development("1")
    task = next(
        t for g in series["groups"] for t in g["plans"] if t["kind"] == "opening_loss"
    )
    assert task["side"] == "T" and task["baseline"]["affected"] == 2
    for e in task["proofs"]:
        report = store.development_proof(
            "1", e["match_id"], e["revision"], e["kind"], e["round"], e["tick"]
        )
        assert any(
            k["tick"] == e["tick"] and k["victim"] == "1" for k in report["kills"]
        )
    store.close()
