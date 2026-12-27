import gzip
import json
import sqlite3
from contextlib import closing

import pytest
from test_store_telemetry import _result

from vodcoach.paths import ensure_dirs
from vodcoach.profile_upgrade import ProfileError, protect_profile
from vodcoach.server import create_app
from vodcoach.store import Store


def profile():
    dirs = ensure_dirs()
    path = dirs["data"] / "vodcoach.sqlite"
    store = Store(path)
    store.db.execute("PRAGMA wal_autocheckpoint=0")
    for n in range(2):
        store.save(dict(_result(), match_id=f"match-{n}"), "absent.dem")
    settings = dirs["home"] / "settings.json"
    settings.write_text(
        json.dumps(
            {
                "role": "awper",
                "ai_api_key": "secret-fixture",
                "faceit_api_key": "secret-fixture",
                "old_token": "secret-fixture",
            }
        )
    )
    return dirs, store


def test_snapshot_includes_uncheckpointed_rows_and_restore(tmp_path, monkeypatch):
    dirs, store = profile()
    assert (dirs["data"] / "vodcoach.sqlite-wal").stat().st_size > 0
    with closing(sqlite3.connect(dirs["data"] / "pro_knowledge.sqlite3")) as db:
        db.execute("CREATE TABLE private_notes(note TEXT)")
        db.execute("INSERT INTO private_notes VALUES('keep')")
        db.commit()
    with protect_profile(dirs):
        pass
    with protect_profile(dirs):
        pass
    (backup,) = list((dirs["home"] / "backups").iterdir())
    assert "secret-fixture" not in (backup / "settings.json").read_text()
    assert json.loads((backup / "settings.json").read_text())["role"] == "awper"
    with closing(sqlite3.connect(backup / "data/pro_knowledge.sqlite3")) as db:
        assert db.execute("SELECT note FROM private_notes").fetchone() == ("keep",)
    recovered = Store(backup / "data/vodcoach.sqlite")
    for n in range(2):
        mid, sid = f"match-{n}", _result()["steamid"]
        assert recovered.get(mid, sid) == store.get(mid, sid)
    recovered.db.close()
    store.db.close()


@pytest.mark.parametrize(
    "failure", ["missing", "truncated", "wrong_json", "bad_db", "io"]
)
def test_failed_preflight_preserves_profile_and_retries(failure, monkeypatch):
    dirs, store = profile()
    store.db.close()
    path = next(store.telemetry_dir.iterdir())
    original = path.read_bytes()
    db = dirs["data"] / "vodcoach.sqlite"
    db_bytes = db.read_bytes()
    if failure == "missing":
        path.unlink()
    elif failure == "truncated":
        path.write_bytes(original[:30])
    elif failure == "wrong_json":
        path.write_bytes(gzip.compress(b"[]"))
    elif failure == "bad_db":
        db.write_bytes(b"invalid")

    def files():
        return {
            p: p.read_bytes()
            for p in [
                db,
                dirs["home"] / "settings.json",
                *store.telemetry_dir.iterdir(),
            ]
        }

    before = files()
    with monkeypatch.context() as patch:
        if failure == "io":

            def full(*args):
                raise OSError("no space")

            patch.setattr("vodcoach.profile_upgrade.shutil.copyfile", full)
        with pytest.raises(ProfileError, match="backups") as exc:
            create_app()
        assert "secret-fixture" not in str(exc.value)
    assert files() == before
    assert not (dirs["home"] / ".profile-build").exists()
    assert not list((dirs["home"] / "backups").iterdir())
    path.write_bytes(original)
    db.write_bytes(db_bytes)
    with protect_profile(dirs):
        pass
    assert (dirs["home"] / ".profile-build").exists()


def test_custom_db_and_failure_during_startup(tmp_path):
    dirs = ensure_dirs()
    path = tmp_path / "other" / "custom.sqlite"
    store = Store(path)
    store.save(_result())
    store.db.close()
    (dirs["home"] / "settings.json").write_text(
        json.dumps({"database_path": str(path)})
    )
    with pytest.raises(ProfileError, match="backups"), protect_profile(dirs):
        raise RuntimeError("startup failed")
    assert not (dirs["home"] / ".profile-build").exists()
    (backup,) = list((dirs["home"] / "backups").iterdir())
    assert not json.loads((backup / "settings.json").read_text())["database_path"]
    assert (backup / "data/vodcoach.sqlite").is_file() and path.is_file()
