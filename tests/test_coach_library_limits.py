import pytest

from vodcoach.coach_library import CoachLibrary


def test_coach_library_limits_heavy_ingest_to_one_active_job(tmp_path):
    library = CoachLibrary(tmp_path / "coach.sqlite3", tmp_path / "media")
    first = {"job_id": "first", "status": "queued", "kind": "video"}
    second = {"job_id": "second", "status": "queued", "kind": "youtube"}

    library._reserve_job(first)
    with pytest.raises(ValueError, match="уже обрабатывает один источник"):
        library._reserve_job(second)

    library._set_job("first", status="ready")
    library._reserve_job(second)
    assert library._jobs["second"]["status"] == "queued"
