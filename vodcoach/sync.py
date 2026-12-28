"""Versioned local export/import bundles. No cloud backend is implemented."""

from __future__ import annotations

import errno
import json
import math
import os
import re
import tempfile
import time
from pathlib import Path

from .demo_files import require_disk
from .development import project
from .practice import DRILLS
from .store import Store

BUNDLE_VERSION = 2
MAX_BUNDLE_BYTES = 512 * 1024 * 1024
MAX_BUNDLE_ANALYSES = 100_000


class _Writer:
    """Encode UTF-8 once. Count buffered bytes as well as bytes already on disk."""

    def __init__(self, stream, folder, progress, total):
        self.stream, self.folder = stream, folder
        self.progress, self.total = progress, total
        self.used = self.done = 0
        self.buffer = bytearray()
        self.encoder = json.JSONEncoder(
            ensure_ascii=False, allow_nan=False, separators=(",", ":")
        )

    def remaining(self):
        return MAX_BUNDLE_BYTES - self.used

    def write(self, text):
        for start in range(0, len(text), 32768):
            chunk = text[start : start + 32768].encode("utf-8")
            if len(chunk) > self.remaining():
                raise OverflowError
            self.used += len(chunk)
            self.buffer.extend(chunk)
            if len(self.buffer) >= 256 * 1024:
                self.flush()

    def flush(self):
        if self.buffer:
            require_disk(self.folder, len(self.buffer))
            if self.stream.write(self.buffer) != len(self.buffer):
                raise OSError("Не удалось записать файл целиком.")
            self.buffer.clear()
        if self.progress:
            self.progress(self.done, self.total, self.used)

    def record(self, value):
        # Batch dense telemetry rows; never build a second serialized match.
        if isinstance(value, dict):
            self.write("{")
            for i, (k, v) in enumerate(value.items()):
                if i:
                    self.write(",")
                self.write(self.encoder.encode(k) + ":")
                self.record(v)
            self.write("}")
        elif isinstance(value, list):
            self.write("[")
            for i in range(0, len(value), 128):
                if i:
                    self.write(",")
                self.write(self.encoder.encode(value[i : i + 128])[1:-1])
            self.write("]")
        else:
            self.write(self.encoder.encode(value))

    def array(self, name, records):
        self.write(',"' + name + '":[')
        first = True
        for record in records:
            if not first:
                self.write(",")
            first = False
            self.record(record)
            if name == "analyses":
                self.done += 1
                self.flush()
            del record
        self.write("]")


def _records(reader, table, steamid):
    owner = "owner" if table == "captain_cards" else "steamid"
    order = " ORDER BY seq" if table == "development_seen" else ""
    for record in reader.execute(
        f"SELECT * FROM {table} WHERE (? IS NULL OR {owner}=?)" + order,
        (steamid, steamid),
    ):
        row = dict(record)
        if table == "practice_history":
            payload = json.loads(row["payload"])
            payload.setdefault("steamid", row["steamid"])
            row["payload"] = json.dumps(payload, ensure_ascii=False)
        yield row


def export_bundle(
    store: Store, path: str | Path, steamid: str | None = None, *, progress=None
) -> int:
    target = Path(path).expanduser()
    if target.exists() or target.is_symlink():
        raise ValueError("Файл уже существует. Выбери новое имя.")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with store.export_snapshot() as reader:
            count, size, biggest, paths = reader.execute(
                """SELECT count(*), coalesce(sum(length(CAST(payload AS BLOB))),0),
                       coalesce(max(length(CAST(payload AS BLOB))),0),
                       coalesce(sum(length(CAST(source_path AS BLOB))),0)
                   FROM analyses WHERE (? IS NULL OR steamid=?)""",
                (steamid, steamid),
            ).fetchone()
            if count > MAX_BUNDLE_ANALYSES:
                raise ValueError("Слишком много отчётов. Выбери один профиль.")
            if max(biggest, paths) > MAX_BUNDLE_BYTES:
                raise OverflowError
            require_disk(target.parent, min(size + paths, MAX_BUNDLE_BYTES))
            with tempfile.NamedTemporaryFile(
                dir=target.parent, delete=False, buffering=0
            ) as stream:
                temporary = Path(stream.name)
                writer = _Writer(stream, target.parent, progress, count)
                writer.flush()
                writer.write('{"version":' + str(BUNDLE_VERSION))
                for key, table in (
                    ("seen", "development_seen"),
                    ("practice", "practice_history"),
                    ("cards", "captain_cards"),
                ):
                    writer.array(key, _records(reader, table, steamid))
                writer.array(
                    "analyses",
                    store.export_rows(
                        steamid=steamid, reader=reader, remaining=writer.remaining
                    ),
                )
                writer.write("}")
                writer.flush()
                os.fsync(stream.fileno())
        if os.name == "nt":
            os.rename(temporary, target)
            temporary = None
        else:
            os.link(temporary, target)
        return count
    except OverflowError as exc:
        raise ValueError(
            f"Превышен лимит экспорта {MAX_BUNDLE_BYTES:,} байт. Выбери один профиль или резервную копию."
        ) from exc
    except FileExistsError as exc:
        raise ValueError("Файл уже существует. Выбери новое имя.") from exc
    except OSError as exc:
        if exc.errno == errno.ENOSPC:
            raise ValueError(
                "Недостаточно места для экспорта. Освободи место и повтори."
            ) from exc
        raise
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def import_bundle(store: Store, path: str | Path, steamid: str | None = None) -> int:
    source = Path(path).expanduser()
    if not source.is_file():
        raise ValueError("Файл бандла не найден")
    if source.stat().st_size > MAX_BUNDLE_BYTES:
        raise ValueError("Файл бандла превышает лимит 512 MiB")
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Файл бандла содержит некорректный JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise TypeError("Корень бандла должен быть JSON-объектом")
    if type(data.get("version")) is not int or data.get("version") not in (
        1,
        BUNDLE_VERSION,
    ):
        raise ValueError(f"Неподдерживаемая версия бандла: {data.get('version')}")
    analyses = data.get("analyses")
    if not isinstance(analyses, list) or len(analyses) > MAX_BUNDLE_ANALYSES:
        raise ValueError(
            f"Поле analyses должно быть списком не более {MAX_BUNDLE_ANALYSES} записей"
        )
    # Validate the entire bundle before writing anything, so malformed input cannot
    # leave a partially imported archive.
    validated = []
    for index, row in enumerate(analyses):
        if not isinstance(row, dict) or not isinstance(row.get("result"), dict):
            raise TypeError(f"Некорректная запись analyses[{index}]")
        result = row["result"]
        if not all(
            isinstance(result.get(key), str) and result.get(key)
            for key in ("match_id", "steamid", "map_name", "player_name", "role_used")
        ):
            raise ValueError(
                f"В analyses[{index}].result отсутствуют обязательные строковые поля"
            )
        if not isinstance(result.get("team_analysis"), bool) or not isinstance(
            result.get("findings"), list
        ):
            raise TypeError(
                f"В analyses[{index}].result некорректны team_analysis/findings"
            )
        for finding_index, finding in enumerate(result["findings"]):
            required_finding = ("key", "level", "confidence", "is_issue", "severity")
            if not isinstance(finding, dict) or any(
                key not in finding for key in required_finding
            ):
                raise ValueError(
                    f"В analyses[{index}].result.findings[{finding_index}] отсутствуют обязательные поля"
                )
        source_path = row.get("source_path", "")
        if not isinstance(source_path, str):
            raise TypeError(f"В analyses[{index}].source_path должен быть строкой")
        if any(k.startswith("_telemetry") for k in result):
            raise ValueError("Недопустимая внешняя ссылка на телеметрию")
        if steamid and result["steamid"] != steamid:
            continue
        validated.append((result, source_path, row))
    if not isinstance(store, Store):
        for result, source_path, _ in validated:
            store.save(result, source_path)
        return len(validated)
    seen, history = (
        (data.get("seen"), data.get("practice")) if data["version"] == 2 else ([], [])
    )
    if not isinstance(seen, list) or not isinstance(history, list):
        raise TypeError("Повреждён журнал развития")
    try:
        cards = data.get("cards", []) if data["version"] == 2 else []
        if not isinstance(cards, list):
            raise TypeError("Некорректный список карточек")
        _restore(store, validated, seen, history, steamid, data["version"], cards)
    except (KeyError, AttributeError, IndexError, OverflowError) as exc:
        raise ValueError("Некорректная запись журнала развития") from exc
    return len(validated)


def _restore(store, validated, seen, history, steamid, version, cards):
    """Stage on the destination volume. Publish rows together, never replace local reports."""
    ledger = {}
    last = 0
    for row in seen:
        sid, mid, seq = row["steamid"], row["match_id"], row["seq"]
        if steamid and steamid != sid:
            continue
        if (
            not all(isinstance(v, str) and v for v in (sid, mid))
            or type(seq) is not int
            or seq <= last
            or (sid, mid) in ledger
        ):
            raise ValueError("Неверный порядок первого импорта")
        ledger[sid, mid] = last = seq
    with tempfile.TemporaryDirectory(dir=store.telemetry_dir) as folder:
        stage = Store(Path(folder) / "transfer.sqlite")
        originals = {}
        try:
            for result, source_path, record in validated:
                key = result["steamid"], result["match_id"]
                if key in originals or (version == 2 and key not in ledger):
                    raise ValueError("Дубликат или нет записи первого импорта")
                originals[key] = record
                stage.save(result, source_path)
                date = record.get("analyzed_at", time.time())
                if type(date) not in (float, int) or not math.isfinite(date):
                    raise ValueError("Нет времени анализа")
                with stage.db:
                    stage.db.execute(
                        "UPDATE analyses SET analyzed_at=? WHERE steamid=? AND match_id=?",
                        (date, *key),
                    )
            rows = stage.db.execute("SELECT * FROM analyses").fetchall()
            findings = stage.db.execute("SELECT * FROM findings").fetchall()
            for row in rows:
                key = row["steamid"], row["match_id"]
                originals[key]["new_revision"] = store._report_revision(row)
            card_rows = [
                _restore_card(c, originals)
                for c in cards
                if not steamid or c["owner"] == steamid
            ]
            if len({c[0] for c in card_rows}) != len(card_rows):
                raise ValueError("Дубликат карточки")
            entries = []
            for row in history:
                if steamid and steamid != row["steamid"]:
                    continue
                entries.append(_entry(row, ledger, originals))
        finally:
            stage.close()
        moved = []
        try:
            with store._lock, store.db:
                db = store.db
                db.execute("BEGIN IMMEDIATE")
                for card in card_rows:
                    if db.execute(
                        "SELECT 1 FROM captain_cards WHERE id=?", (card[0],)
                    ).fetchone():
                        raise ValueError("Карточка уже существует")
                    db.execute("INSERT INTO captain_cards VALUES(?,?,?,?)", card)
                for key in originals:
                    if db.execute(
                        "SELECT 1 FROM analyses WHERE steamid=? AND match_id=?", key
                    ).fetchone():
                        raise ValueError(
                            "Матч уже есть в профиле. Данные не перезаписаны."
                        )
                base = db.execute(
                    "SELECT coalesce(max(seq),0) FROM development_seen"
                ).fetchone()[0]
                for key, seq in ledger.items():
                    if db.execute(
                        "SELECT 1 FROM development_seen WHERE steamid=? AND match_id=?",
                        key,
                    ).fetchone():
                        raise ValueError("Конфликт истории первого импорта")
                    db.execute(
                        "INSERT INTO development_seen VALUES (?,?,?)",
                        (base + seq, *key),
                    )
                for key in originals:
                    db.execute(
                        "INSERT OR IGNORE INTO development_seen(steamid,match_id) VALUES(?,?)",
                        key,
                    )
                for sid, task, date, cutoff, payload in entries:
                    if db.execute(
                        "SELECT 1 FROM practice_history WHERE steamid=? AND task=?",
                        (sid, task),
                    ).fetchone():
                        raise ValueError("Занятие уже существует")
                    db.execute(
                        "INSERT INTO practice_history VALUES (?,?,?,?,?)",
                        (sid, task, date, base + cutoff, payload),
                    )
                db.executemany("INSERT INTO analyses VALUES(?,?,?,?,?,?,?,?,?)", rows)
                db.executemany("INSERT INTO findings VALUES(?,?,?,?,?,?,?,?)", findings)
                for path in stage.telemetry_dir.iterdir():
                    target = store.telemetry_dir / path.name
                    if target.exists():
                        raise ValueError("Конфликт архивов телеметрии")
                    path.rename(target)
                    moved.append(target)
        except Exception:
            for path in moved:
                path.unlink(missing_ok=True)
            raise


def _entry(row, ledger, originals):
    sid, task, date, cutoff = (
        row["steamid"],
        row["task"],
        row["completed"],
        row["cutoff"],
    )
    plan = json.loads(row["payload"])
    counts = plan["baseline"]
    if (
        not re.fullmatch("[a-f0-9]{64}", task)
        or sid != plan["steamid"]
        or task != plan["id"]
        or type(cutoff) is not int
        or type(date) not in (int, float)
        or not math.isfinite(date)
        or plan["side"] not in ("CT", "T")
        or len(plan["proofs"]) != 2
        or len({e["match_id"] for e in plan["proofs"]}) != 2
        or not all(
            type(counts[k]) is int for k in ("hits", "total", "matches", "affected")
        )
        or not 2 <= counts["affected"] <= counts["matches"] <= counts["total"]
        or not counts["affected"] <= counts["hits"] <= counts["total"]
    ):
        raise ValueError("Некорректная отметка занятия")
    goal, metric, minutes, exercise = DRILLS[plan["kind"]]
    plan.update(goal=goal, metric=metric, minutes=minutes, exercise=exercise, done=True)
    for e in plan["proofs"]:
        key = sid, e["match_id"]
        if (
            ledger[key] > cutoff
            or e["kind"] != plan["kind"]
            or e["side"] != plan["side"]
        ):
            raise ValueError("Некорректная привязка занятия к профилю")
        record = originals.get(key)
        if not record or record["revision"] != e["revision"]:
            e["revision"] = None
            continue
        result = record["result"]
        if (
            result["map_name"] != plan["map"]
            or result["role_used"] != plan["role"]
            or not any(
                all(x[k] == e[k] for k in ("round", "tick", "kind", "side"))
                for x in project(result)["evidence"]
            )
        ):
            raise ValueError("Нет подтверждающего эпизода")
        e["revision"] = record["new_revision"]
    cutoff = max(
        seq for (owner, _), seq in ledger.items() if owner == sid and seq <= cutoff
    )
    return sid, task, date, cutoff, json.dumps(plan, ensure_ascii=False)


def _restore_card(row, originals):
    from .captain import Card
    from .coach_evidence import _verified

    raw = json.loads(row["payload"])
    card = Card(**{k: raw[k] for k in Card.model_fields if k in raw})
    data = card.model_dump()
    if (
        card.steamid != row["owner"]
        or not re.fullmatch("[0-9a-f]{32}", row["id"])
        or type(row["created"]) not in (int, float)
        or not math.isfinite(row["created"])
        or (card.kind != "general" and not card.steamid)
        or (card.kind == "fact" and not card.contact)
        or sum(map(bool, (card.contact, card.episode_id, card.chunk_id))) > 1
    ):
        raise ValueError("Неверная карточка или профиль")
    if card.contact:
        a = card.contact
        origin = originals.get((card.steamid, a.match_id))
        data.update(revision=None, source=f"kills[{a.index}]")
        if card.kind == "fact":
            data.update(
                title="Контакт требует проверки",
                note="",
                category="situation",
                position="",
                situation="",
            )
        if origin and raw["revision"] == origin["revision"]:
            report = origin["result"]
            event = next(
                (
                    e
                    for e in _verified(report)
                    if (e["index"], e["tick"], e["round"]) == (a.index, a.tick, a.round)
                ),
                None,
            )
            if not event:
                raise ValueError("Нет подтверждающего контакта")
            data.update(
                revision=origin["new_revision"],
                map_name=report["map_name"],
                role=report["role_used"],
                event=event,
            )
            if card.kind == "fact":
                data["title"] = "Фраг" if event["action"] == "kill" else "Гибель"
    elif card.chunk_id:
        data["chunk_hash"] = raw["chunk_hash"]
    elif card.episode_id:
        data["reference"] = raw["reference"]
    return row["id"], row["owner"], row["created"], json.dumps(data, ensure_ascii=False)
