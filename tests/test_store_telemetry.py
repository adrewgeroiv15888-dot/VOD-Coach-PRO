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
