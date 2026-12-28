import json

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
            {"round": 1, "tick": 39, "attacker": "3", "victim": "2"},
            {
                "round": 1,
                "tick": 40,
                "attacker": "2",
                "victim": "1",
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
                "priorities": ["invented"],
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
        assert review().json()["local"]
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
