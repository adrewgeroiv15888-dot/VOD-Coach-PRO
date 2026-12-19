"""Integration tests on a REAL CS2 demo. Skipped when the file is absent (the demo is not shipped with the repo).
Set VODCOACH_TEST_DEMO=path\\to\\demo.dem. Verified so far only with test_demo.dem (de_mirage, 10 rounds, Valve server) - NOT a FACEIT demo."""
import os
from collections import Counter
from pathlib import Path

import pytest

DEMO = Path(os.environ.get("VODCOACH_TEST_DEMO", "/tmp/real.dem"))
pytestmark = pytest.mark.skipif(not DEMO.exists(), reason="real demo not available")


@pytest.fixture(scope="module")
def parsed():
    from awpy import Demo
    from vodcoach import parser
    return parser.load_demo(DEMO), Demo(str(DEMO))


def test_no_kill_is_silently_lost(parsed):
    m, d = parsed
    assert m.raw_kill_count == d.kills.height == len(m.kills) + len(m.post_round_kills) + len(m.unassigned_kills)
    assert any("после конца раунда" in w for w in m.warnings) and any("вне окон раундов" in w for w in m.warnings)


def test_unknown_freeze_end_of_last_round_is_reported(parsed):
    m, _ = parsed
    assert m.rounds[-1].freeze_end_tick is None
    assert any("freeze_end_tick неизвестен" in w for w in m.warnings)


def test_trade_detection_matches_awpy_flag(parsed):
    from vodcoach.analyzers.context import round_timeline
    m, d = parsed
    awpy = {(r["tick"], str(r["victim_steamid"])): bool(r["victim_traded"]) for r in d.kills.to_dicts()}
    mine = {(c.kill.tick, c.kill.victim): c.traded for r in m.rounds for c in round_timeline(m, r.num) if c.is_duel}
    assert mine and all(awpy[k] == v for k, v in mine.items())


def test_opening_duels_match_independent_recount(parsed):
    from vodcoach.engine import analyze
    from vodcoach.models import Role
    m, d = parsed
    R = d.rounds.to_dicts()
    def rn(t): return next((r["round_num"] for r in R if r["start_tick"] <= t <= r["end_tick"]), None)
    K = sorted((k for k in d.kills.to_dicts() if rn(k["tick"]) and k["attacker_side"] != k["victim_side"]), key=lambda k: k["tick"])
    first = {}
    for k in K:
        first.setdefault(rn(k["tick"]), k)
    for sid in m.players:
        att = [(r, k["attacker_steamid"] == int(sid)) for r, k in first.items() if int(sid) in (k["attacker_steamid"], k["victim_steamid"])]
        res = analyze(m, sid, Role.RIFLER)
        got = sum(f.metrics["attempts"] for f in res.findings if f.key.startswith("opening_duels_stat"))
        wins = sum(f.metrics["wins"] for f in res.findings if f.key.startswith("opening_duels_stat"))
        assert (got, wins) == (len(att), sum(w for _, w in att)), sid


def test_team_reconstruction_is_consistent(parsed):
    from vodcoach.analyzers.context import player_side_info
    m, _ = parsed
    observed = {}
    for k in m.kills:
        for s, side in ((k.attacker, k.attacker_side), (k.victim, k.victim_side)):
            if s and side:
                observed.setdefault((k.round, s), side)
    infos = {s: player_side_info(m, s) for s in m.players}
    assert not any(i.conflicts for i in infos.values())
    assert all(infos[s].sides[r] == side for (r, s), side in observed.items())          # never contradicts an observation
    for rd in m.rounds:                                                                    # exactly 5 vs 5 where known
        known = Counter(i.sides[rd.num] for i in infos.values() if rd.num in i.sides)
        assert known.get("T", 0) <= 5 and known.get("CT", 0) <= 5


def test_awp_numbers_match_independent_count(parsed):
    from vodcoach.engine import analyze
    from vodcoach.models import Role
    m, d = parsed
    for sid in m.players:
        res = analyze(m, sid, Role.AWPER)
        summ = next((f for f in res.findings if f.key == "awp_summary"), None)
        if summ is None:
            assert not m.awp_shots.get(sid) and not any(k.attacker == sid and "awp" in k.weapon for k in m.kills)
            continue
        R = d.rounds.to_dicts()
        indep = sum(1 for k in d.kills.to_dicts() if str(k["attacker_steamid"]) == sid and k["weapon"] == "awp"
                    and k["attacker_side"] != k["victim_side"] and any(r["start_tick"] <= k["tick"] <= r["end_tick"] for r in R))
        assert summ.metrics["awp_kills"] == indep


# ------------------------------------------------------------------ Stage B1 on the real demo (production worker-process path)
def _run_job(m, kind, spec, limit=150):
    import time
    job = m.submit(kind, spec)
    t = time.time()
    while time.time() - t < limit:
        j = m.get(job.id)
        if j["status"] not in ("running", "cancelling"):
            return j
        time.sleep(0.1)
    raise AssertionError("job did not finish in time")


@pytest.fixture
def real_mgr(tmp_path):
    from vodcoach.jobs import JobManager
    from vodcoach.paths import ensure_dirs
    from vodcoach.store import Store
    dirs = ensure_dirs()
    return JobManager(Store(tmp_path / "r.sqlite"), dirs, mode="process", max_seconds=140), dirs


def test_real_demo_through_worker_process_with_cache_and_measurements(real_mgr):
    from awpy import Demo
    m, dirs = real_mgr
    scan = _run_job(m, "scan", {"path": str(DEMO)})
    assert scan["status"] == "done" and scan["perf"]["peak_rss_mb"] > 20 and scan["perf"]["awpy_read_s"] > 0
    d = Demo(str(DEMO))
    assert scan["perf"]["rows"]["kills"] == d.kills.height and scan["perf"]["rows"]["players"] == d.players.height
    sid = scan["result"]["players"][0]["steamid"]
    a = _run_job(m, "analyze", {"path": str(DEMO), "steamid": sid, "role": "auto", "team": True})
    assert a["status"] == "done" and a["perf"]["cache_hit"] is True and a["perf"]["total_s"] < scan["perf"]["total_s"]


def test_corrupted_and_truncated_real_demos_fail_cleanly_without_hanging(real_mgr, tmp_path):
    m, dirs = real_mgr
    data = DEMO.read_bytes()
    variants = {"zeroed_50kb": data[:20_000_000] + bytes(50_000) + data[20_050_000:], "truncated_30mb": data[:30_000_000]}
    flipped = bytearray(data)
    import random
    rnd = random.Random(1)
    for _ in range(2000):
        flipped[rnd.randrange(1000, len(flipped))] ^= 0xFF
    variants["flipped_bytes"] = bytes(flipped)
    for name, blob in variants.items():
        f = tmp_path / f"{name}.dem"; f.write_bytes(blob)
        j = _run_job(m, "scan", {"path": str(f)})
        assert j["status"] == "error" and ("демк" in j["error"].lower() or "аварийно" in j["error"]), (name, j["error"])
    assert m.store.list_analyses() == [] and m.store.integrity_check() == ["ok"]


def test_gz_real_demo_works_and_leaves_no_temp_files(real_mgr, tmp_path):
    import glob, gzip, shutil, tempfile
    m, dirs = real_mgr
    gz = tmp_path / "real.dem.gz"
    with open(DEMO, "rb") as s, gzip.open(gz, "wb", compresslevel=1) as dst:
        shutil.copyfileobj(s, dst)
    before = set(glob.glob(os.path.join(tempfile.gettempdir(), "vodcoach_*")))
    j = _run_job(m, "scan", {"path": str(gz)})
    assert j["status"] == "done" and j["result"]["rounds"] == 10
    assert set(glob.glob(os.path.join(tempfile.gettempdir(), "vodcoach_*"))) == before
