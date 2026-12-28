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
