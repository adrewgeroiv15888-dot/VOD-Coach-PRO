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
        "secret-test-key", "gemini-3.8-flash", 90, provider="google",
    )
    assert result == "Разбор готов."
    assert captured["url"] == "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent"
    assert captured["api_key"] == "secret-test-key"
    assert captured["body"]["systemInstruction"]["parts"][0]["text"] == "Ты тренер."
    assert captured["body"]["contents"][0]["parts"][0]["text"] == "Разбери эпизод."
    assert captured["timeout"] == 90


def test_gemini_requires_api_key():
    with pytest.raises(RuntimeError, match="API-ключ"):
        llm._cloud_text({"system": "", "prompt": ""}, "", "gemini-3.8-flash", 10, provider="google")


def test_blank_settings_form_does_not_erase_saved_cloud_key(tmp_path):
    settings = Settings(tmp_path / "settings.json")
    settings.update({"ai_api_key": "secret", "ai_provider": "groq", "ai_model": "openai/gpt-oss-120b"})
    settings.update({"ai_api_key": "", "ai_provider": "groq", "ai_model": "openai/gpt-oss-120b"})
    assert settings.get()["ai_api_key"] == "secret"


def test_openai_responses_api_uses_server_side_key_and_selected_model(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["auth"] = request.get_header("Authorization")
        captured["body"] = json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        return Response({"output_text": "Тактический разбор готов."})

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen)
    result = llm._cloud_text(
        {"system": "Ты тренер.", "prompt": "Разбери эпизод."},
        "sk-test-key", "gpt-6.3-astra", 120,
    )
    assert result == "Тактический разбор готов."
    assert captured["url"] == "https://api.openai.com/v1/responses"
    assert captured["auth"] == "Bearer sk-test-key"
    assert captured["body"]["model"] == "gpt-6.3-astra"
    assert captured["body"]["instructions"] == "Ты тренер."
    assert captured["body"]["input"] == "Разбери эпизод."
    assert captured["timeout"] == 120


def test_settings_default_to_claude_and_manual_knowledge_sync(tmp_path):
    settings = Settings(tmp_path / "settings.json")
    assert settings.get()["ai_provider"] == "anthropic"
    assert settings.get()["ai_model"] == "claude-sonnet-4-5"
    assert settings.get()["ollama_model"] == "qwen2.5:7b-instruct"
    assert settings.get()["shared_knowledge_auto_sync"] is False
    assert settings.get()["ai_model"] == "gpt-6.2-sol"


def test_ollama_provider_uses_local_chat_api_without_api_key(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["body"] = json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        return Response({"message": {"content": "Локальный разбор готов."}})

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen)
    result = llm._cloud_text(
        {"system": "Ты тренер.", "prompt": "Разбери эпизод.", "options": {"temperature": 0.2}},
        "", "qwen2.5:7b-instruct", 120, provider="ollama", ollama_url="http://127.0.0.1:11434/",
    )
    assert result == "Локальный разбор готов."
    assert captured["url"] == "http://127.0.0.1:11434/api/chat"
    assert captured["body"]["model"] == "qwen2.5:7b-instruct"
    assert captured["body"]["stream"] is False
    assert captured["body"]["messages"][0]["role"] == "system"
    assert captured["timeout"] == 120



def test_explain_includes_shared_cases_as_reference_only(monkeypatch):
    captured = {}

    def fake_cloud(payload, api_key, model, timeout, provider="groq", ollama_url="http://127.0.0.1:11434"):
        captured["prompt"] = payload["prompt"]
        return "Разбор с историческим контекстом."

    monkeypatch.setattr(llm, "_cloud_text", fake_cloud)
    finding = {
        "title": "Смерть на раннем контакте", "level": "warning",
        "summary": "Проверка тайминга", "metrics": {}, "alternatives": [],
        "map_name": "de_mirage",
        "shared_reference_cases": [{"source": "hltv", "map": "de_mirage",
            "evidence_note": "Исторический пример; не доказательство для текущего эпизода."}]
    }
    result = llm.explain(finding)
    assert result["text"] == "Разбор с историческим контекстом."
    assert "shared_reference_cases" in captured["prompt"]
    assert "не доказательство для текущего эпизода" in captured["prompt"]


def test_shared_knowledge_default_url_uses_existing_corpus_ref(tmp_path):
    settings = Settings(tmp_path / "settings.json")
    assert "/feature/cs2-replay-final-check/research-data/knowledge.json" in settings.get()["shared_knowledge_url"]

def test_anthropic_messages_api_uses_server_side_key_and_model(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["key"] = request.get_header("X-api-key")
        captured["version"] = request.get_header("Anthropic-version")
        captured["body"] = json.loads(request.data.decode("utf-8"))
        return Response({"content": [{"type": "text", "text": "Разбор капитана готов."}]})

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen)
    result = llm._cloud_text({"system": "Ты тренер.", "prompt": "Разбери Mirage."},
        "sk-ant-test", "claude-sonnet-4-5", 60, provider="anthropic")
    assert result == "Разбор капитана готов."
    assert captured["url"] == "https://api.anthropic.com/v1/messages"
    assert captured["key"] == "sk-ant-test"
    assert captured["version"] == "2023-06-01"
    assert captured["body"]["model"] == "claude-sonnet-4-5"
    assert captured["body"]["system"] == "Ты тренер."
