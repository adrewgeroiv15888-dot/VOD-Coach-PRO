"""Stage B1: job manager (separate process), cancellation, single active job, crash/timeout handling, retry,
memory measurement, cache, temp cleanup, SQLite integrity. Process-mode tests spawn REAL worker processes."""
import gzip
import json
import multiprocessing
import os
import tempfile
import threading
import time
from pathlib import Path

import psutil
import pytest
from fastapi.testclient import TestClient

from vodcoach import cache, demo_files, parser
from vodcoach.jobs import JobBusy, JobManager
from vodcoach.paths import ensure_dirs
from vodcoach.perf import PeakMemory
from vodcoach.server import create_app
from vodcoach.store import Store


@pytest.fixture
def env(tmp_path):
    demo = tmp_path / "x.dem"; demo.write_bytes(b"x")
    dirs = ensure_dirs()
    store = Store(tmp_path / "s.sqlite")
    return demo, dirs, store


def mgr(env, spec="fake_loaders:ok", **kw):
    demo, dirs, store = env
    return JobManager(store, dirs, mode="process", loader_spec=spec, **kw)


def wait(m, job, limit=60, until=("done", "error", "cancelled")):
    t = time.time()
    while time.time() - t < limit:
        j = m.get(job.id)
        if j["status"] in until:
            return j
        time.sleep(0.05)
    raise AssertionError(f"timeout, last state {m.get(job.id)}")


def workers():
    """Live children except Python's own multiprocessing resource_tracker helper."""
    out = []
    for c in psutil.Process().children(recursive=True):
        try:
            if "resource_tracker" not in " ".join(c.cmdline()):
                out.append(c)
        except psutil.Error:
            pass
    return out


def test_process_job_scan_then_analyze_saves_to_db_and_reports_perf(env):
    demo, dirs, store = env
    m = mgr(env)
    s = wait(m, m.submit("scan", {"path": str(demo)}))
    assert s["status"] == "done" and len(s["result"]["players"]) == 10 and s["perf"]["peak_rss_mb"] > 0
    a = wait(m, m.submit("analyze", {"path": str(demo), "steamid": "1", "role": "rifler", "team": True}))
    assert a["status"] == "done" and a["perf"]["cache_hit"] is True      # scan already parsed it
    assert a["result"] == {"match_id": a["result"]["match_id"], "steamid": "1", "stored": True}
    assert a["perf"]["total_s"] > 0 and a["perf"]["analyze_s"] >= 0 and a["stage_index"] == 4
    assert store.get(a["result"]["match_id"], "1")["perf"]["peak_rss_mb"] == a["perf"]["peak_rss_mb"]
    assert workers() == []                                                # worker process is gone


def test_cancel_terminates_worker_and_db_stays_intact(env):
    demo, dirs, store = env
    m = mgr(env, "fake_loaders:slow")
    job = m.submit("analyze", {"path": str(demo), "steamid": "1"})
    wait(m, job, until=("running",)); time.sleep(1.0)
    assert len(workers()) == 1
    t = time.time(); assert m.cancel(job.id)
    j = wait(m, job, limit=15)
    assert j["status"] == "cancelled" and time.time() - t < 10 and j["can_retry"]
    assert workers() == []
    assert store.integrity_check() == ["ok"] and store.list_analyses() == []     # nothing half-written
    assert not list((Path(dirs["home"]) / "tmp").glob("job_*"))                   # job work dir removed


def test_manager_accepts_new_job_after_cancel(env):
    demo, _, _ = env
    m = mgr(env, "fake_loaders:slow")
    job = m.submit("scan", {"path": str(demo)}); wait(m, job, until=("running",)); time.sleep(0.5)
    m.cancel(job.id); wait(m, job, limit=15)
    m.loader_spec = "fake_loaders:ok"
    assert wait(m, m.submit("scan", {"path": str(demo)}))["status"] == "done"


def test_only_one_active_job_and_busy_error(env):
    demo, _, _ = env
    m = mgr(env, "fake_loaders:slow")
    first = m.submit("scan", {"path": str(demo)})
    with pytest.raises(JobBusy) as e:
        m.submit("scan", {"path": str(demo)})
    assert e.value.active_id == first.id
    m.cancel(first.id); wait(m, first, limit=15)


def test_worker_crash_is_reported_not_hung(env):
    demo, _, store = env
    m = mgr(env, "fake_loaders:crash")
    t = time.time(); j = wait(m, m.submit("analyze", {"path": str(demo), "steamid": "1"}), limit=30)
    assert j["status"] == "error" and "аварийно" in j["error"] and "3" in j["error"] and time.time() - t < 20
    assert workers() == [] and store.list_analyses() == []


def test_parse_error_message_and_retry(env):
    demo, _, _ = env
    m = mgr(env, "fake_loaders:boom")
    j = m.submit("scan", {"path": str(demo)}); res = wait(m, j)
    assert res["status"] == "error" and "искусственная ошибка разбора" in res["error"] and res["can_retry"]
    again = m.retry(j.id)
    assert again.id != j.id and wait(m, again)["status"] == "error"
    ok_job = mgr(env)  # retry of a successful job is refused
    done = ok_job.submit("scan", {"path": str(demo)}); wait(ok_job, done)
    with pytest.raises(ValueError):
        ok_job.retry(done.id)


def test_watchdog_kills_job_over_time_limit(env):
    demo, _, _ = env
    m = mgr(env, "fake_loaders:slow", max_seconds=2)
    t = time.time(); j = wait(m, m.submit("scan", {"path": str(demo)}), limit=20)
    assert j["status"] == "error" and "превысила лимит" in j["error"] and time.time() - t < 15
    assert workers() == []


def _exercise_memory_worker(tmp_path):
    demo = tmp_path / "memory.dem"
    demo.write_bytes(b"x")
    store = Store(tmp_path / "memory.sqlite")
    manager = mgr((demo, ensure_dirs(), store), "fake_loaders:memhog")
    try:
        job = wait(manager, manager.submit("scan", {"path": str(demo)}), limit=90)
        assert job["status"] == "done", job.get("error")
        assert job["perf"]["peak_rss_mb"] >= 200
        assert psutil.Process().memory_info().rss / 2**20 < 400
    finally:
        manager.shutdown()
        store.close()


def test_peak_memory_is_really_measured(tmp_path):
    # The 400 MiB limit applies to the worker's direct parent. A long-lived
    # pytest process can retain allocator arenas from earlier full DEM parses.
    parent = multiprocessing.get_context("spawn").Process(
        target=_exercise_memory_worker, args=(tmp_path,))
    parent.start()
    parent.join(110)
    if parent.is_alive():
        parent.terminate()
        parent.join(10)
        pytest.fail("memory probe did not finish")
    assert parent.exitcode == 0


def test_peak_memory_sampler_standalone():
    s = PeakMemory(interval=0.01).start()
    block = bytearray(120 * 2**20)
    for i in range(0, len(block), 4096):
        block[i] = 1
    time.sleep(0.1)
    peak = s.stop(); del block
    assert peak >= 120


def test_input_validation(env):
    demo, _, _ = env
    m = mgr(env)
    for kind, spec in (("nope", {"path": "x"}), ("scan", {}), ("analyze", {"path": "x"})):
        with pytest.raises(ValueError):
            m.submit(kind, spec)


# ---------------------------------------------------------------- cache
def test_cache_roundtrip_corruption_and_pruning(tmp_path):
    from fake_loaders import _match
    demo = tmp_path / "a.dem"; demo.write_bytes(b"123")
    cdir = tmp_path / "cache"
    assert cache.load(cdir, str(demo)) is None
    cache.save(cdir, str(demo), _match())
    assert cache.load(cdir, str(demo)).map_name == "de_test"
    entry = next(cdir.glob("*.json"))
    entry.write_text("{broken", encoding="utf-8")                         # corrupt entry -> ignored and removed
    assert cache.load(cdir, str(demo)) is None and not list(cdir.glob("*.json"))
    cache.save(cdir, str(demo), _match())
    old_stat = demo.stat()
    demo.write_bytes(b"321")
    os.utime(demo, ns=(old_stat.st_atime_ns, old_stat.st_mtime_ns))
    assert cache.load(cdir, str(demo)) is None                             # same size/mtime, different contents
    cache.save(cdir, str(demo), _match())
    for i in range(8):
        f = tmp_path / f"d{i}.dem"; f.write_bytes(b"x" * (i + 1)); cache.save(cdir, str(f), _match())
    assert len(list(cdir.glob("*.json"))) == cache.KEEP
    assert not list(cdir.glob("*.pkl"))


def test_parsed_cache_decoders_preserve_exact_values_and_order(tmp_path, monkeypatch):
    from fake_loaders import _match

    demo = tmp_path / "demo.dem"
    demo.write_bytes(b"fixture")
    folder = tmp_path / "cache"
    match = _match()
    match.micro_frames = [
        {"tick": 12345, "steamid": "1", "x": -0.0, "y": 0.10000000000000002, "is_alive": True},
        {"tick": 12345, "steamid": "2", "x": 1.2345678901234567, "y": None, "is_alive": False},
    ]
    match.raw_events = [{"tick": 12345, "source": "тест 🎮", "fields": {"id": 2**64-1}}]
    cache.save(folder, str(demo), match)
    entry = next(folder.glob("*.json"))
    raw = entry.read_bytes()
    expected = json.loads(raw)
    # Installed decoder, standalone parser, and an older one-argument decoder.
    for decoder in (demo_files.from_json, None, lambda data: {}):
        monkeypatch.setattr(demo_files, "from_json", decoder)
        assert json.dumps(demo_files.read_job_json(entry)) == json.dumps(expected)
    assert entry.read_bytes() == raw


def test_parsed_cache_checks_size_and_rejects_trailing_or_partial_json(tmp_path, monkeypatch):
    from fake_loaders import _match

    demo = tmp_path / "demo.dem"
    demo.write_bytes(b"fixture")
    folder = tmp_path / "cache"
    cache.save(folder, str(demo), _match())
    entry = next(folder.glob("*.json"))
    raw = entry.read_bytes()
    with monkeypatch.context() as mp:
        mp.setattr(demo_files, "MAX_JOB_JSON", len(raw)-1)
        mp.setattr(demo_files, "from_json", lambda *a, **kw: pytest.fail("oversized entry was decoded"))
        with pytest.raises(demo_files.DemoSizeLimitError):
            cache.load(folder, str(demo))
    assert entry.is_file()
    for invalid in (raw[:-1], raw + b"{}", raw + b"\xff"):
        entry.write_bytes(invalid)
        assert cache.load(folder, str(demo)) is None
        assert not entry.exists()


# ---------------------------------------------------------------- parser temp cleanup
@pytest.mark.parametrize("invalid", ["version", "schema", "checksum"])
def test_shared_job_reader_preserves_match_cache_guards(tmp_path, invalid):
    from fake_loaders import _match

    demo = tmp_path / "valid.dem"
    demo.write_bytes(b"synthetic")
    folder = tmp_path / "cache"
    cache.save(folder, str(demo), _match())
    entry, = folder.glob("*.json")
    doc = json.loads(entry.read_bytes())
    if invalid == "version":
        doc["header"]["v"] -= 1
    elif invalid == "schema":
        del doc["match"]["micro_frames"]
    else:
        doc["damage_checksum"] = "invalid"
    entry.write_text(json.dumps(doc), encoding="utf-8")
    assert cache.load(folder, str(demo)) is None
    assert not entry.exists()


def test_gz_decompression_leaves_no_temp_files(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    bad = tmp_path / "bad.dem.gz"
    with gzip.open(bad, "wb") as g:
        g.write(b"not a demo" * 100)
    with pytest.raises(parser.DemoParseError):
        parser.load_demo(bad)
    assert not list(tmp_path.glob("vodcoach_*"))                          # old code leaked a decompressed copy


def test_progress_callback_reports_stages(tmp_path):
    stages = []
    bad = tmp_path / "bad.dem"; bad.write_bytes(b"nope" * 50)
    with pytest.raises(parser.DemoParseError):
        parser.load_demo(bad, progress=stages.append)
    assert stages[:2] == ["Подготовка демки", "Парсинг демки (demoinfocs)"]


# ---------------------------------------------------------------- SQLite
def test_concurrent_saves_keep_database_consistent(tmp_path):
    from conftest import kill, make
    from vodcoach.engine import analyze
    from vodcoach.models import Role
    store = Store(tmp_path / "c.sqlite")
    res = analyze(make(2, [kill(1, 10, "1", "6")], {1: "T", 2: "T"}), "1", Role.RIFLER).to_dict()
    errors = []

    def work(n):
        try:
            for i in range(10):
                r = dict(res); r["match_id"] = f"m{n}-{i}"; store.save(r, "x")
                store.list_analyses()
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    ts = [threading.Thread(target=work, args=(n,)) for n in range(6)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert not errors and len(store.list_analyses()) == 60 and store.integrity_check() == ["ok"]


# ---------------------------------------------------------------- API
def test_api_jobs_cancel_retry_busy_and_ui_stays_responsive(tmp_path):
    demo = tmp_path / "x.dem"; demo.write_bytes(b"x")
    c = TestClient(create_app(Store(tmp_path / "s.sqlite"), loader_spec="fake_loaders:slow"))
    jid = c.post("/api/jobs", json={"kind": "scan", "path": str(demo)}).json()["job_id"]
    busy = c.post("/api/jobs", json={"kind": "scan", "path": str(demo)})
    assert busy.status_code == 409 and busy.json()["active_job_id"] == jid
    t = time.time(); assert c.get("/api/system").status_code == 200 and time.time() - t < 3   # UI/API not blocked
    assert c.get("/api/jobs/active").json()["job_id"] == jid
    assert c.post(f"/api/jobs/{jid}/retry").status_code == 409                   # cannot retry a running job
    assert c.post(f"/api/jobs/{jid}/cancel").json()["ok"] is True
    for _ in range(300):
        s = c.get(f"/api/jobs/{jid}").json()
        if s["status"] not in ("running", "cancelling"):
            break
        time.sleep(0.05)
    assert s["status"] == "cancelled" and c.get("/api/jobs/active").json() is None
    assert c.post("/api/jobs", json={"kind": "bogus", "path": str(demo)}).status_code == 400
    assert c.get("/api/jobs/unknown").status_code == 404 and c.post("/api/jobs/unknown/cancel").status_code == 404


def test_stale_workdirs_of_dead_processes_are_purged_live_ones_kept(env):
    demo, dirs, _ = env
    root = Path(dirs["home"]) / "tmp"; root.mkdir(parents=True, exist_ok=True)
    dead = root / "job_999999_abcd1234"; dead.mkdir(); (dead / "big.dem").write_bytes(b"x" * 1000)
    live = root / f"job_{__import__('os').getpid()}_live0000"; live.mkdir()
    m = mgr(env)
    assert not dead.exists() and live.exists()
    live.rmdir()


def test_shutdown_stops_running_worker_and_cleans_up(env):
    demo, dirs, store = env
    m = mgr(env, "fake_loaders:slow")
    job = m.submit("scan", {"path": str(demo)}); wait(m, job, until=("running",)); time.sleep(0.8)
    assert len(workers()) == 1
    t = time.time(); m.shutdown()
    assert m.get(job.id)["status"] == "cancelled" and time.time() - t < 10
    assert workers() == [] and not list((Path(dirs["home"]) / "tmp").glob("job_*"))


def test_export_bundle_uses_store_snapshot_and_roundtrips(tmp_path, monkeypatch):
    from vodcoach.sync import export_bundle, import_bundle
    from conftest import kill, make
    from vodcoach.engine import analyze
    from vodcoach.models import Role

    store = Store(tmp_path / "source.sqlite")
    result = analyze(make(2, [kill(1, 10, "1", "6")], {1: "T", 2: "T"}), "1", Role.RIFLER).to_dict()
    store.save(result, "demo.dem")
    original = store.export_rows
    calls = []
    def tracked_snapshot(**kwargs):
        calls.append(kwargs.get("reader") is not None)
        return original(**kwargs)
    monkeypatch.setattr(store, "export_rows", tracked_snapshot)
    out = tmp_path / "bundle.json"
    assert export_bundle(store, out) == 1
    assert calls == [True]
    target = Store(tmp_path / "target.sqlite")
    assert import_bundle(target, out) == 1
    assert target.get(result["match_id"], "1")["map_name"] == result["map_name"]


def test_disk_and_size_fail_before_cache_or_loader_then_retry(tmp_path, monkeypatch):
    from fake_loaders import _match

    demo = tmp_path / "mine.dem"
    demo.write_bytes(b"synthetic")
    calls = []

    def load(path):
        calls.append(path)
        return _match()

    with TestClient(create_app(Store(tmp_path / "local.db"), loader=load)) as c:
        manager = c.app.state.jobs
        with monkeypatch.context() as mp:
            mp.setattr(demo_files, "DISK_RESERVE", 2**62)
            j = c.post("/api/jobs", json={"path": str(demo), "kind": "scan"}).json()[
                "job_id"
            ]
            state = wait(manager, manager.jobs[j])
            assert state["can_retry"] and "места" in state["error"] and not calls
        with monkeypatch.context() as mp:
            mp.setattr(demo_files, "MAX_DEMO_UNPACKED_BYTES", 3)
            job = manager.retry(j)
            assert "лимит" in wait(manager, job)["error"] and not calls
        assert wait(manager, manager.retry(job.id))["status"] == "done"
        assert calls == [str(demo)]
        assert demo.read_bytes() == b"synthetic"


def test_cancel_during_parent_decode_discards_report(env, monkeypatch):
    from vodcoach import jobs

    demo, _, store = env
    manager = mgr(env)
    entered, release = threading.Event(), threading.Event()

    def pause(path):
        assert path.name == "analysis-result.json"
        entered.set()
        assert release.wait(10)
        return demo_files.read_job_json(path)

    monkeypatch.setattr(jobs, "read_job_json", pause)
    job = manager.submit("analyze", {"path": str(demo), "steamid": "1"})
    try:
        assert entered.wait(60)
        assert manager.cancel(job.id)
    finally:
        release.set()
    assert wait(manager, job)["status"] == "cancelled"
    assert not store.list_analyses()
    retry = manager.retry(job.id)
    assert wait(manager, retry)["status"] == "done"
    assert len(store.list_analyses()) == 1


def test_cancel_before_commit_and_reject_late_cancel(env, monkeypatch):
    from vodcoach.jobs import Job
    from test_store_telemetry import _result

    demo, dirs, store = env
    manager = mgr(env)

    def make_job():
        j = Job("analyze", {"path": str(demo), "steamid": "1"})
        manager.jobs[j.id] = j
        manager.active = j.id
        return j

    job = make_job()
    assert manager.cancel(job.id)
    manager._finish(job, ("done", _result(), {}), 0)
    assert job.status == "cancelled" and not store.list_analyses()
    job = make_job()
    entered = threading.Event()
    release = threading.Event()
    original = store.save

    def paused(*args):
        entered.set()
        assert release.wait(5)
        original(*args)

    monkeypatch.setattr(store, "save", paused)
    thread = threading.Thread(
        target=manager._finish, args=(job, ("done", _result(), {}), 0)
    )
    thread.start()
    try:
        assert entered.wait(5)
        assert not manager.get(job.id)["can_cancel"] and not manager.cancel(job.id)
    finally:
        release.set()
        thread.join(10)
    assert job.status == "done" and len(store.list_analyses()) == 1


def test_preparation_failure_and_worker_start_failure_release_slot(env, monkeypatch):
    demo, dirs, _ = env
    manager = mgr(env)
    with monkeypatch.context() as mp:

        def fail(*args, **kwargs):
            raise OSError("no start")

        mp.setattr(manager._ctx, "Process", fail)
        assert (
            wait(manager, manager.submit("scan", {"path": str(demo)}))["status"]
            == "error"
        )
        assert manager.active_job() is None
        mp.setattr(threading.Thread, "start", fail)
        with pytest.raises(OSError):
            manager.submit("scan", {"path": str(demo)})
    assert manager.active_job() is None
    assert not list(manager.tmp_root.glob("job_*"))
    assert demo.exists()


def test_cached_worker_snapshots_are_job_local_and_cancel_before_save(env, monkeypatch):
    from fake_loaders import _match

    from vodcoach import jobs

    demo, _, store = env
    manager = mgr(env, "fake_loaders:boom")  # A cache miss must not silently pass.
    match = _match()
    match.map_snapshots = [
        {"steamid": "1", "round": 1, "tick": i, "side": "T", "x": float(i), "y": 1.0, "is_alive": True}
        for i in range(2000)
    ]
    cache.save(manager.cache_dir, str(demo), match)
    entered, release = threading.Event(), threading.Event()
    reads = []

    def intercept(path, *, snapshots=None):
        assert snapshots is not None
        reads.append(snapshots)
        if len(reads) == 1:
            entered.set()
            assert release.wait(15)
        elif len(reads) == 2:
            # Valid same-length JSON with the wrong frame must not reach the store.
            with path.open("r+b") as stream:
                stream.seek(snapshots.start)
                frame = stream.read(100)
                assert b'"tick":0' in frame
                stream.seek(snapshots.start)
                stream.write(frame.replace(b'"tick":0', b'"tick":9'))
        return demo_files.read_job_json(path, snapshots=snapshots)

    monkeypatch.setattr(jobs, "read_job_json", intercept)
    first = manager.submit("analyze", {"path": str(demo), "steamid": "1", "role": "rifler"})
    try:
        assert entered.wait(60)
        assert manager.cancel(first.id)
    finally:
        release.set()
    assert wait(manager, first)["status"] == "cancelled"
    assert not store.list_analyses()
    broken = manager.retry(first.id)
    state = wait(manager, broken)
    assert state["status"] == "error" and "Повреждён" in state["error"]
    assert not store.list_analyses() and not list(store.telemetry_dir.iterdir())

    for sid, role in (("1", "rifler"), ("2", "awper"), ("1", "entry")):
        job = manager.submit("analyze", {"path": str(demo), "steamid": sid, "role": role})
        state = wait(manager, job)
        assert state["status"] == "done" and state["perf"]["cache_hit"]
        restored = store.get(match.match_id, sid, revision=job.report_revision)
        assert restored["role_requested"] == role and restored["steamid"] == sid
        assert restored["map_snapshots"] == match.map_snapshots
    assert len(reads) == 5 and len(store.list_analyses()) == 2
    assert len(list(store.telemetry_dir.glob("*.json.gz"))) == 2
    assert store.get(match.match_id, "2")["role_requested"] == "awper"
