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
