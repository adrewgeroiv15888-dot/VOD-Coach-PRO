from fastapi.testclient import TestClient

from vodcoach.server import create_app
from vodcoach.store import Store


def test_coach_library_api_accepts_transcript_and_searches(tmp_path):
    client = TestClient(create_app(Store(tmp_path / "store.sqlite"), captain_owner=True))
    status = client.get("/api/coach-library")
    assert status.status_code == 200
    assert status.json()["chunks"] == 0
    response = client.post("/api/coach-library/transcript", json={
        "title": "Mirage IGL review",
        "text": "На Mirage важно сохранять контроль мида и не отдавать пространство без информации.",
        "source_url": "https://www.youtube.com/watch?v=abc",
        "tags": ["captain_method"],
    })
    assert response.status_code == 200
    source_id = response.json()["source_id"]
    search = client.post("/api/coach-library/search", json={"query": "Mirage контроль мида"})
    assert search.status_code == 200
    assert search.json()["matches"][0]["source_id"] == source_id
    assert client.delete(f"/api/coach-library/{source_id}").json()["deleted"] is True


def test_coach_library_rejects_non_youtube_urls(tmp_path):
    client = TestClient(create_app(Store(tmp_path / "store.sqlite"), captain_owner=True))
    response = client.post("/api/coach-library/youtube", json={"url": "https://example.com/video"})
    assert response.status_code == 400


def test_moment_library_requires_explicit_consent(tmp_path, monkeypatch):
    from vodcoach import llm
    calls = []

    def capture(finding, **kwargs):
        calls.append(finding["coach_method_references"])
        return {"text": "OK"}

    monkeypatch.setattr(llm, "explain_moment", capture)
    with TestClient(create_app(Store(tmp_path / "store.sqlite"), captain_owner=True)) as client:
        assert client.post("/api/coach-library/transcript", json={
            "title": "Local", "text": "Mirage контроль карты и выход на точку A при поддержке"
        }).is_success
        body = {"finding": {"title": "Mirage", "map_name": "Mirage"}}
        assert client.post("/api/explain-moment", json=body).json()["context_sources"] == []
        assert calls == [[]]
        assert client.put("/api/settings", json={"coach_context_enabled": True}).is_success
        assert client.post("/api/explain-moment", json=body).json()["context_sources"] == ["Local"]
        assert calls[-1][0]["source_title"] == "Local"
