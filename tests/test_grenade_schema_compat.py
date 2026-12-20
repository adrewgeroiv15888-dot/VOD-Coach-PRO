from types import SimpleNamespace

from vodcoach.parser import normalize_grenade_trajectories


def test_grenade_trajectories_accept_entity_id_without_serial():
    rounds = [SimpleNamespace(num=1, start_tick=100, end_tick=500)]
    rows = [
        {"tick": 128, "entity_id": 7, "grenade_type": "smoke", "thrower_name": "Player",
         "thrower_steamid": "765", "x": 1, "y": 2, "z": 3},
        {"tick": 129, "entity_id": 7, "grenade_type": "smoke", "thrower_name": "Player",
         "thrower_steamid": "765", "x": 2, "y": 3, "z": 4},
        {"tick": 130, "entity_id": 8, "grenade_type": "flash", "thrower_name": "Other",
         "thrower_steamid": "766", "x": 4, "y": 5, "z": 6},
    ]

    paths = normalize_grenade_trajectories(rows, rounds)

    assert len(paths) == 2
    smoke = next(path for path in paths if path["type"] == "smoke")
    assert smoke["player"] == "Player"
    assert smoke["thrower_steamid"] == "765"
    assert [point["tick"] for point in smoke["points"]] == [128, 129]


def test_grenade_trajectory_accepts_awpy_column_aliases_and_no_entity_serial():
    rounds = [SimpleNamespace(num=2, start_tick=600, end_tick=1000)]
    rows = [
        {"game_tick": 700, "entityid": 4, "projectile_type": "hegrenade",
         "player_name": "Rifler", "pos_x": 10, "pos_y": 20, "pos_z": 30},
        {"game_tick": 701, "entityid": 4, "projectile_type": "hegrenade",
         "player_name": "Rifler", "pos_x": 11, "pos_y": 21, "pos_z": 31},
    ]

    paths = normalize_grenade_trajectories(rows, rounds)

    assert len(paths) == 1
    assert paths[0]["round"] == 2
    assert paths[0]["type"] == "hegrenade"
    assert len(paths[0]["points"]) == 2


def test_rows_without_projectile_identity_are_not_merged_into_fake_paths():
    rounds = [SimpleNamespace(num=1, start_tick=100, end_tick=500)]
    rows = [
        {"tick": 128, "grenade_type": "smoke", "thrower_name": "Player", "x": 1, "y": 2},
        {"tick": 129, "grenade_type": "smoke", "thrower_name": "Player", "x": 2, "y": 3},
    ]

    paths = normalize_grenade_trajectories(rows, rounds)

    assert len(paths) == 2
    assert all(len(path["points"]) == 1 for path in paths)
