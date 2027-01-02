from __future__ import annotations

import gzip
import json

import pytest

from vodcoach.store import Store


def _result():
    return {
        "match_id": "match-1", "steamid": "76561198000000000",
        "map_name": "de_mirage", "player_name": "Player", "role_used": "rifler",
        "team_analysis": False, "findings": [], "warnings": [],
        "map_snapshots": [{"round": 1, "tick": tick, "steamid": "76561198000000000",
                           "x": float(tick), "y": 2.0} for tick in range(12000)],
        "grenade_trajectories": [{"round": 1, "points": [{"tick": i, "x": i * 1.0, "y": 0.0, "z": 0.0}
                                                              for i in range(1000)]}],
        "item_events": [], "player_stats": {"76561198000000000": {"adr": 84.2}},
        "shot_events": [], "damage_events": [], "bomb_events": [], "blind_events": [],
        "chat_events": [], "raw_events": [], "event_counts": {}, "kill_events": [],
        "error_timeline": [{"round": 1, "tick": 100, "title": "signal"}],
        "rounds": [], "kills": [], "players": {}, "personal_stats": {}, "capabilities": {},
    }


def test_large_telemetry_is_offloaded_and_hydrated(tmp_path):
    store = Store(tmp_path / "vodcoach.sqlite")
    result = _result()
    store.save(result, "match.dem")

    stored = store.db.execute("SELECT payload FROM analyses").fetchone()[0]
    compact = json.loads(stored)
    assert "_telemetry_file" in compact
    assert "map_snapshots" not in compact
    assert len(stored) < 20_000

    loaded = store.get("match-1", "76561198000000000")
    assert loaded["map_snapshots"] == result["map_snapshots"]
    assert loaded["grenade_trajectories"] == result["grenade_trajectories"]
    assert loaded["player_stats"] == result["player_stats"]
    assert loaded["error_timeline"] == result["error_timeline"]

    exported = store.export_rows()
    assert exported[0]["result"]["map_snapshots"] == result["map_snapshots"]
    assert store.integrity_check() == ["ok"]


def test_small_result_without_telemetry_stays_in_sqlite(tmp_path):
    store = Store(tmp_path / "vodcoach.sqlite")
    result = _result()
    for key in ("map_snapshots", "grenade_trajectories", "item_events", "player_stats",
                "shot_events", "damage_events", "bomb_events", "blind_events",
                "chat_events", "raw_events", "event_counts", "kill_events", "error_timeline"):
        result[key] = {} if key in ("player_stats", "event_counts") else []
    store.save(result)
    loaded = store.get("match-1", "76561198000000000")
    assert loaded["map_snapshots"] == []
    assert loaded["player_stats"] == {}
    assert loaded["error_timeline"] == []



def test_replacing_or_deleting_analysis_cleans_old_telemetry_sidecars(tmp_path):
    store = Store(tmp_path / "vodcoach.sqlite")
    first = _result()
    store.save(first)
    old_files = set(store.telemetry_dir.glob("*.json.gz"))
    assert len(old_files) == 1

    second = _result()
    second["map_snapshots"] = [{"round": 2, "tick": 200, "steamid": second["steamid"], "x": 9.0, "y": 8.0}]
    store.save(second)
    current_files = set(store.telemetry_dir.glob("*.json.gz"))
    assert len(current_files) == 1
    assert current_files.isdisjoint(old_files)
    assert store.get(second["match_id"], second["steamid"])["map_snapshots"] == second["map_snapshots"]

    store.delete(second["match_id"], second["steamid"])
    assert list(store.telemetry_dir.glob("*.json.gz")) == []
    assert store.get(second["match_id"], second["steamid"]) is None


def test_history_summarizes_known_rounds_without_loading_telemetry(tmp_path, monkeypatch):
    store = Store(tmp_path / "history.sqlite")
    result = _result()
    result.update(analysis_version=2, personal_stats={"adr": 84.2},
                  rounds=[{"won": True}, {"won": False}, {"won": None}])
    store.save(result, "match.dem")

    def unexpected_hydration(payload):
        raise AssertionError("History must not load full replay data")

    monkeypatch.setattr(store, "_hydrate", unexpected_hydration)
    summary, = store.list_analyses()
    assert (summary["wins"], summary["losses"], summary["rounds"]) == (1, 1, 3)
    assert summary["adr"] == 84.2
    assert summary["rating"] is None
    assert summary["version"] == 2
    assert "payload" not in summary


@pytest.mark.parametrize("version", [1, 2])
@pytest.mark.parametrize("failure", ["missing", "corrupt"])
def test_unreadable_sidecar_invalidates_inline_timeline(tmp_path, version, failure):
    store = Store(tmp_path / "history.sqlite")
    report = _result()
    report.update(personal_stats={"adr": 81}, rounds=[{"round": 1, "start_tick": 0, "end_tick": 100}],
                  shot_events=[{"round": 1, "tick": 20}], map_snapshots=[], grenade_trajectories=[],
                  tactical_episodes=[], observations=[], postplants=[])
    store.save(report)
    payload = json.loads(store.db.execute("SELECT payload FROM analyses").fetchone()[0])
    path = store.telemetry_dir / payload["_telemetry_file"]
    original = path.read_bytes()
    # Legacy inline index, with the referenced shot only in the sidecar.
    payload["timeline"] = {"version": version, "diagnostics": {"indexed": 1, "skipped": 0},
                           "events": [{"source": "shot_events", "index": 0, "tick": 20}]}
    if version == 2:
        payload["kills"] = [{"round": 1, "tick": 10}]
    store.db.execute("UPDATE analyses SET payload=?", (json.dumps(payload),))
    if failure == "missing":
        path.unlink()
    else:
        path.write_bytes(b"corrupt")
    args = report["match_id"], report["steamid"]
    result = store.get(*args)
    index = result["timeline"]
    assert index["status"] == ("partial" if version == 2 else "unavailable")
    assert index["unavailable"] == "telemetry_sidecar" and result["warnings"]
    assert [e["source"] for e in index["events"]] == (["kills"] if version == 2 else [])
    assert result["personal_stats"]["adr"] == store.list_analyses()[0]["adr"] == 81
    path.write_bytes(original)
    assert store.get(*args)["shot_events"] == report["shot_events"]


def _indexed(store, legacy=False):
    from vodcoach.timeline import timeline

    report = _result()
    report.update(rounds=[{"round": 1, "start_tick": 0, "end_tick": 100}], tick_rate=64,
                  personal_stats={"adr": 81}, notes=["keep"], map_snapshots=[], grenade_trajectories=[],
                  shot_events=[{"round": 1, "tick": 20}], damage_events=[{"round": 1, "tick": 30}],
                  observations=[], postplants=[], tactical_episodes=[])
    report["timeline"] = timeline(report)
    store.save(report)
    compact = json.loads(store.db.execute("SELECT payload FROM analyses").fetchone()[0])
    path = store.telemetry_dir / compact["_telemetry_file"]
    data = json.loads(gzip.decompress(path.read_bytes()))
    assert set(compact["_telemetry_manifest"]) == set(data)
    if legacy:
        del compact["_telemetry_manifest"]
        compact["timeline"] = data.pop("timeline")
        store.db.execute("UPDATE analyses SET payload=?", (json.dumps(compact),))
        store.db.commit()
        data = {k: data[k] for k in ("shot_events", "damage_events")}
    return (report["match_id"], report["steamid"]), path, data


@pytest.mark.parametrize("change", ["missing", "wrong_type", "metadata", "nested", "checksum"])
def test_partial_json_keeps_verified_fields_and_recovers(tmp_path, change):
    store = Store(tmp_path / "offline.db")
    args, path, data = _indexed(store, legacy=change in ("missing", "wrong_type", "metadata", "nested"))
    original = gzip.compress(json.dumps(data).encode())
    if change == "missing":
        del data["shot_events"]
    elif change == "wrong_type":
        data["shot_events"] = {}
    elif change == "metadata":
        data.update(personal_stats={}, match_id="other", notes=[], warnings=[])
    elif change == "nested":
        data["shot_events"][0]["fields"] = ["bad"]
    else:
        data["shot_events"][0]["weapon"] = "changed"
    damaged = gzip.compress(json.dumps(data).encode())
    path.write_bytes(damaged)
    loaded = store.get(*args)
    assert loaded["timeline"]["status"] == "partial" and loaded["warnings"]
    sources = [e["source"] for e in loaded["timeline"]["events"]]
    assert sources == (["shot_events", "damage_events"] if change == "metadata" else ["damage_events"])
    assert loaded["match_id"] == args[0] and loaded["notes"] == ["keep"]
    assert loaded["personal_stats"]["adr"] == store.list_analyses()[0]["adr"] == 81
    assert store.tactical_snapshot(*args)[1]["timeline"] == loaded["timeline"]
    assert path.read_bytes() == damaged
    path.write_bytes(original)
    store.close()
    store = Store(tmp_path / "offline.db")
    restored = store.get(*args)
    assert not restored["warnings"] and len(restored["timeline"]["events"]) == 2
    assert "_telemetry_manifest" not in restored
    store.close()


@pytest.mark.parametrize(("key", "bad"), [
    ("source", "notes"), ("index", -1), ("index", False), ("tick", 21), ("round_id", 2),
])
def test_legacy_index_references(tmp_path, key, bad):
    store = Store(tmp_path / "offline.db")
    args, path, data = _indexed(store, legacy=True)
    path.write_bytes(gzip.compress(json.dumps(data).encode()))
    compact = json.loads(store.db.execute("SELECT payload FROM analyses").fetchone()[0])
    compact["timeline"]["events"][0][key] = bad
    store.db.execute("UPDATE analyses SET payload=?", (json.dumps(compact),))
    index = store.get(*args)["timeline"]
    assert index["status"] == "partial"
    assert index["events"][0][key] != bad or type(index["events"][0][key]) is not type(bad)
    store.close()


def test_manifest_detects_unindexed_loss(tmp_path):
    store = Store(tmp_path / "offline.db")
    args, path, data = _indexed(store)
    del data["player_stats"]
    path.write_bytes(gzip.compress(json.dumps(data).encode()))
    report = store.get(*args)
    assert report["timeline"]["status"] == "partial"
    assert len(report["timeline"]["events"]) == 2
    assert report["player_stats"] == {} and report["personal_stats"]["adr"] == 81
    store.close()


@pytest.mark.parametrize("failure", ["encode", "sqlite"])
def test_failed_reimport_preserves_previous_analysis_and_sidecar(tmp_path, failure):
    import sqlite3

    store = Store(tmp_path / "profile.db")
    report = _result()
    store.save(report, "old.dem")
    args = report["match_id"], report["steamid"]
    before = store.get(*args)
    files = {f.name: f.read_bytes() for f in store.telemetry_dir.iterdir()}
    if failure == "encode":
        report["bad"] = object()
    else:
        store.db.execute(
            "CREATE TRIGGER stop BEFORE INSERT ON analyses BEGIN SELECT RAISE(ABORT,'disk fault'); END"
        )
    with pytest.raises((TypeError, sqlite3.Error)):
        store.save(report, "new.dem")
    assert store.get(*args) == before
    assert store.list_analyses()[0]["source_path"] == "old.dem"
    assert {f.name: f.read_bytes() for f in store.telemetry_dir.iterdir()} == files
    assert store.integrity_check() == ["ok"]
    store.close()


def test_full_sidecar_matches_original_decoder_across_profiles(tmp_path, monkeypatch):
    from vodcoach import store as storage

    store_a, store_b = (Store(tmp_path / name / "history.sqlite") for name in ("a", "b"))
    report = _result()
    report.update(analysis_version=5, grenade_trajectories=[], map_snapshots=[])
    args = report["match_id"], report["steamid"]
    points = [-0.0, 5e-324, 0.10000000000000002, 1.2345678901234567, 2**53+1, 2**64-1, 2**130]
    for profile, label in ((store_a, 'игрок "А" 🎮'), (store_b, "別の記録")):
        report["map_snapshots"] = [{"tick": 2**53+1, "name": label, "samples": points}]
        profile.save(report)
    seen = []
    original = storage._decode_telemetry

    def record(data):
        seen.append(len(data))
        return original(data)

    monkeypatch.setattr(storage, "_decode_telemetry", record)
    a, b, again = [profile.get(*args) for profile in (store_a, store_b, store_a)]
    assert len(seen) == 3
    assert a == again and a["map_snapshots"] != b["map_snapshots"]
    assert a["analysis_version"] == b["analysis_version"] == 5
    for decoder in (None, lambda data: {}):
        monkeypatch.setattr(storage, "from_json", decoder)
        for profile, fast in ((store_a, a), (store_b, b)):
            assert json.dumps(profile.get(*args)) == json.dumps(fast)
    store_a.close()
    store_b.close()


@pytest.mark.parametrize("fault", ["truncated", "trailing", "utf8", "gzip_crc"])
def test_full_sidecar_requires_complete_document_and_valid_gzip(tmp_path, fault):
    store = Store(tmp_path / "history.sqlite")
    args, path, _ = _indexed(store)
    saved = path.read_bytes()
    raw = gzip.decompress(saved)
    broken = {"truncated": gzip.compress(raw[:-1]), "trailing": gzip.compress(raw + b"{}"),
              "utf8": gzip.compress(raw + b"\xff"), "gzip_crc": saved[:-8] + bytes([saved[-8] ^ 1]) + saved[-7:]}
    path.write_bytes(broken[fault])
    loaded = store.get(*args)
    assert loaded["timeline"]["unavailable"] == "telemetry_sidecar"
    assert loaded["warnings"] and not loaded["shot_events"] and not loaded["damage_events"]
    assert path.read_bytes() == broken[fault]
    path.write_bytes(saved)
    assert len(store.get(*args)["timeline"]["events"]) == 2
    store.close()


def test_legacy_and_limited_export_keep_original_read_path(tmp_path, monkeypatch):
    from vodcoach import store as storage

    store = Store(tmp_path / "history.sqlite")
    args, path, data = _indexed(store)
    payload = store.db.execute("SELECT payload FROM analyses").fetchone()[0]
    monkeypatch.setattr(storage, "_decode_telemetry", lambda _: pytest.fail("unexpected full read"))
    assert store.tactical_snapshot(*args)[1]["shot_events"] == data["shot_events"]
    raw = gzip.decompress(path.read_bytes())
    assert store._hydrate(payload, telemetry_limit=len(raw))["shot_events"] == data["shot_events"]
    # The last gzip member has a tiny trailer length. The total inflated bytes still exceed the cap.
    path.write_bytes(gzip.compress(raw) + gzip.compress(b" "))
    with pytest.raises(OverflowError):
        store._hydrate(payload, telemetry_only=True, telemetry_limit=len(raw))
    legacy = json.loads(payload)
    del legacy["_telemetry_manifest"]
    assert store._hydrate(json.dumps(legacy))["shot_events"] == data["shot_events"]
    store.close()


def test_verified_ipc_frames_match_sidecar_and_manifest_byte_for_byte(tmp_path):
    from vodcoach import demo_files

    result = _result()
    result["map_snapshots"][0].update(code=2**64-1, x=-0.0, y=0.10000000000000002,
                                      nested=[True, None, "юникод 🎮"], fields={"n": 2**53+1})
    path = tmp_path / "analysis-result.json"
    span = demo_files.write_job_json(path, result, track_snapshots=True)
    assert span
    full = demo_files.read_job_json(path)
    forwarded = demo_files.read_job_json(path, snapshots=span)
    path.unlink()  # The worker directory is gone before the commit.
    contents = []
    for name, report in (("original", full), ("forwarded", forwarded)):
        store = Store(tmp_path / name / "history.sqlite")
        revision = store.save(report)
        compact = json.loads(store.db.execute("SELECT payload FROM analyses").fetchone()[0])
        sidecar = (store.telemetry_dir / compact["_telemetry_file"]).read_bytes()
        hydrated = store.get(result["match_id"], result["steamid"], revision=revision)
        assert hydrated["map_snapshots"] == result["map_snapshots"] and not hydrated["warnings"]
        contents.append((gzip.decompress(sidecar), compact["_telemetry_manifest"], json.dumps(hydrated)))
        store.close()
    assert contents[0] == contents[1]
