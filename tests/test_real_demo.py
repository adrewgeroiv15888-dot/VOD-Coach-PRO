"""Integration tests against a real CS2 demo; skipped when no demo is supplied."""
import gzip
import os
import shutil
import time
from pathlib import Path
from collections import Counter

import pytest

DEMO = Path(os.environ.get("VODCOACH_TEST_DEMO", "/tmp/real.dem"))
pytestmark = pytest.mark.skipif(not DEMO.exists(), reason="real demo not available")


@pytest.fixture(scope="module")
def parsed():
    from vodcoach.parser import load_demo
    return load_demo(DEMO)


def test_no_kill_is_silently_lost(parsed):
    m = parsed
    assert m.raw_kill_count == len(m.kills) + len(m.post_round_kills) + len(m.unassigned_kills)
    assert m.rounds and m.players


def test_round_and_position_data_are_truthfully_reported(parsed):
    m = parsed
    assert m.capabilities.get("positions") is bool(m.map_snapshots)
    assert m.capabilities.get("grenades") is bool(m.grenade_trajectories)
    assert m.capabilities.get("radar_projection") is False or all(
        "radar_x" in row and "radar_y" in row for row in m.map_snapshots
    )


def test_trade_timeline_is_consistent_with_kill_events(parsed):
    from vodcoach.analyzers.context import round_timeline
    m = parsed
    for rd in m.rounds:
        timeline = round_timeline(m, rd.num)
        assert all(item.kill.round == rd.num for item in timeline)
        # Round Review needs all deaths for alive counts, including team kills.
        events = [kill for kill in m.kills if kill.round == rd.num]
        assert [item.kill for item in timeline] == events
        assert [item.kill for item in timeline if item.is_duel] == [kill for kill in events if kill.is_duel]
        assert all(not item.traded and not item.tradeable for item in timeline if not item.is_duel)


def test_opening_duel_counts_match_independent_recount(parsed):
    from vodcoach.engine import analyze
    from vodcoach.models import Role
    m = parsed
    first = {}
    for kill in sorted((k for k in m.kills if k.is_duel), key=lambda k: k.tick):
        first.setdefault(kill.round, kill)
    for sid in m.players:
        expected = [kill for kill in first.values() if sid in (kill.attacker, kill.victim)]
        result = analyze(m, sid, Role.RIFLER)
        attempts = sum(f.metrics["attempts"] for f in result.findings if f.key.startswith("opening_duels_stat"))
        assert attempts == len(expected), sid
        replies = set()
        for rd in m.rounds:
            duels = [k for k in m.kills if k.round == rd.num and k.is_duel]
            for i, kill in enumerate(duels):
                if kill.attacker != sid:
                    continue
                if any(old.attacker == kill.victim and old.victim_side == kill.attacker_side
                       and 0 <= kill.tick - old.tick <= 5.25 * m.tick_rate for old in duels[:i]):
                    replies.add((rd.num, kill.tick))
        report = result.to_dict()
        assert report["personal_stats"]["situations"]["trade_kills"] == len(replies)
        assert {(d["round"], d["tick"]) for d in report["decisions"] if d["kind"] == "trade"} == replies


def test_worker_process_and_cache_on_real_demo(tmp_path, monkeypatch):
    from vodcoach.jobs import JobManager
    from vodcoach.paths import ensure_dirs
    from vodcoach.store import Store
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path / "home"))
    dirs = ensure_dirs()
    manager = JobManager(Store(tmp_path / "real.sqlite"), dirs, mode="process", max_seconds=180)
    def run(kind, spec, limit=180):
        job = manager.submit(kind, spec)
        started = time.time()
        while time.time() - started < limit:
            state = manager.get(job.id)
            if state["status"] not in ("running", "cancelling"):
                return state
            time.sleep(.1)
        raise AssertionError("job did not finish in time")
    scan = run("scan", {"path": str(DEMO)})
    assert scan["status"] == "done", scan.get("error")
    assert scan["perf"]["parser"] == "demoinfocs-golang-v5"
    sid = scan["result"]["players"][0]["steamid"]
    analysis = run("analyze", {"path": str(DEMO), "steamid": sid, "role": "auto", "team": True})
    assert analysis["status"] == "done", analysis.get("error")
    assert analysis["perf"]["cache_hit"] is True


def test_gz_real_demo_works_and_leaves_no_temp_files(tmp_path, monkeypatch):
    from vodcoach.jobs import JobManager
    from vodcoach.paths import ensure_dirs
    from vodcoach.store import Store
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path / "home"))
    dirs = ensure_dirs()
    manager = JobManager(Store(tmp_path / "gz.sqlite"), dirs, mode="process", max_seconds=180)
    gz = tmp_path / "real.dem.gz"
    with DEMO.open("rb") as src, gzip.open(gz, "wb", compresslevel=1) as dst:
        shutil.copyfileobj(src, dst)
    # The worker runs in a spawned process. Give it a private fallback
    # temp root so concurrent imports cannot cause false leak reports.
    fallback = tmp_path / "worker-temp"
    fallback.mkdir()
    for name in ("TMPDIR", "TMP", "TEMP"):
        monkeypatch.setenv(name, str(fallback))
    job = manager.submit("scan", {"path": str(gz)})
    started = time.time()
    while time.time() - started < 180:
        state = manager.get(job.id)
        if state["status"] not in ("running", "cancelling"):
            break
        time.sleep(.1)
    assert state["status"] == "done", state.get("error")
    assert not list(fallback.glob("vodcoach_go_*"))
    assert not list(manager.tmp_root.glob("job_*"))


def test_timeline_provenance_and_clips(parsed):
    from vodcoach.engine import analyze
    player = next(iter(parsed.players))
    data = analyze(parsed, player).to_dict()
    rounds = {r["round"]: r for r in data["rounds"]}
    events = data["timeline"]["events"]
    assert events or not parsed.kills
    assert [(e["round_id"], e["tick"]) for e in events] == sorted(
        (e["round_id"], e["tick"]) for e in events)
    for event in events:
        row = data[event["source"]][event["index"]]
        assert row["round"] == event["round_id"]
        rd = rounds[row["round"]]
        assert rd["start_tick"] <= event["tick"] <= rd["end_tick"]
    from vodcoach.pro_knowledge import extract_episodes
    indexed = {e["round"]: e["postplant"] for e in extract_episodes(parsed, DEMO.name)
               if e["kind"] == "round_context" and e.get("postplant")}
    expected = {e["round"] for e in parsed.bomb_events if e["event_type"] == "planted"
                and e["round"] in rounds and rounds[e["round"]]["start_tick"] <= e["tick"] <= rounds[e["round"]]["end_tick"]}
    assert expected == set(indexed) == {e["round"] for e in data["postplants"]}
    for plant in data["postplants"]:
        assert plant["player"] == player
        assert all(indexed[plant["round"]][key] == plant[key] for key in ("tick", "site", "ct", "t"))
    for clip in data["decisions"]:
        assert clip["player"] == player
        assert clip["start"] <= clip["tick"] <= clip["end"]


@pytest.mark.skipif(DEMO.suffix.lower() != ".dem", reason="cloud requires uncompressed DEM")
def test_cloud_real(tmp_path):
    import secrets
    from fastapi.testclient import TestClient
    from vodcoach.cloud import create_cloud
    from test_service import identity

    with TestClient(create_cloud(tmp_path)) as c:
        auth=identity(c,"account1")
        other=identity(c,"account2")
        with DEMO.open("rb") as f:
            data=c.post('/demos',headers=auth,content=iter(lambda:f.read(1024*1024),b'')).json()
        body=dict(demo=data["demo"])
        assert c.post('/jobs',json=body,headers=other).status_code==404
        for kind in ("scan","analyze"):
            auth["Idempotency-Key"]=secrets.token_hex(16)
            job=c.post('/jobs',json=body,headers=auth).json()['job_id']
            assert job==c.post('/jobs',json=body,headers=auth).json()['job_id']
            assert c.get('/jobs/'+job,headers=other).status_code==404
            for _ in range(240):
                res=c.get('/jobs/'+job,headers=auth).json()
                if res["status"]!="running":break
                time.sleep(1)
            assert res['status']=='done',res.get("error")
            print(kind,res['elapsed_s'],res['perf'].get('cache_hit'))
            if kind=="scan":
                rounds=res["result"]["rounds"]
                body["player"]=res['result']['players'][0]['steamid']
        assert len(c.get('/history',headers=auth).json())==1
        assert c.get('/history',headers=other).json()==[]
        report=c.get('/history/'+res['match_id']+'/'+body["player"],headers=auth).json()
        assert len(report["rounds"])==rounds
        print(len(report["timeline"]["events"]),len(report["decisions"]))
        assert c.get("/usage",headers=auth).json()["analyses"] == 1
        elapsed = c.get("/usage",headers=auth).json()["processing_seconds"]
        assert elapsed >= res["elapsed_s"]
    with TestClient(create_cloud(tmp_path)) as restarted:
        recovered = restarted.get('/jobs/'+job, headers=auth).json()
        assert recovered == res and "path" not in recovered and "result" not in recovered
        assert restarted.get('/jobs/'+job, headers=other).status_code == 404
        assert restarted.get('/usage', headers=auth).json()["processing_seconds"] == elapsed
        assert restarted.get('/usage', headers=other).json()["processing_seconds"] == 0


def test_scoreboard_reconciles_with_live_events(parsed):
    """Check both directions of utility damage and enemy-only combat totals."""
    kills, deaths, assists, damage = Counter(), Counter(), Counter(), Counter()
    for event in parsed.kills:
        rd = parsed.round_by_num(event.round)
        assert not rd.freeze_end_tick or event.tick >= rd.freeze_end_tick
        deaths[event.victim] += 1
        if event.is_duel:
            kills[event.attacker] += 1
            if event.assister:
                assists[event.assister] += 1
    for event in parsed.damage_events:
        fields = event["fields"]
        if event["round"] and {fields["attacker_side"], fields["victim_side"]} == {"T", "CT"}:
            damage[fields["attacker_steamid"]] += fields["dmg_health"]
    stats = parsed.player_stats
    assert stats
    assert sum(p["utility_damage"] for p in stats.values()) == sum(p["utility_damage_taken"] for p in stats.values())
    for sid, player in stats.items():
        assert player["kills"] == kills[sid]
        assert player["deaths"] == deaths[sid]
        assert player["assists"] == assists[sid]
        assert player["total_damage"] == damage[sid]
        if player["rounds_played"]:
            assert player["adr"] == pytest.approx(damage[sid] / player["rounds_played"])
