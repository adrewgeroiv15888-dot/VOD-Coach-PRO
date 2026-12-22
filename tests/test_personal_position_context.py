from types import SimpleNamespace

from vodcoach.analyzers.personal import _position_context


def test_death_position_context_ignores_dead_players_when_counting_nearby_enemies():
    match = SimpleNamespace(
        tick_rate=64,
        map_snapshots=[
            {"round": 1, "tick": 100, "steamid": "me", "side": "CT", "x": 0, "y": 0, "is_alive": True},
            {"round": 1, "tick": 100, "steamid": "alive-enemy", "side": "T", "x": 100, "y": 0, "is_alive": True},
            {"round": 1, "tick": 100, "steamid": "dead-enemy", "side": "T", "x": 10, "y": 0, "is_alive": False},
            {"round": 1, "tick": 100, "steamid": "ally", "side": "CT", "x": 50, "y": 0, "is_alive": True},
        ],
    )

    context = _position_context(match, "me", 100, 1, "alive-enemy")

    assert context["enemies_nearby"] == 1
    assert context["nearest_enemy_distance"] == 100
    assert context["nearest_teammate_distance"] == 50
    assert context["killer_distance"] == 100
