from types import SimpleNamespace

from vodcoach.models import Kill, Round
from vodcoach.pro_knowledge import _round_state


def test_pro_knowledge_alive_estimates_use_observed_roster_and_all_death_events():
    match = SimpleNamespace(
        rounds=[Round(num=1, start_tick=0, freeze_end_tick=100, end_tick=1000, winner_side="CT")],
        econ={},
        warnings=[],
        map_snapshots=[
            {"round": 1, "tick": 100, "steamid": "ct1", "side": "CT", "is_alive": True},
            {"round": 1, "tick": 100, "steamid": "ct2", "side": "CT", "is_alive": True},
            {"round": 1, "tick": 100, "steamid": "ct3", "side": "CT", "is_alive": True},
            {"round": 1, "tick": 100, "steamid": "ct4", "side": "CT", "is_alive": True},
            {"round": 1, "tick": 100, "steamid": "ct5", "side": "CT", "is_alive": True},
            {"round": 1, "tick": 100, "steamid": "t1", "side": "T", "is_alive": True},
            {"round": 1, "tick": 100, "steamid": "t2", "side": "T", "is_alive": True},
            {"round": 1, "tick": 100, "steamid": "t3", "side": "T", "is_alive": True},
            {"round": 1, "tick": 100, "steamid": "t4", "side": "T", "is_alive": True},
        ],
        kills=[
            Kill(tick=200, round=1, attacker="ct1", victim="t1", attacker_side="CT", victim_side="T"),
            Kill(tick=300, round=1, attacker=None, victim="ct2", attacker_side=None, victim_side="CT"),
            Kill(tick=400, round=1, attacker="t2", victim="t3", attacker_side="T", victim_side="T"),
        ],
    )

    state = _round_state(match, 1)

    assert state["ct_alive_estimate"] == 4
    assert state["t_alive_estimate"] == 2
    assert state["kills_recorded"] == 1
