import os
import time

from vodcoach.store import Store


def test_store_startup_removes_only_stale_unreferenced_telemetry(tmp_path):
    db_path = tmp_path / "vodcoach.sqlite"
    first = Store(db_path)
    orphan = first._telemetry_path("orphan", "1", "f" * 32)
    unrelated = first.telemetry_dir / "personal.json.gz"
    unrelated.write_bytes(b"keep")
    os.utime(unrelated, (1, 1))
    referenced = first.telemetry_dir / "keep.json.gz"
    recent = first.telemetry_dir / "recent.json.gz"
    for path in (orphan, referenced, recent):
        path.write_bytes(b"test")

    first.db.execute(
        "INSERT INTO analyses VALUES(?,?,?,?,?,?,?,?,?)",
        (
            "match",
            "player",
            time.time(),
            "de_mirage",
            "Player",
            "rifler",
            0,
            "",
            '{"_telemetry_file":"keep.json.gz"}',
        ),
    )
    first.db.commit()
    old = time.time() - 3 * 24 * 60 * 60
    os.utime(orphan, (old, old))
    first.close()

    second = Store(db_path)
    try:
        assert not orphan.exists()
        assert unrelated.read_bytes() == b"keep"
        assert referenced.exists()
        assert recent.exists()
    finally:
        second.close()
