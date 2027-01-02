"""In-memory synthetic boundary only. No HTTP handler or default model adapter."""
import json
import threading
import time
import uuid

from vodcoach import llm


class Refused(ValueError):
    pass


def _encode(value):
    return json.dumps(value, separators=(",", ":")).encode("ascii")


def _decode(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= 512:
        raise Refused
    try:
        obj = json.loads(raw.decode("ascii"))
        ident = str(uuid.UUID(obj["id"], version=4))
        rows = obj["events"]
        if not isinstance(rows, list) or not 1 <= len(rows) <= 3:
            raise Refused
        clean = []
        for row in rows:
            role, result = row["role"], row["result"]
            if role not in ("thrower", "fragger") or result not in ("equal", "lead", "traded"):
                raise Refused
            clean.append({"role": role, "result": result})
        # Byte equality also rejects duplicate keys, coercions and unknown fields.
        if raw != _encode({"v": 1, "id": ident, "allow": True, "events": clean}):
            raise Refused
        return ident, clean
    except (KeyError, TypeError, ValueError, AttributeError):
        raise Refused from None


def _unique(items):
    if len(items) != len(dict(items)):
        raise Refused
    return dict(items)


def _pick(answer, rows):
    if type(answer) is not str or not 0 < len(answer) <= 1024 or len(answer.encode()) > 1024:
        raise Refused
    if answer.count("[") + answer.count("{") > 16:
        raise Refused
    obj = json.loads(answer, object_pairs_hook=_unique)
    if not isinstance(obj, dict) or set(obj) != {"text", "references", "priorities"}:
        raise Refused
    _, topics, refs = llm._review_parts(answer, len(rows))
    if len(refs) != 1:
        raise Refused
    ref, topic = refs[0], topics[0]
    if topic != "utility" and not (topic == "trade" and rows[ref]["result"] == "traded"):
        raise Refused
    return ref, topic


class MockSession:
    """One local test scope. Not an authorization or distributed rate limiter."""

    def __init__(self, mock, clock=time.monotonic):
        self.mock = mock
        self.clock = clock
        self.used = {}
        self.lock = threading.Lock()

    def review(self, raw):
        ident, rows = _decode(raw)
        # A singleton without a recorded trade admits only (0, utility).
        if len(rows) == 1 and rows[0]["result"] != "traded":
            raise Refused
        if not self.lock.acquire(blocking=False):
            raise Refused
        try:
            start = self.clock()
            if ident in self.used or len(self.used) >= 32 or sum(start - t < 60 for t in self.used.values()) >= 3:
                raise Refused
            self.used[ident] = start
            payload = {
                "system": (
                    'Выбери один эпизод с флешкой. thrower бросил, fragger сделал фраг. '
                    'equal означает равенство, lead — преимущество на момент фрага, traded — ответный размен. '
                    'Верни JSON {"text":"ok","references":[0],"priorities":["utility"]}. '
                    'Индекс с нуля. Допустима тема trade только для traded.'
                ),
                "prompt": _encode(rows).decode("ascii"),
                "max_output_tokens": 96,
            }
            ref, topic = _pick(self.mock(payload), rows)
            if self.clock() - start >= 15:
                raise Refused
            return _encode({"v": 1, "id": ident, "ref": ref, "topic": topic})
        except (ValueError, TypeError, OSError, RuntimeError):
            raise Refused from None
        finally:
            self.lock.release()
