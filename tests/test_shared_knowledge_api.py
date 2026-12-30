from fastapi.testclient import TestClient
from vodcoach.server import create_app
from vodcoach.store import Store


def test_shared_knowledge_api_import_search_and_contribution(tmp_path, monkeypatch):
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path / "home"))
    client=TestClient(create_app(Store(tmp_path/"store.sqlite"), captain_owner=True))
    assert client.get("/api/shared-knowledge").json()["matches"]==0
    corpus={"schema_version":1,"matches":[{"source":"HLTV","source_match_id":"hltv-1",
        "map":"de_mirage","rounds":[{"kind":"round_context","map":"de_mirage",
        "alive":{"ct_alive_estimate":4,"t_alive_estimate":3}}]}]}
    imported=client.post("/api/shared-knowledge/import",json=corpus)
    assert imported.status_code==200 and imported.json()["imported"]==1
    found=client.post("/api/shared-knowledge/similar",
        json={"context":{"map":"de_mirage","alive_diff":1}})
    assert found.status_code==200 and found.json()["matches"]
    episode={"kind":"round_context","map":"de_mirage","team":"Private Team",
             "source_file":"C:/private/match.dem"}
    denied=client.post("/api/shared-knowledge/contribute",
        json={"match_id":"mine","episodes":[episode],"consent":False})
    assert denied.status_code==400
    allowed=client.post("/api/shared-knowledge/contribute",
        json={"match_id":"mine","episodes":[episode],"consent":True})
    assert allowed.status_code==200
    assert allowed.json()["requires_review"] is True
    assert "team" not in allowed.json()["rounds"][0]
