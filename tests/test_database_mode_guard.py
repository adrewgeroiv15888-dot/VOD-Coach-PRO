from vodcoach.settings import Settings


def test_unimplemented_cloud_database_mode_is_coerced_to_local(tmp_path):
    settings = Settings(tmp_path / "settings.json")
    updated = settings.update({
        "database_mode": "cloud",
        "cloud_database_url": "https://db.example.invalid",
    })

    assert updated["database_mode"] == "local"
    assert updated["cloud_database_url"] == ""
