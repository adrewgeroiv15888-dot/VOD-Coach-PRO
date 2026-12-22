import json
import logging
import sys
import threading

from conftest import make
from test_core import weak_opening_match
from fastapi.testclient import TestClient

from vodcoach import paths
from vodcoach.engine import analyze
from vodcoach.logging_setup import setup_logging
from vodcoach.models import Role
from vodcoach.report import build_markdown, save_report
from vodcoach.server import create_app
from vodcoach.settings import DEFAULTS, Settings
from vodcoach.store import Store


def test_dirs_created_under_home(tmp_path):
    d = paths.ensure_dirs()
    assert all(d[k].is_dir() for k in ("data", "reports", "logs")) and d["home"] == tmp_path / "home"


def test_portable_mode_and_fallback(tmp_path, monkeypatch):
    monkeypatch.delenv("VODCOACH_HOME")
    exe = tmp_path / "app"; exe.mkdir(); (exe / "portable.txt").write_text("")
    monkeypatch.setattr(paths, "exe_dir", lambda: exe)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    d = paths.ensure_dirs()
    assert d["home"] == exe / "VODCoachData" and not d["fallback"]
    # portable dir not writable -> falls back to LOCALAPPDATA
    monkeypatch.setattr(paths, "home_candidates", lambda: [tmp_path / "file.txt" / "x", tmp_path / "local" / "VOD Coach PRO"])
    (tmp_path / "file.txt").write_text("i am a file, not a dir")
    d2 = paths.ensure_dirs()
    assert d2["home"] == tmp_path / "local" / "VOD Coach PRO" and d2["fallback"]


def test_settings_persist_validate_and_recover(tmp_path):
    p = tmp_path / "s.json"
    s = Settings(p); assert s.get() == DEFAULTS
    s.update({"role": "awper", "team_analysis": True, "last_demo": "C:\\a.dem", "bogus": 1, "window_width": "wide"})
    s.update({"faceit_api_key": "faceit-test-key"})
    again = Settings(p).get()
    assert again["role"] == "awper" and again["team_analysis"] is True and again["last_demo"] == "C:\\a.dem"
    assert again["faceit_api_key"] == "faceit-test-key"
    assert "bogus" not in again and again["window_width"] == DEFAULTS["window_width"]
    s.update({"role": "hacker"}); assert Settings(p).get()["role"] == "awper"
    p.write_text("{ not json")
    assert Settings(p).get() == DEFAULTS and list(tmp_path.glob("s.corrupt-*"))


def test_logging_file_and_uncaught_exception_hook(tmp_path):
    path = setup_logging(tmp_path / "logs"); setup_logging(tmp_path / "logs")  # idempotent
    lg = logging.getLogger("vodcoach"); lg.info("hello-log")
    t = threading.Thread(target=lambda: 1 / 0, name="worker"); t.start(); t.join()
    try:
        raise RuntimeError("boom-main")
    except RuntimeError:
        sys.excepthook(*sys.exc_info())
    for h in lg.handlers: h.flush()
    text = path.read_text(encoding="utf-8")
    assert "hello-log" in text and "ZeroDivisionError" in text and "boom-main" in text
    assert sum(1 for h in lg.handlers if getattr(h, "baseFilename", "") == str(path.resolve())) == 1


def test_report_markdown_and_file(tmp_path):
    res = analyze(weak_opening_match(), "1", Role.RIFLER).to_dict()
    md = build_markdown(res)
    assert "[ВЫВОД]" in md and "Альтернативы" in md and "Доказательства" in md
    p = save_report(res, tmp_path); assert p.exists() and p.suffix == ".md"


def test_server_settings_report_and_error_handler(tmp_path):
    store = Store(tmp_path / "s.sqlite")
    app = create_app(store, loader=lambda p: weak_opening_match())
    c = TestClient(app, raise_server_exceptions=False)
    assert c.get("/api/settings").json()["role"] == "auto"
    assert c.put("/api/settings", json={"role": "awper", "last_steamid": "1"}).json()["role"] == "awper"
    assert c.get("/api/settings").json()["last_steamid"] == "1"
    res = analyze(weak_opening_match(), "1", Role.RIFLER).to_dict(); store.save(res, "x.dem")
    r = c.post("/api/report", json={"match_id": res["match_id"], "steamid": "1"}).json()
    assert list((tmp_path / "home" / "reports").glob("*.md")) and r["path"].endswith(".md")
    assert c.post("/api/report", json={"match_id": "zzz", "steamid": "1"}).status_code == 404
    assert c.post("/api/open-folder", json={"name": "../etc"}).status_code == 400
    assert c.post("/api/open-folder", json={"name": "logs"}).status_code == 200
    # unhandled error -> 500 JSON that points to the log, and is written to the log
    setup_logging(tmp_path / "home" / "logs")
    store.db.close()
    bad = c.get("/api/analyses")
    assert bad.status_code == 500 and "vodcoach.log" in bad.json()["detail"]
    assert "Необработанная ошибка" in (tmp_path / "home" / "logs" / "vodcoach.log").read_text(encoding="utf-8")


def test_report_handles_hypotheses_without_probability():
    from test_stage_a_regressions import awp_like
    res = analyze(awp_like(), "1", Role.AWPER, team=True).to_dict()
    assert any(f["level"] == "hypothesis" and f["confidence"] is None for f in res["findings"])
    md = build_markdown(res)
    assert "[ГИПОТЕЗА]" in md and "не оценивается" in md
