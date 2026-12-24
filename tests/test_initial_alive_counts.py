from types import SimpleNamespace

from vodcoach.analyzers.context import _initial_alive_count
from vodcoach.models import Econ


def test_initial_alive_count_uses_economy_when_available():
    match = SimpleNamespace(
        econ={(1, "T"): Econ(round=1, side="T", equipment_value=12000, buy_type="full", n_players=4)},
        map_snapshots=[],
        warnings=[],
    )
    assert _initial_alive_count(match, 1, "T") == 4


def test_initial_alive_count_falls_back_to_first_alive_position_snapshot():
    match = SimpleNamespace(
        econ={},
        map_snapshots=[
            {"round": 1, "tick": 100, "steamid": "t1", "side": "T", "is_alive": True},
            {"round": 1, "tick": 100, "steamid": "t2", "side": "T", "is_alive": True},
            {"round": 1, "tick": 100, "steamid": "t3", "side": "T", "is_alive": False},
            {"round": 1, "tick": 108, "steamid": "t4", "side": "T", "is_alive": True},
        ],
        warnings=[],
    )
    assert _initial_alive_count(match, 1, "T") == 2


def test_initial_alive_count_warns_when_only_the_5v5_assumption_is_available():
    match = SimpleNamespace(econ={}, map_snapshots=[], warnings=[])
    assert _initial_alive_count(match, 1, "CT") == 5
    assert any("допущение 5v5" in warning for warning in match.warnings)
