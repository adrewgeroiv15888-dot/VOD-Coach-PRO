import pytest

from vodcoach.coach_library import CoachLibrary, chunk_transcript, validate_youtube_url


def test_youtube_url_allowlist_rejects_non_youtube_and_plain_http():
    assert "youtube.com" in validate_youtube_url("https://www.youtube.com/watch?v=abc")
    with pytest.raises(ValueError):
        validate_youtube_url("http://youtube.com/watch?v=abc")
    with pytest.raises(ValueError):
        validate_youtube_url("https://youtube.com.evil.example/watch?v=abc")


def test_transcript_chunks_keep_source_timestamps():
    chunks = chunk_transcript(" ".join(["Тактическое решение капитана."] * 30),
        source_id="source", title="Mirage defaults", source_url="https://youtu.be/abc",
        transcript=[{"start": 10, "end": 14, "text": "Контролируйте мид."},
                    {"start": 14, "end": 19, "text": "Не отдавайте пространство бесплатно."}],
        chunk_chars=30)
    assert len(chunks) == 2
    assert chunks[0]["start_seconds"] == 10
    assert chunks[1]["end_seconds"] == 19
    assert chunks[0]["source_url"].startswith("https://")


def test_library_transcript_is_persistent_searchable_and_deletable(tmp_path):
    library = CoachLibrary(tmp_path / "coach.sqlite3", tmp_path / "media")
    result = library.add_transcript(title="Mirage mid control",
        text="На Mirage важно сохранять контроль мида и не отдавать пространство без информации.",
        source_url="https://www.youtube.com/watch?v=abc", tags=["captain_method"])
    assert result["status"] == "ready"
    assert result["chunks"] == 1
    matches = library.search("Mirage контроль мида")
    assert matches and matches[0]["title"] == "Mirage mid control"
    assert library.status()["chunks"] == 1
    assert library.delete_source(result["source_id"]) is True
    assert library.status()["chunks"] == 0


def test_transcript_rejects_empty_or_too_short_content(tmp_path):
    library = CoachLibrary(tmp_path / "coach.sqlite3", tmp_path / "media")
    with pytest.raises(ValueError):
        library.add_transcript(title="Empty", text="коротко")


def test_index_is_idempotent_after_restart(tmp_path):
    from vodcoach.coach_library import CoachLibrary
    args = (tmp_path / "captain.db", tmp_path / "media")
    entry = dict(title="Разбор", text="Mirage контроль центра при выходе через коннектор")
    original = CoachLibrary(*args).add_transcript(**entry)
    reopened = CoachLibrary(*args)
    assert reopened.add_transcript(**entry)["duplicate"]
    found = reopened.search("коннектор")
    assert len(found) == 1
    assert found[0]["source_id"] == original["source_id"]
    assert found[0]["created_at"] > 0 and found[0]["status"] == "ready"
