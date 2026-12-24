import json

from fastapi.testclient import TestClient

from vodcoach.server import create_app
from vodcoach.store import Store


def test_player_scoped_development_without_snapshot_io(tmp_path, monkeypatch):
    store = Store(tmp_path / "test.sqlite")
    raw = {
        "steamid": "p",
        "tick_rate": 64,
        "rounds": [
            {
                "round": 1,
                "player_side": "T",
                "won": False,
                "start_tick": 10,
                "end_tick": 800,
            }
        ],
        "kills": [
            {
                "round": 1,
                "tick": 40,
                "attacker": "p",
                "victim": "x",
                "attacker_side": "T",
                "victim_side": "CT",
            }
        ],
        "personal_stats": {
            "deaths": 0,
            "rounds_played": 1,
            "utility": {"utility_damage": 0},
        },
    }
    for mid, sid, data in [
        ("a", "p", json.dumps(raw)),
        ("b", "q", json.dumps(raw)),
        ("bad", "p", "{"),
    ]:
        store.db.execute(
            "INSERT INTO analyses(match_id,steamid,payload) VALUES(?,?,?)",
            (mid, sid, data),
        )
    monkeypatch.setattr(
        store, "_hydrate", lambda *_: (_ for _ in ()).throw(AssertionError())
    )
    with TestClient(create_app(store)) as c:
        summary = c.get("/api/development/p").json()
        assert summary["skipped"] == 1 and list(summary["matches"]) == ["a"]
        item = summary["matches"]["a"]
        assert (
            item["survived"] == 1 and item["utility"] == 0 and item["clutches"] is None
        )
        assert item["outcomes"] == {"CT": [0, 0], "T": [0, 1]}
        assert item["evidence"][0]["kind"] == "lead"
        assert not c.get("/api/development/q").json()["matches"]
