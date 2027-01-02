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


def _frame(sid, tick, x, *, rnd=1, side="CT", alive=True):
    return {"round": rnd, "tick": tick, "steamid": sid, "side": side, "is_alive": alive, "x": x, "y": 0}


def test_position_lookup_finds_missing_player_across_ticks_and_preserves_ties():
    rows = [
        _frame("a", 111, 500),
        _frame("b", 110, 990, side="T"),
        _frame("a", 100, 5),
        _frame("b", 100, 30, side="T"),
        _frame("c", 100, 60, side="T"),
        _frame("a", 100, 10),
        _frame("d", 100, 11, side="T", alive=False),
        _frame("a", 109, 800, rnd=2),
        _frame("a", 90, 300),
        _frame("", 100, 12),
    ]
    match = SimpleNamespace(tick_rate=8, map_snapshots=rows.copy())
    a = _position_context(match, "a", 110, 1, "b")
    assert (a["x"], a["snapshot_tick"], a["snapshot_age_seconds"]) == (10, 100, 1.25)
    assert (a["enemies_nearby"], a["killer_distance"], a["nearest_enemy_distance"]) == (2, 20, 20)
    b = _position_context(match, "b", 110, 1, "a")
    assert (b["x"], b["snapshot_tick"], b["killer_position_sampled"]) == (990, 110, False)
    assert _position_context(match, "a", 110, 1, "b") == a
    assert _position_context(match, "a", 110, 2, None)["x"] == 800
    assert _position_context(match, "a", 89, 1, None) is None
    assert _position_context(match, "c", 111, 1, None) is None
    assert _position_context(match, "a", 111, 1, None)["x"] == 500
    assert _position_context(match, "a", 112, 3, None) is None
    assert match.map_snapshots == rows


def test_position_lookup_uses_current_source_after_replacement_or_append():
    match = SimpleNamespace(tick_rate=64, map_snapshots=[_frame("1", 5, 10), _frame("2", 5, 20)])
    assert _position_context(match, "1", 6, 1, None)["x"] == 10
    match.map_snapshots = [_frame("2", 5, 40), _frame("3", 5, 20)]
    assert _position_context(match, "1", 6, 1, None) is None
    match.map_snapshots.append(_frame("1", 6, 80))
    assert _position_context(match, "1", 6, 1, None)["x"] == 80
