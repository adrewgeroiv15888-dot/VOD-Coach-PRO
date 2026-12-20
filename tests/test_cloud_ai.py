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


def test_gemini_uses_server_side_key_and_selected_model(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["api_key"] = request.get_header("X-goog-api-key")
        captured["body"] = json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        return Response({"candidates": [{"content": {"parts": [{"text": "Разбор готов."}]}}]})

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen)
    result = llm._cloud_text(
        {"system": "Ты тренер.", "prompt": "Разбери эпизод.", "generationConfig": {"temperature": 0.2}},
        "secret-test-key", "gemini-3.8-flash", 90,
    )
    assert result == "Разбор готов."
    assert captured["url"] == "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent"
    assert captured["api_key"] == "secret-test-key"
    assert captured["body"]["systemInstruction"]["parts"][0]["text"] == "Ты тренер."
    assert captured["body"]["contents"][0]["parts"][0]["text"] == "Разбери эпизод."
    assert captured["timeout"] == 90


def test_gemini_requires_api_key():
    with pytest.raises(RuntimeError, match="Google AI Studio"):
        llm._cloud_text({"system": "", "prompt": ""}, "", "gemini-3.8-flash", 10)


def test_blank_settings_form_does_not_erase_saved_cloud_key(tmp_path):
    settings = Settings(tmp_path / "settings.json")
    settings.update({"ai_api_key": "secret", "ai_model": "gemini-3.8-flash"})
    settings.update({"ai_api_key": "", "ai_model": "gemini-3.8-flash"})
    assert settings.get()["ai_api_key"] == "secret"
