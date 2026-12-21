from types import SimpleNamespace

from vodcoach.parser import normalize_grenade_trajectories


def test_grenade_rows_without_start_tick_group_by_projectile_identity():
    rounds = [SimpleNamespace(num=1, start_tick=100, end_tick=500)]
    rows = [
        {"tick": 128, "entity_id": 7, "entity_serial": 2, "grenade_type": "smoke",
         "thrower_name": "Player", "x": 1, "y": 2, "z": 3},
        {"tick": 129, "entity_id": 7, "entity_serial": 2, "grenade_type": "smoke",
         "thrower_name": "Player", "x": 2, "y": 3, "z": 4},
        {"tick": 130, "entity_id": 8, "entity_serial": 1, "grenade_type": "flash",
         "thrower_name": "Other", "x": 4, "y": 5, "z": 6},
    ]
    paths = normalize_grenade_trajectories(rows, rounds)
    assert len(paths) == 2
    smoke = next(x for x in paths if x["type"] == "smoke")
    assert smoke["start_tick"] == 128
    assert [p["tick"] for p in smoke["points"]] == [128, 129]
    assert smoke["player"] == "Player"


def test_grenade_rows_outside_rounds_are_ignored():
    rounds = [SimpleNamespace(num=1, start_tick=100, end_tick=500)]
    assert normalize_grenade_trajectories(
        [{"tick": 600, "entity_id": 1, "x": 1, "y": 2}], rounds
    ) == []


def test_grenade_reentry_with_same_entity_handle_starts_new_trajectory():
    rounds = [SimpleNamespace(num=1, start_tick=100, end_tick=500)]
    rows = [
        {"tick": 128, "start_tick": 120, "end_tick": 130, "entity_id": 7, "entity_serial": 2,
         "type": "smoke", "thrower_steamid": "765", "x": 1, "y": 2, "z": 3},
        {"tick": 129, "start_tick": 120, "end_tick": 130, "entity_id": 7, "entity_serial": 2,
         "type": "smoke", "thrower_steamid": "765", "x": 2, "y": 3, "z": 4},
        {"tick": 240, "start_tick": 230, "end_tick": 250, "entity_id": 7, "entity_serial": 2,
         "type": "smoke", "thrower_steamid": "765", "x": 8, "y": 9, "z": 10},
    ]
    paths = normalize_grenade_trajectories(rows, rounds)
    assert len(paths) == 2
    assert [path["start_tick"] for path in paths] == [120, 230]
    assert [len(path["points"]) for path in paths] == [2, 1]


def test_grenade_rows_without_projectile_id_group_by_thrower_and_type():
    rounds = [SimpleNamespace(num=1, start_tick=100, end_tick=600)]
    rows = [
        {"tick": 128, "grenade_type": "smoke", "thrower_name": "Player", "x": 1, "y": 2},
        {"tick": 129, "grenade_type": "smoke", "thrower_name": "Player", "x": 2, "y": 3},
        {"tick": 500, "grenade_type": "smoke", "thrower_name": "Player", "x": 8, "y": 9},
    ]
    paths = normalize_grenade_trajectories(rows, rounds)
    assert len(paths) == 2
    assert [len(path["points"]) for path in paths] == [2, 1]
