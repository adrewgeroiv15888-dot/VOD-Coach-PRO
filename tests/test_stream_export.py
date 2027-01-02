import errno
import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from test_development_periods import match

from vodcoach import sync
from vodcoach.store import Store


def test_limits_disk_and_own_temporary(tmp_path, monkeypatch):
    s = Store(tmp_path / "data.sqlite")
    s.save(match("a", map_snapshots=[{"round": 1, "tick": 50, "x": "я" * 220000}]))
    target = tmp_path / "history.json"
    unrelated = tmp_path / "history.json.tmp"
    unrelated.write_text("keep")
    calls = []

    def disk(folder, n):
        calls.append(n)
        if len(calls) > 1:
            raise OSError(errno.ENOSPC, "full")

    monkeypatch.setattr(sync, "require_disk", disk)
    with pytest.raises(ValueError, match="места"):
        sync.export_bundle(s, target)
    assert len(calls) == 2 and not target.exists()
    calls.clear()
    monkeypatch.setattr(sync, "MAX_BUNDLE_BYTES", 4096)
    with pytest.raises(ValueError, match="лимит"):
        sync.export_bundle(s, target)
    assert len(calls) == 1
    assert not target.exists() and unrelated.read_text() == "keep"
    assert not list(tmp_path.glob("tmp*"))
    assert s.get("a", "p")["map_snapshots"][0]["x"] == "я" * 220000
    s.close()


def test_writer_bounds_before_write_and_race(tmp_path, monkeypatch):
    s = Store(tmp_path / "data.sqlite")
    s.save(match("a"))
    target = tmp_path / "history.json"
    sizes = []
    with monkeypatch.context() as m:
        data = json.loads(s.db.execute("SELECT payload FROM analyses").fetchone()[0])
        m.setattr(
            sync, "MAX_BUNDLE_BYTES", len(json.dumps(data, separators=(",", ":"))) + 35
        )
        with pytest.raises(ValueError, match="лимит"):
            sync.export_bundle(
                s, target, progress=lambda done, total, size: sizes.append(size)
            )
        assert not target.exists() and max(sizes) <= sync.MAX_BUNDLE_BYTES

    def race(done, total, size):
        if not target.exists():
            target.write_bytes(b"existing")

    with pytest.raises(ValueError, match="существует"):
        sync.export_bundle(s, target, progress=race)
    assert target.read_bytes() == b"existing"
    s.close()


def test_snapshot_can_change_during_export(tmp_path):
    s = Store(tmp_path / "data.sqlite")
    s.save(match("a"))
    target = tmp_path / "history.json"
    with ThreadPoolExecutor(1) as pool:

        def progress(done, total, size):
            if done == 0:
                pool.submit(s.save, match("b")).result(timeout=3)

        with pytest.raises(ValueError, match="изменилась"):
            sync.export_bundle(s, target, progress=progress)
    assert not target.exists()
    updates = []
    assert sync.export_bundle(s, target, progress=lambda *p: updates.append(p)) == 2
    assert updates[-1] == (2, 2, target.stat().st_size)
    assert len(json.loads(target.read_text(encoding="utf-8"))["analyses"]) == 2
    s.close()
