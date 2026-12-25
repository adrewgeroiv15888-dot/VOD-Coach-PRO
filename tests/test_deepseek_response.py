import json

import pytest

from vodcoach import llm


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.payload


def test_deepseek_empty_content_reports_token_limit(monkeypatch):
    payload = {
        "choices": [{
            "message": {"role": "assistant", "content": ""},
            "finish_reason": "length",
        }],
        "usage": {"prompt_tokens": 12000, "completion_tokens": 4096},
    }
    captured = []
    def fake_urlopen(request, **_kwargs):
        captured.append(json.loads(request.data.decode("utf-8")))
        return FakeResponse(payload)

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen)

    with pytest.raises(RuntimeError, match="исчерпал max_tokens"):
        llm._cloud_text(
            {"system": "coach", "prompt": "review", "max_output_tokens": 4096},
            "test-key",
            "deepseek-flash",
            1,
            "deepseek",
        )
    assert captured[0]["thinking"] == {"type": "disabled"}
    assert captured[0]["max_tokens"] == 4096


def test_deepseek_content_filter_is_not_reported_as_missing_text(monkeypatch):
    payload = {
        "choices": [{
            "message": {"role": "assistant", "content": ""},
            "finish_reason": "content_filter",
        }],
    }
    monkeypatch.setattr(
        llm.urllib.request,
        "urlopen",
        lambda *_args, **_kwargs: FakeResponse(payload),
    )

    with pytest.raises(RuntimeError, match="отфильтровал ответ"):
        llm._cloud_text(
            {"system": "coach", "prompt": "review"},
            "test-key",
            "deepseek-flash",
            1,
            "deepseek",
        )


def test_deepseek_text_content_is_returned(monkeypatch):
    payload = {
        "choices": [{
            "message": {"role": "assistant", "content": "Разбор готов."},
            "finish_reason": "stop",
        }],
    }
    monkeypatch.setattr(
        llm.urllib.request,
        "urlopen",
        lambda *_args, **_kwargs: FakeResponse(payload),
    )

    assert llm._cloud_text(
        {"system": "coach", "prompt": "review"},
        "test-key",
        "deepseek-flash",
        1,
        "deepseek",
    ) == "Разбор готов."


def test_full_demo_review_uses_one_bounded_request_for_all_rounds(monkeypatch):
    captured = []

    def fake_cloud_text(payload, *_args, **_kwargs):
        captured.append(payload)
        return "Полный разбор готов."

    monkeypatch.setattr(llm, "_cloud_text", fake_cloud_text)
    rounds = [
        {"round": number, "start_tick": number * 1000, "end_tick": number * 1000 + 500,
         "kills": [], "won": number % 2 == 0}
        for number in range(1, 42)
    ]
    result = llm.explain_demo(
        {"rounds": rounds, "players": {}, "steamid": "1", "player_name": "Test",
         "personal_stats": {}, "map_name": "de_mirage"},
        api_key="test-key", provider="deepseek",
    )

    assert result["text"] == "Полный разбор готов."
    assert result["coverage"]["rounds_total"] == 41
    assert result["coverage"]["rounds_reviewed"] == 41
    assert result["coverage"]["batches"] == 1
    assert len(captured) == 1
    assert '"round_coverage":[1,2,3' in captured[0]["prompt"]
    assert '"round":41' in captured[0]["prompt"]
    assert captured[0]["max_output_tokens"] == 8192


def test_round_roles_in_structured_prompt(monkeypatch):
    captured = []
    monkeypatch.setattr(llm, "_cloud_text", lambda payload, *args: captured.append(payload) or '{"text":"Разбор","priorities":[],"references":[]}')
    llm.explain_demo(
        {"rounds": [{"round": 1, "kills": []}], "players": {}, "steamid": "1",
         "postplants": [{"round": 1, "ct": 3}], "structured_review": True, "round_roles": {"1": "awper"}, "role_used": "entry"},
        api_key="test-key", provider="deepseek",
    )
    assert '"round_roles": {"1": "awper"}' in captured[0]["prompt"]
    assert "round_roles" in captured[0]["system"]
    assert '"postplants": [{"round": 1, "ct": 3}]' in captured[0]["prompt"]


def test_environment_key_is_scoped_to_deepseek(monkeypatch):
    from vodcoach.server import _configured_ai_key

    monkeypatch.setenv("DEEPSEEK_API_KEY", " test-only ")
    assert _configured_ai_key({"ai_provider": "deepseek"}) == "test-only"
    assert _configured_ai_key({"ai_provider": "deepseek", "ai_api_key": "local"}) == "local"
    for provider in ("openai", "ollama"):
        assert not _configured_ai_key({"ai_provider": provider})
