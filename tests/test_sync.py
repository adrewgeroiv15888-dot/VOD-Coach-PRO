import json

import pytest

from vodcoach.sync import import_bundle


class FakeStore:
    def __init__(self):
        self.saved = []

    def save(self, result, source_path=""):
        self.saved.append((result, source_path))


def _valid_result(match_id="m1"):
    return {
        "match_id": match_id,
        "steamid": "76561198000000001",
        "map_name": "de_mirage",
        "player_name": "Player",
        "role_used": "rifler",
        "team_analysis": False,
        "findings": [],
    }


def test_import_bundle_validates_all_rows_before_saving(tmp_path):
    path = tmp_path / "bundle.json"
    path.write_text(json.dumps({
        "version": 1,
        "analyses": [
            {"result": _valid_result(), "source_path": "match.dem"},
            {"result": {"match_id": "broken"}, "source_path": ""},
        ],
    }), encoding="utf-8")
    store = FakeStore()

    with pytest.raises(ValueError, match=r"analyses\[1\]"):
        import_bundle(store, path)

    assert store.saved == []


def test_import_bundle_rejects_non_object_root_and_invalid_json(tmp_path):
    store = FakeStore()
    path = tmp_path / "bundle.json"
    path.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="JSON-объектом"):
        import_bundle(store, path)

    path.write_text("{", encoding="utf-8")
    with pytest.raises(ValueError, match="некорректный JSON"):
        import_bundle(store, path)


def test_import_bundle_saves_valid_rows(tmp_path):
    path = tmp_path / "bundle.json"
    result = _valid_result()
    path.write_text(json.dumps({
        "version": 1,
        "analyses": [{"result": result, "source_path": "match.dem"}],
    }), encoding="utf-8")
    store = FakeStore()

    assert import_bundle(store, path) == 1
    assert store.saved == [(result, "match.dem")]
