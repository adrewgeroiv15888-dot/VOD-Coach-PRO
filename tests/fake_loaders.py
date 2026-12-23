"""Loaders that run INSIDE the spawned worker process (referenced as 'fake_loaders:name' by tests)."""
import os
import time

from conftest import kill, make


def _match():
    match = make(2, [kill(1, 10, "1", "6"), kill(2, 10, "6", "1", side_att="CT")], {1: "T", 2: "CT"})
    match.player_stats = {"1": {"adr": 87.56}, "6": {"adr": 43.21}}
    match.item_events = []
    for round_num in (1, 2):
        for sid in ("1", "2", "3", "4", "5", "6", "7", "8", "9", "10"):
            team_a = sid in ("1", "2", "3", "4", "5")
            match.item_events.append({
                "event": "round_buy", "round": round_num, "tick": round_num * 10000,
                "fields": {
                    "steamid": sid, "name": "P" + sid, "side": "T" if team_a else "CT",
                    "money": 2500 if sid == "1" else 800, "equipment_value": 4200 if sid == "1" else 1800,
                    "armor": 100, "helmet": sid in ("1", "2"), "defuse_kit": sid == "6",
                    "weapons": ["ak47", "flashbang"] if sid == "1" else ["m4a1"],
                },
            })
    return match


def ok(path, progress=None):
    if progress:
        progress("fake: parsing")
    return _match()


def slow(path):
    time.sleep(60)
    return _match()


def crash(path):
    os._exit(3)  # simulates a native parser crash / OOM kill


def boom(path):
    from vodcoach.parser import DemoParseError
    raise DemoParseError("искусственная ошибка разбора")


def memhog(path):
    block = bytearray(220 * 2**20)          # really touch ~220 MB
    for i in range(0, len(block), 4096):
        block[i] = 1
    time.sleep(1.0)                         # keep it resident long enough for the sampler
    del block
    return _match()
