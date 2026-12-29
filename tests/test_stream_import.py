import errno
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from test_development_periods import match

from vodcoach import bundle_reader, sync
from vodcoach.store import Store


def record(mid, sid="p"):
    return {
        "result": match(
            mid,
            sid,
            map_snapshots=[{"round": 1, "tick": 50}],
            notes='Тест 📌 "\\}][,\n',
            role_overrides={"1": "entry"},
        ),
        "source_path": "локальный.dem",
    }


def write(tmp_path, rows, **fields):
    p = tmp_path / "transfer.json"
    p.write_text(
        json.dumps(
            {"analyses": rows, **fields, "version": 2 if fields else 1},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return p


@pytest.fixture
def profile(tmp_path):
    store = Store(tmp_path / "profile.db")
    store.save(record("old")["result"])
    marker = tmp_path / ".transfer-existing"
    marker.mkdir()
    (marker / "note").write_bytes(b"keep")
    files = {p: p.read_bytes() for p in store.telemetry_dir.iterdir()}
    try:
        yield store
        assert store.db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert store.get("old", "p")["notes"] == record("old")["result"]["notes"]
        assert all(p.read_bytes() == data for p, data in files.items())
        assert (marker / "note").read_bytes() == b"keep"
        assert list(tmp_path.glob(".transfer-*")) == [marker]
    finally:
        store.close()


@pytest.mark.parametrize("block", [1, 7, 128 << 10])
def test_order_utf8_escapes_filter_and_development(
    tmp_path, profile, monkeypatch, block
):
    monkeypatch.setattr(bundle_reader, "BLOCK", block)
    rows = [record(str(i)) for i in range(24)]
    seen = [{"seq": i + 1, "match_id": str(23 - i), "steamid": "p"} for i in range(24)]
    p = write(tmp_path, [record("0", "q"), *rows], cards=[], practice=[], seen=seen)
    updates = []
    assert (
        sync.import_bundle(profile, p, "p", progress=lambda *a: updates.append(a)) == 24
    )
    assert updates[-1][1:] == (24, p.stat().st_size, p.stat().st_size)
    assert profile.get("0", "q") is None
    r = profile.get("0", "p")
    assert r["notes"] == rows[0]["result"]["notes"] and r["role_overrides"] == {
        "1": "entry"
    }
    assert [
        r[0]
        for r in profile.db.execute(
            "SELECT match_id FROM development_seen ORDER BY seq"
        )
    ] == ["old", *[str(i) for i in reversed(range(24))]]


@pytest.mark.parametrize(
    "suffix",
    [
        b"",
        b"{}",
        b'{"result":{} }]}',
        b'{"result":"\xff"}]}',
        b'{"a":1,"a":2}]}',
        b'{"a":1e999}]}',
        b'{"a":NaN}]}',
    ],
)
def test_last_record_invalid(tmp_path, profile, suffix):
    p = write(tmp_path, [])
    p.write_bytes(
        b'{"version":1,"analyses":[' + json.dumps(record("a")).encode() + b"," + suffix
    )
    with pytest.raises((ValueError, TypeError)):
        sync.import_bundle(profile, p)
    assert profile.get("a", "p") is None
    assert len(list(profile.telemetry_dir.iterdir())) == 1


@pytest.mark.parametrize(
    "limit",
    [
        "ANALYSIS_BYTES",
        "MAX_DEPTH",
        "MAX_CONTAINERS",
        "MAX_SEPARATORS",
        "MAX_BUNDLE_ANALYSES",
        "MAX_SEEN",
        "MAX_CARDS",
        "MAX_PRACTICE",
        "MAX_FINDINGS",
        "MAX_STAGE_BYTES",
    ],
)
def test_caps_before_publish(tmp_path, profile, monkeypatch, limit):
    rows = [record("a"), record("b")]
    fields = {}
    if limit == "MAX_FINDINGS":
        rows[-1]["result"]["findings"] = [
            {
                "key": "a",
                "level": "x",
                "confidence": 1,
                "is_issue": False,
                "severity": 0,
            }
        ] * 2
    if limit in ("MAX_CARDS", "MAX_PRACTICE", "MAX_SEEN"):
        fields = {
            "seen": [
                {"match_id": "a", "steamid": "p", "seq": 1},
                {"match_id": "b", "steamid": "p", "seq": 2},
            ],
            "practice": [],
            "cards": [],
        }
        if limit != "MAX_SEEN":
            fields[limit[4:].lower()] = [{}, {}]
    monkeypatch.setattr(sync if hasattr(sync, limit) else bundle_reader, limit, 1)
    with pytest.raises(ValueError, match="много|сложная|Размер|лимит"):
        sync.import_bundle(profile, write(tmp_path, rows, **fields))
    assert profile.get("a", "p") is None


def test_actual_growth_beyond_stat(tmp_path, profile, monkeypatch):
    p = write(tmp_path, [record("a")])
    cap = p.stat().st_size
    monkeypatch.setattr(sync, "MAX_BUNDLE_BYTES", cap)

    def grow(*_):
        if p.stat().st_size == cap:
            with p.open("ab") as f:
                f.write(b" ")

    with pytest.raises(ValueError, match="лимит"):
        sync.import_bundle(profile, p, progress=grow)
    assert profile.get("a", "p") is None


@pytest.mark.parametrize(
    "failure", ["full", "cancel", "after_link", "duplicate", "existing", "index"]
)
def test_rollback_retry(tmp_path, profile, monkeypatch, failure):
    rows = [record("a"), record("b")]
    if failure == "duplicate":
        rows.append(rows[0])
    if failure == "existing":
        rows.append(record("old"))
    if failure == "index":
        rows[-1]["result"]["timeline"] = {
            "version": 2,
            "events": [{"source": "kills", "index": 999}],
        }
    p = write(tmp_path, rows)
    before = list(profile.telemetry_dir.iterdir())
    stop = Event()

    def progress(phase, done, *_):
        if failure == "full" and done == 1:
            raise OSError(errno.ENOSPC, "full")
        if phase == "Перенос" and len(list(profile.telemetry_dir.iterdir())) > 1:
            if failure == "cancel":
                stop.set()
            if failure == "after_link":
                raise OSError(errno.ENOSPC, "full")

    with pytest.raises(ValueError):
        sync.import_bundle(profile, p, progress=progress, cancelled=stop.is_set)
    assert list(profile.telemetry_dir.iterdir()) == before
    for table in ("analyses", "development_seen"):
        assert profile.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 1
    assert sync.import_bundle(profile, write(tmp_path, [record("a"), record("b")])) == 2


def test_staging_not_locked_and_concurrent_import_refused(tmp_path, profile):
    p = write(tmp_path, [record("a"), record("b")])
    ready, release = Event(), Event()

    def pause(phase, done, *_):
        if done == 1:
            ready.set()
            assert release.wait(5)

    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(sync.import_bundle, profile, p, progress=pause)
        try:
            assert ready.wait(5)
            assert profile.get("a", "p") is None
            with pytest.raises(sync.ImportBusy):
                sync.import_bundle(profile, p)
            profile.save(record("b")["result"])
        finally:
            release.set()
        with pytest.raises(ValueError, match="уже есть"):
            future.result()
    assert profile.get("a", "p") is None


@pytest.mark.parametrize(
    "failure",
    ["revision", "tick", "foreign", "duplicate", "existing", "card", "card_ref"],
)
def test_preflight_history_and_cards(tmp_path, profile, failure):
    from test_practice_transfer import setup

    original, task = setup(tmp_path / "origin")
    assert original.complete_practice("p", task["id"], task["snapshot"])
    path = tmp_path / "v2.json"
    sync.export_bundle(original, path)
    original.close()
    data = json.loads(path.read_text(encoding="utf-8"))
    entry = data["practice"][0]
    plan = json.loads(entry["payload"])
    card_id = "c" * 32
    card = {"steamid": "p", "kind": "observation", "title": "Notes", "category": "map"}
    if failure == "revision":
        plan["proofs"][1]["revision"] = "not-a-revision"
    elif failure == "tick":
        plan["proofs"][1]["tick"] += 1
    elif failure == "foreign":
        plan["steamid"] = "q"
    elif failure == "duplicate":
        data["practice"].append(entry)
    elif failure == "existing":
        with profile.db:
            profile.db.execute(
                "INSERT INTO practice_history VALUES(?,?,?,?,?)",
                ("p", entry["task"], 1, 1, entry["payload"]),
            )
    elif failure == "card":
        with profile.db:
            profile.db.execute(
                "INSERT INTO captain_cards VALUES(?,?,?,?)", (card_id, "q", 1, "{}")
            )
    elif failure == "card_ref":
        card.update(episode_id="e1", reference={"id": "e2"})
    entry["payload"] = json.dumps(plan)
    data["cards"] = [
        {"owner": "p", "created": 2, "id": card_id, "payload": json.dumps(card)}
    ]
    path.write_text(json.dumps(data), encoding="utf-8")
    before = list(profile.db.iterdump())
    with pytest.raises(ValueError):
        sync.import_bundle(profile, path)
    assert list(profile.db.iterdump()) == before


def test_free_space_lost_during_gzip(tmp_path, profile, monkeypatch):
    original = sync.require_disk

    def disk(folder, n):
        if n == 256 << 10:
            raise OSError(errno.ENOSPC, "full")
        original(folder, n)

    monkeypatch.setattr(sync, "require_disk", disk)
    with pytest.raises(ValueError, match="места"):
        sync.import_bundle(profile, write(tmp_path, [record("a")]))
    assert profile.get("a", "p") is None
