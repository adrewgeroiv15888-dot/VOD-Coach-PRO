import pytest
from vodcoach.shared_knowledge import SharedKnowledge


def test_import_curated_hltv_rounds_and_search(tmp_path):
    service=SharedKnowledge(tmp_path/"shared.sqlite3")
    result=service.import_corpus({"schema_version":1,"matches":[{
        "source":"HLTV","source_match_id":"match-1","map":"de_mirage",
        "rounds":[{"kind":"round_context","map":"de_mirage",
            "alive":{"ct_alive_estimate":4,"t_alive_estimate":3},
            "source_file":"C:/private/demo.dem","team":"Private Team"}]}]})
    assert result["imported"]==1
    assert service.status()["by_source"]=={"hltv":1}
    found=service.search({"map":"de_mirage","alive_diff":1})
    assert found["matches"][0]["similarity"]==1.0
    assert "source_file" not in found["matches"][0]["episode"]
    assert "team" not in found["matches"][0]["episode"]


def test_import_rejects_unknown_schema(tmp_path):
    with pytest.raises(ValueError):
        SharedKnowledge(tmp_path/"shared.sqlite3").import_corpus({"schema_version":99,"matches":[]})


def test_user_contribution_requires_consent_and_anonymizes(tmp_path):
    service=SharedKnowledge(tmp_path/"shared.sqlite3")
    episode={"kind":"round_context","map":"de_ancient","source_file":"C:/Users/me/private.dem",
        "team":"My Team","facts":{"kill_events":[{"attacker":"Alice","victim":"Bob","weapon":"ak47"}]}}
    with pytest.raises(ValueError):
        service.contribute("local-match",[episode],consent=False)
    bundle=service.contribute("local-match",[episode],consent=True)
    safe=bundle["rounds"][0]
    assert safe["facts"]["kill_events"]==[{"weapon":"ak47"}]
    assert "source_file" not in safe and "team" not in safe
    assert bundle["requires_review"] is True
    assert service.status()["pending_contributions"]==1



def test_sync_from_public_raw_corpus(monkeypatch, tmp_path):
    import json
    from vodcoach.shared_knowledge import SharedKnowledge

    payload = {"schema_version": 1, "matches": [{
        "source": "HLTV", "source_match_id": "remote-1", "map": "de_nuke",
        "rounds": [{"kind": "round_context", "map": "de_nuke"}]
    }]}

    class Response:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self, size=-1):
            return json.dumps(payload).encode("utf-8")

    monkeypatch.setattr("urllib.request.urlopen", lambda *args, **kwargs: Response())
    service = SharedKnowledge(tmp_path / "shared.sqlite3")
    result = service.sync_from_url(
        "https://raw.githubusercontent.com/example/project/branch/knowledge.json")
    assert result["imported"] == 1
    assert service.status()["remote_sync"]["status"] == "success"


def test_sync_rejects_non_raw_or_non_https_urls(tmp_path):
    from vodcoach.shared_knowledge import SharedKnowledge

    service = SharedKnowledge(tmp_path / "shared.sqlite3")
    with pytest.raises(ValueError):
        service.sync_from_url("http://example.com/knowledge.json")


def test_contribution_recursively_scrubs_nested_player_identifiers(tmp_path):
    service = SharedKnowledge(tmp_path / "shared.sqlite3")
    episode = {
        "kind": "round_context",
        "victim_last_snapshot": {"steam_id": "76561198000000000", "x": 10, "y": 20},
        "facts": {
            "kill_events": [{
                "attacker_steamid": "76561198000000001",
                "victim_steam_id": "76561198000000002",
                "weapon": "awp",
                "note": "player 76561198000000003",
            }],
            "owner": {"user_id": "private-user", "email": "private@example.com"},
        },
    }

    bundle = service.contribute("76561198000000000", [episode], consent=True)
    safe = bundle["rounds"][0]

    assert bundle["source_match_id"] != "76561198000000000"
    assert len(bundle["source_match_id"]) == 64
    assert safe["victim_last_snapshot"] == {"x": 10, "y": 20}
    assert safe["facts"]["kill_events"] == [{"weapon": "awp", "note": "player [redacted-id]"}]
    assert safe["facts"]["owner"] == {}
