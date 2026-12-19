"""Loaders that run INSIDE the spawned worker process (referenced as 'fake_loaders:name' by tests)."""
import os
import time

from conftest import kill, make


def _match():
    return make(2, [kill(1, 10, "1", "6"), kill(2, 10, "6", "1", side_att="CT")], {1: "T", 2: "CT"})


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
