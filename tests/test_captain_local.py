import hashlib
import json

import pytest
from fastapi.testclient import TestClient
from test_development_periods import match
from test_pro_knowledge import fake_match

from vodcoach import pro_knowledge
from vodcoach.server import create_app
from vodcoach.store import Store


def test_captain_facts_are_scoped_and_rechecked(tmp_path, monkeypatch):
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path))
    path = tmp_path / "local.db"
    s = Store(path)
    s.save(
        match(
            "m", "1", kills=[{"round": 1, "tick": 50, "attacker": "1", "victim": "2", "phase": "round", "is_duel": True}]
        )
    )
    anchor = {"match_id": "m", "round": 1, "tick": 50, "index": 0}
    card = {
        "title": "Invented",
        "note": "wrong",
        "kind": "fact",
        "category": "principle",
        "steamid": "1",
        "contact": anchor,
    }
    with TestClient(create_app(s, captain_owner=True)) as c:
        for bad in ({"tick": 55}, {"round": 2}, {"index": 2}):
            assert (
                c.post(
                    "/api/captain", json={**card, "contact": {**anchor, **bad}}
                ).status_code
                == 409
            )
        assert c.post("/api/captain", json={**card, "contact": None}).status_code == 422
        uid = c.post("/api/captain", json=card).json()["id"]
        assert c.post(
            "/api/captain",
            json={
                "kind": "hypothesis",
                "steamid": "1",
                "category": "position",
                "position": "Окно",
                "title": "Угол",
                "role": "awper",
                "note": "Проверить отход",
            },
        ).is_success
    s = Store(path)
    with TestClient(create_app(s, captain_owner=True)) as c:
        assert (
            c.get(
                "/api/captain",
                params={
                    "steamid": "1",
                    "position": "окно",
                    "role": "awper",
                    "q": "ОТХОД",
                },
            ).json()["total"]
            == 1
        )
        assert not c.get(
            "/api/captain", params={"steamid": "2", "kind": "hypothesis"}
        ).json()["items"]
        data = c.get("/api/captain?steamid=1&kind=fact").json()
        assert "Invented" not in str(data) and "wrong" not in str(data)
        url = f"/api/captain/{uid}/source"
        assert c.get(url + "?steamid=2").status_code == 404
        assert c.get(url + "?steamid=1").json()["event"]["tick"] == 50
        s.save(match("m", "1"))
        assert c.get(url + "?steamid=1").status_code == 409
        assert (
            c.get("/api/captain?steamid=1&kind=fact").json()["items"][0]["status"]
            == "stale"
        )


def test_reference_opt_in_quality_and_dedup(tmp_path, monkeypatch):
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path))
    app = create_app(Store(tmp_path / "local.db"), captain_owner=True)
    service = app.state.pro_knowledge
    path = service.demo_dir / "one.dem"
    path.write_bytes(b"fixture")
    (service.demo_dir / "two.dem").write_bytes(path.read_bytes())
    calls = []
    monkeypatch.setattr(
        pro_knowledge, "load_demo_go", lambda p: calls.append(p) or fake_match()
    )
    with TestClient(app) as c:
        url = "/api/pro-knowledge/import"
        for args in (
            {"source": "test"},
            {"rights": True},
            {"rights": "yes", "source": "test"},
        ):
            assert c.post(url, json=args).status_code in (400, 422)
        assert not calls
        assert c.post(url, json={"source": "unknown", "rights": True}).is_success
        service._worker.join(3)
        assert len(calls) == 1 and service.status()["job"]["skipped"] == 1
        row = c.get("/api/pro-knowledge/episodes").json()[0]
        source = row["provenance"]
        assert (
            not source["professional_verified"]
            and source["sha256"] == hashlib.sha256(b"fixture").hexdigest()
        )
        card = {
            "category": "concept",
            "kind": "general",
            "title": "test",
            "note": "review",
            "episode_id": row["episode_id"],
        }
        uid = c.post("/api/captain", json=card).json()["id"]
        assert (
            c.get(f"/api/captain/{uid}/source").json()["reference"]["sha256"]
            == source["sha256"]
        )
        path.write_bytes(b"bad")
        bad = fake_match()
        bad.rounds[0].end_tick = 150
        monkeypatch.setattr(pro_knowledge, "load_demo_go", lambda p: bad)
        with pytest.raises(ValueError):
            service._import_reference(path, "test", 1)


def test_private_card_transfer_rebinds_only_selected_reports(tmp_path, monkeypatch):
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path / "profile"))
    store = Store(tmp_path / "one.db")
    store.save(
        match(
            "m", "1", kills=[{"round": 1, "tick": 50, "attacker": "1", "victim": "2", "phase": "round", "is_duel": True}]
        )
    )
    store.save(match("m", "2"))
    request = {"path": str(tmp_path / "one.json"), "steamid": "1"}
    with TestClient(create_app(store, captain_owner=True)) as c:
        uid = c.post(
            "/api/captain",
            json={
                "title": "contact",
                "category": "situation",
                "kind": "fact",
                "steamid": "1",
                "contact": {"match_id": "m", "round": 1, "tick": 50, "index": 0},
            },
        ).json()["id"]
        assert c.post(
            "/api/captain",
            json={
                "title": "foreign",
                "note": "not included",
                "kind": "hypothesis",
                "steamid": "2",
                "category": "position",
            },
        ).is_success
        assert c.post("/api/export", json=request).json() == {"exported": 1}
        assert c.post("/api/export", json=request).status_code == 400
        assert "foreign" not in (tmp_path / "one.json").read_text(encoding="utf-8")
    with TestClient(create_app(Store(tmp_path / "one.db"))) as ordinary:
        target = tmp_path / "ordinary.json"
        assert ordinary.post("/api/export", json={"path": str(target)}).is_success
        assert json.loads(target.read_text(encoding="utf-8"))["cards"] == []
    with TestClient(create_app(Store(tmp_path / "two.db"))) as ordinary:
        response = ordinary.post("/api/import", json=request)
        assert response.status_code == 400 and "Captain Knowledge" in response.text
        assert ordinary.get("/api/analyses").json() == []
    with TestClient(create_app(Store(tmp_path / "two.db"), captain_owner=True)) as c:
        assert c.post("/api/import", json=request).json() == {"imported": 1}
        assert c.post("/api/import", json=request).status_code == 400
        assert (
            c.get(f"/api/captain/{uid}/source?steamid=1").json()["event"]["tick"] == 50
        )
        assert c.get("/api/captain?steamid=2&kind=hypothesis").json()["items"] == []


def test_local_fragment_is_not_a_generated_quote(tmp_path, monkeypatch):
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path))
    with TestClient(create_app(Store(tmp_path / "db"), captain_owner=True)) as c:
        text = "Разбираем тайминг контакта на карте и проверяем расстояние до союзника."
        source = c.post(
            "/api/coach-library/transcript",
            json={"title": "Локальный конспект", "text": text},
        ).json()
        chunk = c.post("/api/coach-library/search", json={"query": "тайминг"}).json()[
            "matches"
        ][0]
        card = {
            "category": "role",
            "kind": "general",
            "title": "Контакт",
            "note": "Мой комментарий",
            "source": "подмена",
            "chunk_id": chunk["chunk_id"],
        }
        uid = c.post("/api/captain", json=card).json()["id"]
        url = f"/api/captain/{uid}/source"
        assert c.get(url).json()["chunk"]["text"] == text
        assert (
            c.get("/api/captain?category=role").json()["items"][0]["source"]
            == "Локальный конспект"
        )
        assert c.delete("/api/coach-library/" + source["source_id"]).is_success
        assert c.get(url).status_code == 409


def test_captain_requires_isolated_owner_app(tmp_path, monkeypatch):
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path))
    app = create_app()
    with TestClient(app, headers={"X-Role": "owner", "X-Admin": "true"}) as client:
        html = client.get("/").text
        assert 'data-captain="off"' in html
        assert "/coach-library.js" not in html
        assert client.get("/Aqviro-logo.png").content.startswith(b"\x89PNG")
        for route in ("/knowledge", "/coach-library.js", "/api/captain",
                      "/api/captain/card/source", "/api/pro-knowledge",
                      "/api/pro-knowledge/episodes", "/api/pro-knowledge/notes",
                      "/api/shared-knowledge", "/api/coach-library"):
            assert client.get(route + "?captain_owner=true").status_code == 404
        for route in ("/api/captain", "/api/pro-knowledge/notes", "/api/coach-library/youtube"):
            assert client.post(route, json={}).status_code == 404
        assert client.delete("/api/captain/card").status_code == 404
        assert not any(path.startswith(("/api/captain", "/api/coach-library",
                                        "/api/pro-knowledge", "/api/shared-knowledge"))
                       for path in app.openapi()["paths"])
    with TestClient(create_app(captain_owner=True)) as client:
        assert "/coach-library.js" in client.get("/knowledge").text
        assert client.get("/coach-library.js").status_code == 200


def test_card_scope_and_history_on_reopening_as_ordinary_process(tmp_path, monkeypatch):
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path))
    path = tmp_path / "synthetic.sqlite"
    store = Store(path)
    store.save(match("m", "1"))
    private, common = "SyntheticPlayerNote", "SyntheticCommonNote"

    def check_reports(client):
        for url in ("/api/analyses", "/api/analyses/m/1"):
            result = client.get(url)
            assert result.is_success
            assert private not in result.text and common not in result.text

    with TestClient(create_app(store, captain_owner=True)) as client:
        for sid, kind, marker in (("1", "observation", private), ("", "general", common)):
            res = client.post("/api/captain", json={
                "steamid": sid, "category": "position", "kind": kind, "title": "Test", "note": marker,
            })
            assert res.is_success
        for sid in ("1", "2", ""):
            cards = client.get("/api/captain", params={"steamid": sid})
            assert (private in cards.text) == (sid == "1")
            assert common in cards.text
        check_reports(client)

    # Negative control only. Real owner processes require isolated data directories.
    with TestClient(create_app(Store(path))) as client:
        assert client.get("/api/captain?steamid=1").status_code == 404
        check_reports(client)
