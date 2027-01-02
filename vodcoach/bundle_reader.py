"""Frame individual JSON objects. The standard decoder validates each complete value."""

import json
import math
import re

BLOCK = 128 << 10
ANALYSIS_BYTES = 256 << 20
META_BYTES = 1 << 20
MAX_DEPTH = 64
MAX_CONTAINERS = 1_500_000
MAX_SEPARATORS = 16_000_000
_SPECIAL = re.compile(rb'\\.|[\\{}\[\]"]', re.DOTALL)
_NONSPACE = re.compile(rb"[^ \t\r\n]")


def _invalid(*_):
    raise ValueError("Файл бандла содержит некорректный JSON")


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Дубликат поля JSON")
    return result


def _number(text):
    value = float(text)
    if not math.isfinite(value):
        _invalid()
    return value


def decode(raw):
    try:
        return json.loads(
            raw, object_pairs_hook=_object, parse_float=_number, parse_constant=_invalid
        )
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        _invalid()


class Reader:
    def __init__(self, stream, limit, check):
        self.stream, self.limit, self.check = stream, limit, check
        self.block = b""
        self.pos = self.used = 0

    def fill(self):
        if self.pos < len(self.block):
            return True
        self.check()
        self.block = self.stream.read(min(BLOCK, self.limit - self.used + 1))
        self.pos = 0
        self.used += len(self.block)
        if self.used > self.limit:
            raise ValueError(f"Файл бандла превышает лимит {self.limit:,} байт")
        return bool(self.block)

    def peek(self):
        while self.fill():
            match = _NONSPACE.search(self.block, self.pos)
            if match:
                self.pos = match.start()
                return match[0]
            self.pos = len(self.block)
        return b""

    def take(self, expected):
        if self.peek() != expected:
            _invalid()
        self.pos += 1

    def value(self, limit, *, key=False):
        # Keep quote/escape state across blocks, including split UTF-8 characters.
        self.take(b'"' if key else b"{")
        raw = bytearray(b'"' if key else b"{")
        quoted, escaped = key, False
        depth = containers = 1
        while self.fill():
            start = self.pos
            if escaped:
                self.pos += 1
                escaped = False
            for match in _SPECIAL.finditer(self.block, self.pos):
                token = match[0]
                if token == b"\\":
                    escaped = True
                elif token == b'"':
                    quoted = not quoted
                    if key and not quoted:
                        depth = 0
                elif not quoted:
                    if token in (b"{", b"["):
                        depth += 1
                        containers += 1
                        if depth > MAX_DEPTH or containers > MAX_CONTAINERS:
                            raise ValueError("Слишком сложная запись JSON")
                    elif token in (b"}", b"]"):
                        depth -= 1
                if not depth:
                    self.pos = match.end()
                    break
            else:
                self.pos = len(self.block)
            if len(raw) + self.pos - start > limit:
                raise ValueError(f"Размер одной записи превышает {limit:,} байт")
            raw.extend(self.block[start : self.pos])
            if not depth:
                if raw.count(b",") > MAX_SEPARATORS:
                    raise ValueError("Слишком много элементов в записи")
                try:
                    text = raw.decode("utf-8")
                except UnicodeError:
                    _invalid()
                return text, len(raw)
        _invalid()

    def records(self, limits):
        if self.peek() not in (b"{", b""):
            raise TypeError("Корень бандла должен быть JSON-объектом")
        self.take(b"{")
        self.fields = set()
        self.version = None
        while True:
            name = decode(self.value(256, key=True)[0])
            if name in self.fields or name not in (*limits, "version"):
                raise ValueError("Повторное или неизвестное поле бандла")
            self.fields.add(name)
            self.take(b":")
            if name == "version":
                self.version = self.peek()
                if self.version not in (b"1", b"2"):
                    raise ValueError("Неподдерживаемая версия бандла")
                self.pos += 1
            else:
                self.take(b"[")
                index = 0
                if self.peek() != b"]":
                    while True:
                        if index >= limits[name]:
                            raise ValueError(f"Слишком много записей {name}")
                        yield name, index, self.value(
                            ANALYSIS_BYTES if name == "analyses" else META_BYTES
                        )
                        index += 1
                        if self.peek() != b",":
                            break
                        self.take(b",")
                self.take(b"]")
            if self.peek() != b",":
                break
            self.take(b",")
        self.take(b"}")
        if self.peek():
            _invalid()
        if not self.version or "analyses" not in self.fields:
            raise ValueError("Отсутствует версия или analyses")
        if self.version == b"2" and not {"seen", "practice"} <= self.fields:
            raise ValueError("Повреждён журнал развития")
