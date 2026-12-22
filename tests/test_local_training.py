from __future__ import annotations

import json

import pytest

from vodcoach.local_training import LocalTrainingData


def test_local_training_store_roundtrip_and_good_export(tmp_path):
    store = LocalTrainingData(tmp_path / "training.sqlite3")
    saved = store.add({
        "category": "movement",
        "evidence": {"round": 4, "tick": 12800, "speed_at_shot": 118.5},
        "coach_output": "Выстрел сделан на высокой скорости; DEM подтверждает движение в момент выстрела.",
        "reviewer_label": "good",
        "rating": 5,
    })
    assert saved["category"] == "movement"
    assert saved["evidence"]["round"] == 4
    assert store.status()["total"] == 1
    exported = store.export_jsonl().splitlines()
    assert len(exported) == 1
    assert json.loads(exported[0])["reviewer_label"] == "good"


def test_local_training_rejects_empty_coach_output(tmp_path):
    store = LocalTrainingData(tmp_path / "training.sqlite3")
    with pytest.raises(ValueError):
        store.add({"category": "spray", "evidence": {}, "coach_output": ""})


def test_local_training_does_not_export_unreviewed_examples(tmp_path):
    store = LocalTrainingData(tmp_path / "training.sqlite3")
    store.add({"category": "aim", "evidence": {}, "coach_output": "Нужна проверка."})
    assert store.status()["total"] == 1
    assert store.export_jsonl() == ""
