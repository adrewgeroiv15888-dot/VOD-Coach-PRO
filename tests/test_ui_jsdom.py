"""Behavioural UI tests: the real page JavaScript is executed in jsdom against a live server and real worker processes.
This is NOT a visual test (no layout/pixels/browser engine). Skipped if node or tools/uitest/node_modules is missing."""
import json
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest
import uvicorn

from vodcoach.server import create_app
from vodcoach.store import Store

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "tools" / "uitest" / "job_flow.js"
pytestmark = pytest.mark.skipif(not shutil.which("node") or not (ROOT / "tools/uitest/node_modules/jsdom").exists(),
                                reason="node/jsdom not installed (cd tools/uitest && npm install)")


def run(tmp_path, loader_spec, scenario):
    if scenario.startswith("transfer-"):
        demo = tmp_path / "transfer.json"
    else:
        demo = tmp_path / "x.dem"; demo.write_bytes(b"x")
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    server = uvicorn.Server(uvicorn.Config(create_app(Store(tmp_path / "ui.sqlite"), loader_spec=loader_spec, captain_owner=scenario == "ok"),
                                           host="127.0.0.1", port=port, log_config=None))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.1)
    try:
        p = subprocess.run(["node", str(SCRIPT), f"http://127.0.0.1:{port}/", scenario, str(demo)],
                           capture_output=True, text=True, encoding="utf-8", timeout=150, check=False)
    finally:
        server.should_exit = True
    if not p.stdout.strip():
        pytest.fail(f"UI runner exited {p.returncode} without JSON output. stderr:\\n{p.stderr[-8000:]}")
    out = json.loads(p.stdout.strip().splitlines()[-1])
    if p.returncode:
        out["stderr"] = p.stderr[-8000:]
    failed = [c for c in out["checks"] if not c["ok"]]
    if p.returncode != 0 or failed or "fatal" in out:
        pytest.fail(
            f"UI runner failed; failed_checks={failed!r}; "
            f"fatal={out.get('fatal')!r}; stderr={out.get('stderr', '')!r}"
        )
    return out


def test_ui_job_bar_cancel_and_retry_against_real_worker(tmp_path):
    out = run(tmp_path, "fake_loaders:slow", "slow")
    assert len(out["checks"]) >= 8


def test_ui_scan_analyze_and_tabs_against_real_worker(tmp_path):
    out = run(tmp_path, "fake_loaders:ok", "ok")
    hud = next(check for check in out["checks"] if check["name"].startswith("HUD counts both teams"))
    assert "оружие неизвестно" in hud["extra"]
    assert len(out["checks"]) >= 8


@pytest.mark.parametrize("cancel_at", [0, 1], ids=["before-report", "staged-report"])
def test_profile_transfer_cancel_and_retry(tmp_path, monkeypatch, cancel_at):
    from test_development_periods import match
    from test_practice_transfer import legacy_v2

    from vodcoach import server

    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path / "profile"))
    path = tmp_path / "transfer.json"
    old = Store(tmp_path / "source.db")
    for mid in ("ui","deleted"):
        old.save(match(mid))
    task = old.development("p")["groups"][0]["plans"][0]
    assert old.complete_practice("p",task["id"],task["snapshot"])
    old.delete("deleted","p")
    path.write_text(json.dumps(legacy_v2(old)),encoding="utf-8")
    old.close()
    destination = Store(tmp_path / "ui.sqlite")
    destination.save(match("existing"))
    destination.close()
    original = server.import_bundle
    attempts = []
    cancellations = []

    def controlled(*args, progress, cancelled, **kwargs):
        # Bind the barrier at entry. Cancelling before the first staged row
        # must never leave a pending eight-second pause for the next import.
        index = len(attempts)
        attempts.append(None)

        def pause(phase, done, size, total):
            progress(phase, done, size, total)
            if index == 0 and done == cancel_at:
                deadline = time.monotonic() + 8
                while not cancelled() and time.monotonic() < deadline:
                    time.sleep(.025)
                cancellations.append((done, cancelled()))
        count = original(*args, progress=pause, cancelled=cancelled, **kwargs)
        attempts[index] = count
        return count

    monkeypatch.setattr(server, "import_bundle", controlled)
    run(tmp_path, "fake_loaders:ok", f"transfer-{cancel_at}")
    assert cancellations == [(cancel_at, True)]
    assert attempts == [None, 1]


def test_report_context_with_deferred_responses():
    subprocess.run(["node", "--test", str(SCRIPT.with_name("report-context.test.mjs"))],
                   check=True, timeout=60)
