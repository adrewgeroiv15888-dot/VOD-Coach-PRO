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
