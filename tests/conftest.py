"""Test fixtures build Match objects through the SAME adapter the real parser uses (schema.build_match),
from hand-constructed frames in the normalized source-frame layout. They are unit-test scenarios, not demo reports."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from vodcoach.schema import build_match  # noqa: E402

TR = 64
T_TEAM = ["1", "2", "3", "4", "5"]
CT_TEAM = ["6", "7", "8", "9", "10"]


def tick(rnd, sec):
    return (rnd - 1) * 10000 + 1000 + int(sec * TR)


def kill(rnd, sec, att, vic, weapon="ak47", side_att="T", **kw):
    side_vic = "CT" if side_att == "T" else "T"
    return {"tick": tick(rnd, sec), "attacker_steamid": att, "victim_steamid": vic, "attacker_side": side_att,
            "victim_side": side_vic, "weapon": weapon, "headshot": False, **kw}


def frames(n_rounds, kills, winners, buys=None, shots=None):
    rounds = [{"round_num": r, "start_tick": (r - 1) * 10000, "freeze_end_tick": (r - 1) * 10000 + 1000,
               "end_tick": (r - 1) * 10000 + 9000, "winner_side": winners[r]} for r in range(1, n_rounds + 1)]
    econ = []
    for r in range(1, n_rounds + 1):
        for side in ("T", "CT"):
            bt = (buys or {}).get((r, side), "pistol" if r == 1 else "full")
            econ.append({"round_num": r, "side": side, "equipment_value": {"pistol": 800, "eco": 600, "force": 2500, "full": 4500}[bt],
                         "buy_type": bt, "n_players": 5})
    players = [{"steamid": int(s), "name": f"P{s}", "team_clan_name": "A" if s in T_TEAM else "B"} for s in T_TEAM + CT_TEAM]
    return dict(rounds_df=rounds, kills_df=kills, econ_df=econ, players_df=players, shots_df=shots)


def make(n_rounds, kills, winners, buys=None, shots=None, mid="m1"):
    return build_match(match_id=mid, map_name="de_test", tick_rate=TR, **frames(n_rounds, kills, winners, buys, shots))


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path, monkeypatch):
    """Never touch the real user profile during tests."""
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path / "home"))
