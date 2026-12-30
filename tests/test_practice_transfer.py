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


def legacy_v2(store):
    """3d5601e exported saved references verbatim, including stale revisions."""

    def rows(table):
        order = " ORDER BY seq" if table == "development_seen" else ""
        return [dict(r) for r in store.db.execute("SELECT * FROM " + table + order)]

    return {
        "version": 2,
        "seen": rows("development_seen"),
        "practice": rows("practice_history"),
        "cards": rows("captain_cards"),
        "analyses": store.export_rows(),
    }


@pytest.mark.parametrize(
    "change",
    [
        "replaced",
        "deleted",
        "unchanged",
        "bad_tick",
        "wrong_owner",
        "no_ledger",
        "bad_revision",
        "swapped_revision",
    ],
)
def test_legacy_contacts_and_practice(tmp_path, monkeypatch, change):
    from fastapi.testclient import TestClient

    from vodcoach.server import create_app

    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path / "profile"))
    src = Store(tmp_path / "source")
    with TestClient(create_app(src, captain_owner=True)) as c:
        for mid in ("a", "b"):
            r = match(mid, "1")
            r["kills"][0]["victim"] = "2"
            src.save(r)
        task = src.development("1")["groups"][0]["plans"][0]
        assert src.complete_practice("1", task["id"], task["snapshot"])
        uid = c.post(
            "/api/captain",
            json={
                "steamid": "1",
                "title": "contact",
                "kind": "fact",
                "category": "situation",
                "contact": {"match_id": "b", "round": 1, "tick": 50, "index": 0},
            },
        ).json()["id"]
        if change == "deleted":
            src.delete("b", "1")
        if change == "replaced":
            src.save({**r, "notes": "changed"})
        data = legacy_v2(src)
    if change == "no_ledger":
        data["analyses"] = [
            a for a in data["analyses"] if a["result"]["match_id"] == "a"
        ]
        data["seen"] = data["seen"][:1]
    if change == "wrong_owner":
        data["cards"][0]["owner"] = "2"
    payload = json.loads(data["cards"][0]["payload"])
    if change == "bad_tick":
        payload["contact"]["tick"] += 1
    if change == "swapped_revision":
        payload["revision"] = next(
            a["revision"] for a in data["analyses"] if a["result"]["match_id"] == "a"
        )
    if change == "bad_revision":
        payload["revision"] = "z" * 64
    data["cards"][0]["payload"] = json.dumps(payload)
    path = tmp_path / "v2.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    target = Store(tmp_path / "restored")
    with TestClient(create_app(target, captain_owner=True)) as c:
        result = c.post("/api/import", json={"path": str(path)})
        if change not in ("replaced", "deleted", "unchanged"):
            assert result.status_code == 400
            for table in (
                "analyses",
                "captain_cards",
                "practice_history",
                "development_seen",
            ):
                assert not target.db.execute("SELECT 1 FROM " + table).fetchone()
            return
        assert result.json()["imported"] == (1 if change == "deleted" else 2)
        (task,) = target.development("1")["history"]
        assert task["completed"] == data["practice"][0]["completed"]
        assert not target.development("2")["history"]
        links = {p["match_id"]: p["revision"] for p in task["proofs"]}
        assert links["a"] and links["a"] == target._report_revision(
            target._proof_row("1", "a")
        )
        (card,) = c.get("/api/captain?steamid=1&kind=fact").json()["items"]
        source = c.get(f"/api/captain/{uid}/source?steamid=1")
        if change == "unchanged":
            assert task["verified_pair"] and links["b"] and source.is_success
            assert "unverified" not in result.json()
        else:
            assert result.json()["unverified"] == {"proofs": 1, "contacts": 1}
            assert not task["verified_pair"] and links["b"] is None
            assert card["title"] == "Контакт требует проверки" and "event" not in card
            assert (
                card["revision"] is None
                and card["status"] == "stale"
                and source.status_code == 409
            )
            backup = tmp_path / "next.json"
            export_bundle(target, backup)
            with TestClient(create_app(Store(tmp_path / "second"), captain_owner=True)) as again:
                assert (
                    again.post("/api/import", json={"path": str(backup)}).json()
                    == result.json()
                )
