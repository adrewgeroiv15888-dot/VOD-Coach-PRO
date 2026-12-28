import gzip
import json
import os

import pytest
from test_development_periods import match

from vodcoach.store import Store
from vodcoach.sync import export_bundle, import_bundle


def setup(path):
    store = Store(path)
    for mid in ("a", "b"):
        store.save(match(mid, map_snapshots=[dict(steamid="p", round=1, tick=50)]))
    task = store.development("p")["groups"][0]["plans"][0]
    return store, task


@pytest.mark.parametrize("fault", ["crc", "manifest", "missing", "race"])
def test_verify_pair_before_mark(tmp_path, monkeypatch, fault):
    store, t = setup(tmp_path / "db")
    args = "p", t["id"], t["snapshot"]
    assert t["pending"] and store.complete_practice(*args, verify_only=True)
    mid = t["proofs"][0]["match_id"]
    path = (
        store.telemetry_dir
        / json.loads(store._proof_row("p", mid)["payload"])["_telemetry_file"]
    )
    raw = bytearray(path.read_bytes())
    stamp = path.stat()
    if fault == "crc":
        raw[-8] ^= 1
        path.write_bytes(raw)
        os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    elif fault == "manifest":
        path.write_bytes(gzip.compress(b'{"map_snapshots":[]}'))
    elif fault == "missing":
        store.save(match(mid, won=True))
    else:
        original = store._validate_pair

        def race(*args):
            checked = original(*args)
            store.save(match(mid))
            return checked

        monkeypatch.setattr(store, "_validate_pair", race)
    assert not store.complete_practice(*args)
    result = store.development("p")
    assert result["matches"][mid]["adr"] == 80 and not result["history"]
    store.close()


def test_transfer_and_backup(tmp_path):
    store, t = setup(tmp_path / "source")
    assert store.complete_practice("p", t["id"], t["snapshot"])
    store.save(match("new", won=True))
    store.save(match("a", "q"))
    store.save(match("a"))
    path = tmp_path / "bundle.json"
    assert export_bundle(store, path, "p") == 3
    assert {
        r["steamid"] for r in json.loads(path.read_text(encoding="utf-8"))["seen"]
    } == {"p"}
    restored = Store(tmp_path / "target")
    restored.save(match("a", "q"))
    assert import_bundle(restored, path) == 3
    with pytest.raises(ValueError):
        import_bundle(restored, path)
    backup = Store(store.backup_to(tmp_path / "backup"))
    for s in (restored, backup):
        (item,) = s.development("p")["history"]
        assert item["after"]["matches"] == 1
        assert not s.development("q")["history"]
        e = next(e for e in item["proofs"] if e["match_id"] == "b")
        assert s.development_proof(
            "p", "b", e["revision"], e["kind"], e["round"], e["tick"]
        )
        s.save(match("b"))
        s.save(match("fresh", won=True))
        assert s.development("p")["history"][0]["after"]["matches"] == 2
        s.close()
    store.close()


def test_v1_real_store_and_conflicting_insert(tmp_path):
    source = tmp_path / "legacy.json"
    data = {"version": 1, "analyses": [{"result": match("a")}]}
    source.write_text(json.dumps(data), encoding="utf-8")
    store = Store(tmp_path / "local.db")
    assert import_bundle(store, source) == 1
    assert not store.development("p")["history"]
    data["analyses"].insert(0, {"result": match("b")})
    data["analyses"][1]["result"]["personal_stats"]["adr"] = 999
    source.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError):
        import_bundle(store, source)
    assert (
        store.get("a", "p")["personal_stats"]["adr"] == 80
        and store.get("b", "p") is None
    )
    store.close()
