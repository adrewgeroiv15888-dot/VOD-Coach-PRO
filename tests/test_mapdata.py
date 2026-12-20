from types import SimpleNamespace

from vodcoach.mapdata import normalize_snapshots


def test_normalize_snapshots_merges_periodic_and_event_rows_and_drops_invalid_rows():
    rounds = [SimpleNamespace(num=1, start_tick=100, end_tick=500)]
    periodic = [
        {"tick": 128, "steamid": "765", "name": "Player", "side": "terrorist",
         "x": 10.5, "y": 20, "z": 4, "yaw": 90, "pitch": 0, "health": 100,
         "velocity": 2.5, "active_weapon": "awp"},
        {"tick": 600, "steamid": "765", "x": 1, "y": 2},
        {"tick": 128, "steamid": "0", "x": 1, "y": 2},
        {"tick": 128, "steamid": "bad", "x": float("nan"), "y": 2},
    ]
    event = [
        {"tick": 128, "steamid": "765", "name": "Player", "side": "terrorist",
         "x": 11, "y": 21, "z": 5, "yaw": 91, "health": 90},
        {"tick": 200, "steamid": "766", "name": "Enemy", "side": "ct", "x": -5, "y": 8},
    ]

    rows = normalize_snapshots([periodic, event], rounds, 64)

    assert len(rows) == 2
    assert rows[0]["tick"] == 128
    assert rows[0]["x"] == 11  # event sample supersedes periodic sample at same tick
    assert rows[0]["active_weapon"] is None
    assert rows[1]["round"] == 1
    assert rows[1]["steamid"] == "766"


def test_normalize_snapshots_empty_when_round_has_no_player_coordinates():
    rounds = [SimpleNamespace(num=1, start_tick=100, end_tick=500)]
    assert normalize_snapshots([[{"tick": 128, "steamid": "1", "x": None, "y": 4}]], rounds, 64) == []


def test_normalize_snapshots_preserves_armor_helmet_and_inventory_aliases():
    rounds = [SimpleNamespace(num=1, start_tick=100, end_tick=500)]
    rows = normalize_snapshots([[
        {"tick": 128, "steamid": "765", "x": 1, "y": 2, "armor_value": 75,
         "helmet": "false", "inventory": ["ak47", "smokegrenade"], "has_defuser": 0},
        {"tick": 192, "steamid": "766", "x": 3, "y": 4, "armor": 0,
         "has_helmet": True, "primary_weapon": "m4a1"},
        {"tick": 256, "steamid": "767", "x": 5, "y": 6},
    ]], rounds, 64)
    by_id = {row["steamid"]: row for row in rows}
    assert by_id["765"]["armor"] == 75
    assert by_id["765"]["has_helmet"] is False
    assert by_id["765"]["has_defuser"] is False
    assert by_id["765"]["inventory"] == "ak47, smokegrenade"
    assert by_id["765"]["armor_known"] is True
    assert by_id["766"]["armor"] == 0
    assert by_id["766"]["has_helmet"] is True
    assert by_id["767"]["armor"] is None
    assert by_id["767"]["has_helmet"] is None
    assert by_id["767"]["armor_known"] is False
