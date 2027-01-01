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


def test_local_library_is_never_provider_context(tmp_path, monkeypatch):
    import json
    from test_coach_evidence import report
    from vodcoach import llm, server

    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path))
    monkeypatch.setattr(server, "_configured_ai_key", lambda cfg: "fake")
    marker = "SyntheticCaptainYQ52L78"
    calls = []

    def capture(payload, *args):
        calls.append(payload)
        assert marker not in json.dumps(payload)
        if "references" in payload["system"]:
            return json.dumps({"text": "untrusted prose", "references": [0], "priorities": ["angle"]})
        return "angle"

    monkeypatch.setattr(llm, "_cloud_text", capture)
    store = Store(tmp_path / "store.sqlite")
    saved = dict(report(), map_name="Mirage", tick_rate=10)
    saved["rounds"][0]["freeze_end_tick"] = 20
    store.save(saved)
    finding = dict(title="Mirage", map_name="Mirage", summary="contact", metrics={}, alternatives=[],
                   level="fact", evidence=[])
    request = dict(match_id="m", steamid="1", structured_review=True)
    episode = dict(finding, match_id="m", steamid="1", round=1, metrics={
        "steamid": "1", "tick": 40, "episode": {"player": "1", "round": 1, "tick": 40}})
    for owner in (True, False):
        if not owner:
            store = Store(tmp_path / "store.sqlite")
        with TestClient(create_app(store, captain_owner=owner)) as client:
            if owner:
                assert client.post("/api/coach-library/transcript", json={
                    "title": marker, "text": "Mirage контроль карты и выход на точку A при поддержке " + marker
                }).is_success
                assert client.put("/api/settings", json={"coach_context_enabled": True}).is_success
            lookup = client.post("/api/coach-library/search", json={"query": "Mirage"})
            assert (marker in lookup.text) is owner
            assert lookup.status_code == (200 if owner else 404)
            assert "coachConsent" not in client.get("/").text
            for path, body in [("explain", {"finding": finding}), ("explain-moment", {"finding": finding}),
                               ("explain-moment", {"finding": episode}), ("explain-demo", {"analysis": request})]:
                response = client.post("/api/"+path, json=body)
                assert response.is_success and marker not in response.text and "untrusted prose" not in response.text
                result = response.json()
                assert result["cache_hit"] is (not owner)
                assert not result.get("context_sources")
                if path == "explain-demo":
                    assert "00:02" in result["text"] and result["episodes"][0]["tick"] == 40
                    assert "_clocks" not in result
            assert client.post("/api/explain-demo", json={"analysis": dict(request, personal_stats={})}).status_code == 409
    assert len(calls) == 4
    assert all("называй раунд и tick" not in x["system"] for x in calls)
    saved["rounds"][0]["time_known"] = False
    store = Store(tmp_path / "store.sqlite")
    store.save(saved)
    with TestClient(create_app(store)) as client:
        changed = client.post("/api/explain-demo", json={"analysis": request}).json()
        assert not changed["cache_hit"] and "время неизвестно" in changed["text"]
        assert changed["episodes"][0]["tick"] == 40


def test_legacy_provider_cache_is_not_reused(tmp_path):
    import hashlib
    import json
    import time
    from vodcoach.ai_cache import AICache

    cache = AICache(tmp_path / "synthetic.sqlite")
    for kind in ("demo", "moment", "finding"):
        payload = {"model": "stub"}
        previous = json.dumps({"cache_revision": "ai-coach-cost-v1", "kind": kind, "payload": payload},
                              sort_keys=True, separators=(",", ":"))
        key = hashlib.sha256(previous.encode()).hexdigest()
        with cache._connect() as db:
            db.execute("INSERT INTO ai_responses VALUES (?,?,?)",
                       (key, int(time.time()), '{"text":"SyntheticCaptainYQ52L78"}'))
        assert cache.get_or_compute(kind, payload, lambda: {"text": "new"}) == ({"text": "new"}, False)
        assert cache.get_or_compute(kind, payload, lambda: None) == ({"text": "new"}, True)
