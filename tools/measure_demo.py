"""Measure REAL parsing/analysis performance of a demo through the production job path (separate worker process).
Usage: python tools/measure_demo.py path/to/demo.dem [--runs 5] [--out qa/perf]
Writes a JSON record (machine, file size, per-run timings, peak RSS, leftovers). The demo itself is never copied."""
from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import psutil  # noqa: E402


def wait(mgr, job, limit=600):
    t = time.time()
    while time.time() - t < limit:
        j = mgr.get(job.id)
        if j["status"] not in ("running", "cancelling"):
            return j
        time.sleep(0.05)
    raise TimeoutError("job did not finish")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("demo"); ap.add_argument("--runs", type=int, default=5); ap.add_argument("--out", default="qa/perf")
    ap.add_argument("--crosscheck", action="store_true",
                    help="also benchmark the independent Rust demoparser2 position-data path")
    a = ap.parse_args()
    home = Path(tempfile.mkdtemp(prefix="vc_measure_"))
    os.environ["VODCOACH_HOME"] = str(home)
    from vodcoach.jobs import JobManager
    from vodcoach.paths import ensure_dirs
    from vodcoach.perf import machine_info
    from vodcoach.store import Store
    dirs = ensure_dirs()
    store = Store(dirs["data"] / "m.sqlite")
    mgr = JobManager(store, dirs, mode="process")
    me = psutil.Process()
    tmp_before = set(glob.glob(os.path.join(tempfile.gettempdir(), "vodcoach_*")))
    rec = {"measured_at": datetime.now().isoformat(timespec="seconds"), "machine": machine_info(),
           "demo_file": Path(a.demo).name, "demo_size_mb": round(Path(a.demo).stat().st_size / 2**20, 1), "runs": []}
    first = wait(mgr, mgr.submit("scan", {"path": a.demo}))
    if first["status"] != "done":
        rec["error"] = first["error"]
        print("FAILED:", first["error"]); players = []
    else:
        players = first["result"]["players"]
        rec.update(map=first["result"]["map"], rounds=first["result"]["rounds"], players=len(players),
                   kills_raw=first["result"]["kills_raw"], rows=first["perf"].get("rows"), warnings=len(first["result"]["warnings"]))
        rec["runs"].append({"run": "scan (cold, no cache)", **{k: first["perf"].get(k) for k in
                            ("total_s", "go_parse_s", "normalize_s", "decompress_s", "peak_rss_mb", "cache_hit")}})
    for i in range(a.runs if players else 0):
        shutil.rmtree(dirs["data"] / "cache", ignore_errors=True)       # cold: parse again
        cold = wait(mgr, mgr.submit("analyze", {"path": a.demo, "steamid": players[0]["steamid"], "role": "auto", "team": True}))
        warm = wait(mgr, mgr.submit("analyze", {"path": a.demo, "steamid": players[0]["steamid"], "role": "auto", "team": True}))
        for label, j in (("analyze cold", cold), ("analyze warm (cache hit)", warm)):
            rec["runs"].append({"run": f"{label} #{i + 1}", "status": j["status"], **{k: j["perf"].get(k) for k in
                                ("total_s", "go_parse_s", "normalize_s", "analyze_s", "peak_rss_mb", "cache_hit")},
                                "parent_rss_mb": round(me.memory_info().rss / 2**20)})
    if a.crosscheck:
        if Path(a.demo).suffix.lower() != ".dem":
            rec["rust_crosscheck"] = {"status": "skipped", "reason": "demoparser2 diagnostics currently require an unpacked .dem"}
        else:
            try:
                from vodcoach.replay_crosscheck import diagnose_demo
                started = time.perf_counter()
                rust = diagnose_demo(a.demo)
                rust["wall_s"] = round(time.perf_counter() - started, 4)
                rust["status"] = "ok"
                rec["rust_crosscheck"] = rust
                rec["parser_comparison"] = {
                    "go_rows": rec.get("runs", [{}])[0].get("rows"),
                    "rust_coordinate_rows": rust.get("coordinate_rows"),
                    "note": "The engines expose different row cadences and schemas; row counts are diagnostic, not a parity verdict.",
                }
            except Exception as exc:
                rec["rust_crosscheck"] = {"status": "error", "error": str(exc)}
    rec["leftover_child_processes"] = len(me.children(recursive=True))
    rec["leftover_temp_dirs"] = sorted(set(glob.glob(os.path.join(tempfile.gettempdir(), "vodcoach_*"))) - tmp_before)
    rec["db_integrity"] = store.integrity_check()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    f = out / f"{Path(a.demo).stem}-{datetime.now():%Y%m%d-%H%M%S}.json"
    f.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in rec.items() if k != "runs"}, ensure_ascii=False, indent=1))
    for r in rec["runs"]:
        print(" ", {k: v for k, v in r.items() if v is not None})
    print("saved:", f)
    shutil.rmtree(home, ignore_errors=True)
    return 0 if "error" not in rec else 1


if __name__ == "__main__":
    sys.exit(main())
