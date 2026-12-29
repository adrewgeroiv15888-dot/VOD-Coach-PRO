import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_development_periods import match

from vodcoach.server import create_app
from vodcoach.store import Store
from vodcoach.transfer_recovery import inspect_transfers, staging

# The parent kills only this isolated test worker, never an application process.
WORKER = """
import sys,time
from pathlib import Path
from vodcoach import sync
from vodcoach.store import Store
root=Path(sys.argv[1])
store=Store(root/'profile.db')
point=sys.argv[2]
def stop():
    (root/'ready').touch()
    time.sleep(40)
def progress(phase,done,*_):
    if point=='stage' and done==1:
        stop()
    if point=='before' and phase=='Завершение':
        stop()
publish=sync._publish
def wrapped(*args):
    publish(*args)
    if point=='after':
        stop()
sync._publish=wrapped
sync.import_bundle(store,root/'input.json',progress=progress)
"""


@pytest.mark.parametrize("point", ["stage", "before", "after"])
def test_restart_after_kill(tmp_path, point, monkeypatch):
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path / "local"))
    db = tmp_path / "profile.db"
    s = Store(db)
    s.save(match("old", notes="keep", map_snapshots=[{"round": 1, "tick": 50}]))
    old = next(s.telemetry_dir.iterdir())
    original = old.read_bytes()
    marker = tmp_path / ".transfer-personal"
    marker.mkdir()
    (marker / "note").write_bytes(b"personal")
    source = tmp_path / "input.json"
    source.write_text(
        json.dumps(
            {
                "version": 1,
                "analyses": [
                    {"result": match("new", map_snapshots=[{"round": 1, "tick": 51}])}
                ],
            }
        )
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", WORKER, str(tmp_path), point],
        cwd=Path(__file__).resolve().parents[1],
    )
    try:
        until = time.monotonic() + 12
        while not (tmp_path / "ready").exists() and time.monotonic() < until:
            assert proc.poll() is None
            time.sleep(0.025)
        assert (tmp_path / "ready").exists()
        assert inspect_transfers(s) == []
        assert (s.get("new", "p") is not None) == (point == "after")
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=5)
        s.close()
    files = list(old.parent.iterdir())
    assert len(files) == (1 if point == "stage" else 2)
    if point == "after":
        for path in files:
            os.utime(path, (1, 1))
    other = Store(tmp_path / "foreign.db")
    assert inspect_transfers(other) == []
    other.close()
    recovered = Store(db)
    with TestClient(create_app(recovered)) as client:
        (item,) = client.get("/api/import/recovery").json()["items"]
        assert item["referenced"] == (point == "after")
        folder = tmp_path / item["folder"]
        assert (folder / "transfer.sqlite").is_file()
        assert (recovered.get("new", "p") is not None) == (point == "after")
        result = client.post("/api/import", json={"path": str(source)})
        assert result.status_code == (400 if point == "after" else 200)
        assert recovered.db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert recovered.db.execute("SELECT count(*) FROM analyses").fetchone()[0] == 2
        assert recovered.get("new", "p")["map_snapshots"][0]["tick"] == 51
        assert (
            recovered.get("old", "p")["notes"] == "keep"
            and old.read_bytes() == original
        )
        assert (marker / "note").read_bytes() == b"personal"
        assert folder.is_dir() and all(p.exists() for p in files)


def test_diagnostics_ignore_aliases_and_unmarked_directories(tmp_path):
    store = Store(tmp_path / "profile.db")
    with staging(store) as (folder, _):
        assert not inspect_transfers(store)
        (tmp_path / ".transfer-abcdefgh").mkdir()
        (tmp_path / ".transfer-abcdefgh" / "import.owner").write_bytes(
            (folder / "import.owner").read_bytes() if os.name != "nt" else b"unknown"
        )
        try:
            (tmp_path / ".transfer-symlinks").symlink_to(
                folder, target_is_directory=True
            )
        except OSError:
            pass
        assert not inspect_transfers(store)
    assert not inspect_transfers(store)
    store.close()
