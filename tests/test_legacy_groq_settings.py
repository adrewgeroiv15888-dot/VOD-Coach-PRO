import json

from vodcoach.settings import Settings


def test_legacy_groq_settings_require_a_new_provider_key(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({
        "ai_provider": "groq",
        "ai_model": "openai/gpt-oss-120b",
        "ai_api_key": "gsk-legacy-secret",
    }), encoding="utf-8")

    settings = Settings(path)

    assert settings.get()["ai_provider"] == "deepseek"
    assert settings.get()["ai_model"] == "deepseek-flash"
    assert settings.get()["ai_api_key"] == ""
    persisted = json.loads(path.read_text(encoding="utf-8"))
    assert persisted["ai_api_key"] == ""
