import io
import json

import pytest

from vodcoach import llm
from vodcoach.settings import Settings


class Response:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


def test_cloud_text_uses_server_side_bearer_key_and_selected_model(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["authorization"] = request.get_header("Authorization")
        captured["body"] = json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        return Response({"choices": [{"message": {"content": "Разбор готов."}}]})

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen)
    result = llm._cloud_text(
        {"system": "Ты тренер.", "prompt": "Разбери эпизод.", "options": {"temperature": 0.2}},
        "secret-test-key", "gpt-5-mini", 90,
    )
    assert result == "Разбор готов."
    assert captured["url"] == "https://api.openai.com/v1/chat/completions"
    assert captured["authorization"] == "Bearer secret-test-key"
    assert captured["body"]["model"] == "gpt-5-mini"
    assert captured["body"]["messages"][0]["role"] == "system"
    assert captured["timeout"] == 90


def test_cloud_text_requires_api_key():
    with pytest.raises(RuntimeError, match="API-ключ"):
        llm._cloud_text({"system": "", "prompt": ""}, "", "gpt-5-mini", 10)


def test_blank_settings_form_does_not_erase_saved_cloud_key(tmp_path):
    settings = Settings(tmp_path / "settings.json")
    settings.update({"ai_api_key": "secret", "ai_model": "gpt-5-mini"})
    settings.update({"ai_api_key": "", "ai_model": "gpt-5-mini"})
    assert settings.get()["ai_api_key"] == "secret"
