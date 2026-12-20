import time

from fastapi.testclient import TestClient
from conftest import kill, make
from test_core import awp_match, weak_opening_match

from vodcoach.server import create_app
from vodcoach.store import Store


def wait(c, jid):
    for _ in range(100):
        j = c.get(f"/api/jobs/{jid}").json()
        if j["status"] != "running":
            return j
        time.sleep(0.05)
    raise AssertionError("job timeout")


def client(tmp_path, match):
    return TestClient(create_app(Store(tmp_path / "s.sqlite"), loader=lambda p: match))


def test_full_api_flow(tmp_path):
    f = tmp_path / "x.dem"; f.write_bytes(b"x")
    c = client(tmp_path, weak_opening_match())
    assert c.get("/").status_code == 200 and "VOD" in c.get("/").text
    library = c.get("/api/grenade-lineups")
    assert library.status_code == 200
    lineups = library.json()["lineups"]
    assert len(lineups) >= 400
    assert {x["map"] for x in lineups} >= {"de_mirage", "de_anubis", "de_nuke"}
    assert all(len(x["start"]) == 3 and len(x["target"]) == 3 and len(x["landing"]) == 3 for x in lineups)
    scan = wait(c, c.post("/api/scan", json={"path": str(f)}).json()["job_id"])
    assert scan["status"] == "done" and len(scan["result"]["players"]) == 10
    job = wait(c, c.post("/api/analyze", json={"path": str(f), "steamid": "1", "role": "rifler", "team": True}).json()["job_id"])
    assert job["status"] == "done" and job["result"]["team_analysis"] is True
    mid = job["result"]["match_id"]
    assert c.get(f"/api/analyses/{mid}/1").json()["steamid"] == "1"
    assert len(c.get("/api/analyses").json()) == 1
    assert c.get("/api/plan/1").json()["items"] == []  # one match -> no recurring pattern, honestly empty
    assert c.get("/api/system").json()["version"]
    assert c.delete(f"/api/analyses/{mid}/1").json()["ok"]
    assert c.get(f"/api/analyses/{mid}/1").status_code == 404


def test_errors_are_reported_not_swallowed(tmp_path):
    f = tmp_path / "x.dem"; f.write_bytes(b"x")
    c = client(tmp_path, weak_opening_match())
    j = wait(c, c.post("/api/analyze", json={"path": str(f), "steamid": "nope"}).json()["job_id"])
    assert j["status"] == "error" and "nope" in j["error"]
    assert c.post("/api/explain", json={"finding": {}, "url": "http://127.0.0.1:9"}).status_code == 503
