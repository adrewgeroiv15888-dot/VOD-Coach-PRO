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


def test_player_side_uses_direct_position_frames_when_round_has_no_kills():
    from vodcoach.analyzers.context import player_side_info
    from vodcoach.models import Round

    match = SimpleNamespace(
        rounds=[
            Round(num=1, start_tick=100, freeze_end_tick=120, end_tick=200, winner_side="CT"),
            Round(num=2, start_tick=300, freeze_end_tick=320, end_tick=400, winner_side="T"),
        ],
        kills=[],
        map_snapshots=[
            {"round": 1, "tick": 124, "steamid": "me", "side": "CT"},
            {"round": 2, "tick": 324, "steamid": "me", "side": "T"},
        ],
    )

    info = player_side_info(match, "me")

    assert info.sides == {1: "CT", 2: "T"}
    assert info.unknown_rounds == []


def test_position_frame_side_does_not_override_conflicting_killfeed_side():
    from vodcoach.analyzers.context import player_side_info
    from vodcoach.models import Kill, Round

    match = SimpleNamespace(
        rounds=[Round(num=1, start_tick=100, freeze_end_tick=120, end_tick=200, winner_side="CT")],
        kills=[Kill(tick=150, round=1, attacker="me", victim="enemy",
                    attacker_side="T", victim_side="CT")],
        map_snapshots=[
            {"round": 1, "tick": 148, "steamid": "me", "side": "CT"},
        ],
    )

    info = player_side_info(match, "me")

    assert info.sides == {1: "T"}
    assert any("не совпадает с позиционными кадрами" in item for item in info.conflicts)
