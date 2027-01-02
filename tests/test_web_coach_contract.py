"""Offline wire contract. No HTTP, application settings, match files or keys."""
import json
import shutil
import subprocess
import uuid
from itertools import product
from pathlib import Path

import pytest

from tools.coach_contract.probe import MockSession, Refused, _pick


def request(**changes):
    row = {"role": "thrower", "result": "traded"}
    data = {"v": 1, "id": str(uuid.uuid4()), "allow": True, "events": [row]}
    return json.dumps({**data, **changes}, separators=(",", ":")).encode()


def answer(**changes):
    data = {"text": "DO_NOT_ECHO", "references": [0], "priorities": ["trade"]}
    return json.dumps({**data, **changes})


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node 24")
def test_real_flash_selection_roundtrip_through_mock():
    script = Path(__file__).resolve().parents[1] / "tools/coach_contract/check.mjs"
    with subprocess.Popen(["node", str(script)], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as js:
        try:
            raw = js.stdout.readline().rstrip()
            calls = []
            result = MockSession(lambda p: calls.append(p) or answer()).review(raw)
            assert calls[0]["prompt"] == '[{"role":"thrower","result":"traded"}]'
            assert json.loads(raw)["id"] not in str(calls)
            assert b"DO_NOT_ECHO" not in result
            out, _ = js.communicate(result + b"\n", timeout=15)
            assert js.returncode == 0 and out.strip() == b"OK"
        finally:
            if js.poll() is None:
                js.kill()


def test_reject_before_provider():
    session = MockSession(lambda _: pytest.fail("must not call"))
    event = {"role": "thrower", "result": "traded"}
    for invalid in [
        b"", b"x" * 513, b"\xff", request(allow=False), request(allow=1),
        request().replace(b'"allow":true,', b""), request().replace(b'"v":1', b'"v":2,"v":1'),
        request(v=True), request(id="PRIVATE"), request(events=[]), request(events=[event]*4),
        request(events=[{**event, "tick": 5}]), request(events=[{**event, "role": "name"}]),
        request(events=[{**event, "result": "unknown"}]), request(steamid="test"),
        request(frames=[]), request(question="text"), request(events=[None]),
    ]:
        with pytest.raises(Refused):
            session.review(invalid)


def test_v1_decisions_across_all_projections():
    alphabet = [{"role": role, "result": result}
                for role in ("thrower", "fragger") for result in ("lead", "equal", "traded")]
    forced = 0
    for size in range(1, 4):
        for rows in product(alphabet, repeat=size):
            choices = []
            for ref, row in enumerate(rows):
                for topic in ("utility", "trade"):
                    raw = answer(references=[ref], priorities=[topic])
                    if topic == "trade" and row["result"] != "traded":
                        with pytest.raises(Refused):
                            _pick(raw, rows)
                    else:
                        choices.append(_pick(raw, rows))
            # Offline comparator only. No claim of higher coaching quality.
            baseline = next((c for c in choices if c[1] == "trade"), (0, "utility"))
            assert baseline in choices
            if len(choices) == 1:
                assert choices == [(0, "utility")]
                forced += 1
    assert forced == 4


def test_forced_selection_never_calls_mock_or_spends_quota():
    session = MockSession(lambda _: pytest.fail("no decision to make"))
    for role in ("fragger", "thrower"):
        for result in ("equal", "lead"):
            with pytest.raises(Refused):
                session.review(request(events=[{"role": role, "result": result}]))
    assert not session.used


def test_untrusted_reply():
    for invalid in [
        "", "x" * 1025, answer(references=[True]), answer(references=[1]), answer(priorities=["angle"]),
        answer(url="test"), answer(references=[], priorities=[]), answer().replace('"text":', '"text":"x","text":'),
    ]:
        with pytest.raises(Refused):
            MockSession(lambda _, reply=invalid: reply).review(request())
    pair = [{"role": "fragger", "result": result} for result in ("equal", "lead")]
    with pytest.raises(Refused):
        MockSession(lambda _: answer()).review(request(events=pair))
    reply = MockSession(lambda _: answer(references=[1], priorities=["utility"])).review(request(events=pair))
    assert json.loads(reply)["ref"] == 1
    rows = [{"role": "fragger", "result": "equal"}, {"role": "thrower", "result": "traded"}]
    reply = MockSession(lambda _: answer(references=[1])).review(request(events=rows))
    assert json.loads(reply)["ref"] == 1


def test_no_retries_overlap_or_late_result():
    now = 0
    calls = []

    def mock(_):
        nonlocal now
        calls.append(now)
        with pytest.raises(Refused):
            session.review(request())
        if len(calls) == 1:
            raise OSError("private")
        if len(calls) == 2:
            now += 15
        return answer()

    session = MockSession(mock, lambda: now)
    first = request()
    for raw in [first, first, request()]:
        with pytest.raises(Refused):
            session.review(raw)
    session.review(request())
    with pytest.raises(Refused):
        session.review(request())
    assert calls == [0, 0, 15]
    for _ in range(29):
        now += 60
        session.review(request())
    now += 60
    with pytest.raises(Refused):
        session.review(request())
    assert len(calls) == 32
