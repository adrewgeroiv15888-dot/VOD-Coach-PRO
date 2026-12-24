"""Integration tests against a real CS2 demo; skipped when no demo is supplied."""
import gzip
import os
import shutil
import tempfile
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
    before = set(Path(tempfile.gettempdir()).glob("vodcoach_go_*"))
    job = manager.submit("scan", {"path": str(gz)})
    started = time.time()
    while time.time() - started < 180:
        state = manager.get(job.id)
        if state["status"] not in ("running", "cancelling"):
            break
        time.sleep(.1)
    assert state["status"] == "done", state.get("error")
    assert set(Path(tempfile.gettempdir()).glob("vodcoach_go_*")) == before
