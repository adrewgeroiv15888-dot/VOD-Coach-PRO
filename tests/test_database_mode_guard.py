from vodcoach.settings import Settings


def test_unimplemented_cloud_database_mode_is_coerced_to_local(tmp_path):
    settings = Settings(tmp_path / "settings.json")
    updated = settings.update({
        "database_mode": "cloud",
        "cloud_database_url": "https://db.example.invalid",
    })

    assert updated["database_mode"] == "local"
    assert updated["cloud_database_url"] == ""



def test_selected_database_path_is_preserved(tmp_path):
    settings = Settings(tmp_path / "settings.json")
    chosen = str(tmp_path / "custom" / "vodcoach.sqlite")
    updated = settings.update({"database_path": chosen})
    assert updated["database_path"] == chosen
    reloaded = Settings(tmp_path / "settings.json")
    assert reloaded.get()["database_path"] == chosen
