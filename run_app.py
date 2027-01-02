"""Entry point of the packaged app.
  zequant.exe                              -> GUI (normal use)
  zequant.exe --selftest out.json [--expect-frozen]   -> verifies the bundle (used by CI)"""
import json
import logging
import multiprocessing
import sys
import tempfile
import threading
import time
from pathlib import Path


def selftest(out: str, expect_frozen: bool) -> int:
    import os
    home = Path(tempfile.mkdtemp(prefix="vc_selftest_"))
    os.environ["VODCOACH_HOME"] = str(home)
    r = {"frozen": bool(getattr(sys, "frozen", False)), "executable": sys.executable, "python": sys.version.split()[0]}
    try:
        from vodcoach import __version__, parser
        from vodcoach.logging_setup import setup_logging
        from vodcoach.paths import ensure_dirs
        from vodcoach.settings import Settings
        r["version"] = __version__
        dirs = ensure_dirs()
        r["dirs_created"] = all((dirs[k]).is_dir() for k in ("data", "reports", "logs"))
        logp = setup_logging(dirs["logs"])
        logging.getLogger("vodcoach").info("selftest")
        for handler in logging.getLogger("vodcoach").handlers:
            handler.flush()
        r["log_written"] = logp.exists() and "selftest" in logp.read_text(encoding="utf-8")
        st = Settings(dirs["home"] / "settings.json"); st.update({"role": "awper", "team_analysis": True})
        r["settings_persist"] = Settings(dirs["home"] / "settings.json").get()["role"] == "awper"
        bad = home / "bad.dem"; bad.write_bytes(b"not a demo" * 20)
        try:
            parser.load_demo(bad); r["go_parser_rejects_garbage"] = False
        except parser.DemoParseError as e:
            r["go_parser_rejects_garbage"] = "демка не прочитана" in str(e).lower()
        import socket
        import urllib.request

        import uvicorn

        from vodcoach.server import create_app
        s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
        srv = uvicorn.Server(uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_config=None))
        server_thread = threading.Thread(target=srv.run, daemon=True, name="selftest-uvicorn")
        server_thread.start()
        for _ in range(100):
            if srv.started: break
            time.sleep(0.1)
        base = f"http://127.0.0.1:{port}"
        with urllib.request.urlopen(base + "/", timeout=5) as response:
            html = response.read().decode()
        with urllib.request.urlopen(base + "/Aqviro-logo.png", timeout=5) as response:
            r["ui_served"] = (
                "<title>Aqviro — Match Intelligence</title>" in html
                and 'src="/Aqviro-logo.png"' in html
                and response.read().startswith(b"\x89PNG\r\n\x1a\n")
            )
        r["api_settings"] = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/settings", timeout=5).read())["role"] == "awper"
        srv.should_exit = True
        server_thread.join(timeout=10)
        if server_thread.is_alive():
            raise RuntimeError("Selftest API server did not shut down cleanly")
        # real worker process (spawn) - the path used by the GUI; in a frozen EXE this exercises multiprocessing.freeze_support
        from vodcoach.jobs import JobManager
        from vodcoach.store import Store
        mgr = JobManager(Store(Path(tempfile.mkdtemp()) / "j.sqlite"), dirs, mode="process")
        job = mgr.submit("scan", {"path": str(bad)})
        t0 = time.time()
        while time.time() - t0 < 90 and mgr.get(job.id)["status"] in ("running", "cancelling"):
            time.sleep(0.2)
        jr = mgr.get(job.id)
        r["worker_job_status"], r["worker_job_error"] = jr["status"], (jr["error"] or "")[:120]
        r["worker_process_job"] = jr["status"] == "error" and "демка не прочитана" in (jr["error"] or "").lower()
    except Exception as e:  # noqa: BLE001 - top-level GUI boundary must show unexpected startup failures
        import traceback
        r["error"] = f"{type(e).__name__}: {e}"; r["trace"] = traceback.format_exc()
    checks = ["dirs_created", "log_written", "settings_persist", "go_parser_rejects_garbage", "ui_served", "api_settings",
              "worker_process_job"]
    r["ok"] = all(r.get(k) for k in checks) and "error" not in r and (r["frozen"] or not expect_frozen)
    Path(out).write_text(json.dumps(r, indent=2), encoding="utf-8")
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    multiprocessing.freeze_support()
    if len(sys.argv) >= 3 and sys.argv[1] == "--selftest":
        sys.exit(selftest(sys.argv[2], "--expect-frozen" in sys.argv))
    from vodcoach.__main__ import main
    sys.exit(main(sys.argv[1:]))
