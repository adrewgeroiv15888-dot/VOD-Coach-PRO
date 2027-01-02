"""Versioned local export/import bundles. No cloud backend is implemented."""

from __future__ import annotations

import errno
import json
import math
import os
import re
import sqlite3
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from .bundle_reader import Reader, decode
from .coach_evidence import partial
from .demo_files import require_disk
from .development import project
from .practice import DRILLS
from .store import TELEMETRY_FIELDS, Store, _matches_index, _valid_field
from .timeline import TIMELINE_VERSION, timeline
from .transfer_recovery import staging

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
        if table in ("practice_history", "captain_cards"):
            payload = decode(row["payload"])
            if table == "practice_history":
                payload.setdefault("steamid", row["steamid"])
                refs = [(p, p["match_id"]) for p in payload["proofs"]]
            else:
                refs = (
                    [(payload, payload["contact"]["match_id"])]
                    if payload.get("contact")
                    else []
                )
            # Preserve the completion/note even when a report has since been replaced.
            for ref, mid in refs:
                origin = reader.execute(
                    "SELECT analyzed_at,payload FROM analyses WHERE steamid=? AND match_id=?",
                    (row[owner], mid),
                ).fetchone()
                if not origin or ref.get("revision") != Store._report_revision(origin):
                    ref["revision"] = None
            row["payload"] = json.dumps(payload, ensure_ascii=False)
        yield row


def export_bundle(
    store: Store, path: str | Path, steamid: str | None = None, *, progress=None, allow_cards=True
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
                    records = () if key == "cards" and not allow_cards else _records(reader, table, steamid)
                    writer.array(key, records)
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
    except (KeyError, AttributeError, IndexError) as exc:
        raise ValueError("Некорректная запись истории или карточки") from exc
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


MAX_SEEN = 200_000
MAX_PRACTICE = 20_000
MAX_CARDS = 20_000
MAX_FINDINGS = 250_000
MAX_STAGE_BYTES = 1 << 30


class ImportBusy(ValueError):
    pass


class _StageBudget:
    """Bound disposable SQLite pages plus all compressed sidecars on this volume."""

    def __init__(self, stage, check):
        self.db = stage.db
        self.check = check
        self.page = self.db.execute("PRAGMA page_size").fetchone()[0]
        self.used = 0
        self.reserve_pages()

    def reserve_pages(self):
        pages = (MAX_STAGE_BYTES - self.used) // self.page
        if pages < self.db.execute("PRAGMA page_count").fetchone()[0]:
            raise ValueError("Превышен лимит временной базы импорта")
        self.db.execute(f"PRAGMA max_page_count={pages}")

    @contextmanager
    def open(self, path):
        pages = self.db.execute("PRAGMA page_count").fetchone()[0]
        remaining = MAX_STAGE_BYTES - self.used - pages * self.page
        checked = 0
        with path.open("xb") as file:

            class Sink:
                def write(_, chunk):
                    nonlocal remaining, checked
                    if len(chunk) > remaining:
                        raise ValueError("Превышен лимит временной телеметрии")
                    if len(chunk) > checked:
                        checked = max(256 << 10, len(chunk))
                        self.check(checked)
                    remaining -= len(chunk)
                    checked -= len(chunk)
                    return file.write(chunk)

            yield Sink()
            self.used += file.tell()
        self.reserve_pages()


def _stage_analysis(stage, row, index, steamid, budget):
    result = row.get("result")
    if not isinstance(result, dict):
        raise TypeError(f"Некорректная запись analyses[{index}]")
    if not all(
        isinstance(result.get(k), str) and result[k]
        for k in ("match_id", "steamid", "map_name", "player_name", "role_used")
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
    if len(result["findings"]) > 10_000:
        raise ValueError("Слишком много выводов в отчёте")
    for finding in result["findings"]:
        if (
            not isinstance(finding, dict)
            or not {"key", "level", "confidence", "is_issue", "severity"}
            <= finding.keys()
        ):
            raise ValueError(f"Некорректная запись analyses[{index}].result.findings")
    source_path = row.get("source_path", "")
    if not isinstance(source_path, str):
        raise TypeError(f"В analyses[{index}].source_path должен быть строкой")
    if any(k.startswith("_telemetry") for k in result):
        raise ValueError("Недопустимая внешняя ссылка на телеметрию")
    if steamid and result["steamid"] != steamid:
        return 0
    key = result["steamid"], result["match_id"]
    if max(map(len, key)) > 256:
        raise ValueError("Слишком длинный идентификатор отчёта")
    date = row.get("analyzed_at", time.time())
    if type(date) not in (float, int) or not math.isfinite(date):
        raise ValueError("Нет времени анализа")
    revision = row.get("revision")
    if revision is not None and not re.fullmatch("[a-f0-9]{64}", revision):
        raise ValueError("Неверная ревизия отчёта")
    if partial(result) or any(
        not _valid_field(k, result[k]) for k in TELEMETRY_FIELDS if k in result
    ):
        raise ValueError("Повреждённая или неполная телеметрия")
    idx = result.get("timeline", {})
    if idx.get("version") == TIMELINE_VERSION and not _matches_index(
        idx, timeline(result)
    ):
        raise ValueError("Неверная ссылка индекса событий")
    db = stage.db
    db.execute("INSERT INTO origins VALUES(?,?,?)", (*key, revision))
    stage._save(result, source_path, open_telemetry=budget.open)
    db.execute(
        "UPDATE analyses SET analyzed_at=? WHERE steamid=? AND match_id=?", (date, *key)
    )
    return 1


def _origin(stage, key, revision):
    # Both project() and _verified() use only compact report fields.
    if not stage.db.execute(
        "SELECT 1 FROM ledger WHERE steamid=? AND match_id=?", key
    ).fetchone():
        raise ValueError("Нет записи первого импорта для ссылки")
    if revision is None:
        return None
    if not isinstance(revision, str) or not re.fullmatch("[a-fA-F0-9]{64}", revision):
        raise ValueError("Неверная ревизия ссылки")
    row = stage.db.execute(
        """SELECT revision,analyzed_at,payload FROM origins JOIN analyses
        USING(steamid,match_id) WHERE steamid=? AND match_id=?""",
        key,
    ).fetchone()
    if row and not row["revision"]:
        raise ValueError("В исходном отчёте отсутствует ревизия")
    # Earlier v2 exports retained the revision at completion, even after
    # deletion/reanalysis. Never rebind such a link to a replacement report.
    if not row or row["revision"] != revision.lower():
        if stage.db.execute(
            "SELECT 1 FROM origins WHERE revision=?", (revision.lower(),)
        ).fetchone():
            raise ValueError("Ревизия принадлежит другому отчёту")
        return None
    return {
        "result": decode(row["payload"]),
        "new_revision": stage._report_revision(row),
    }


def _prepare(stage, reader, steamid, check, warnings, *, allow_cards=True):
    db = stage.db
    # Disposable database only. No WAL growth or rollback journal in staging.
    db.execute("PRAGMA journal_mode=OFF")
    db.execute("PRAGMA synchronous=OFF")
    budget = _StageBudget(stage, check)
    db.executescript("""
        CREATE TABLE origins(steamid TEXT,match_id TEXT,revision TEXT,PRIMARY KEY(steamid,match_id));
        CREATE INDEX by_revision ON origins(revision);
        CREATE TABLE ledger(seq INTEGER PRIMARY KEY,steamid TEXT,match_id TEXT,UNIQUE(steamid,match_id));
        CREATE INDEX by_owner ON ledger(steamid,seq);
        CREATE TABLE pending(kind TEXT,body TEXT);
    """)
    limits = {
        "analyses": MAX_BUNDLE_ANALYSES,
        "seen": MAX_SEEN,
        "practice": MAX_PRACTICE,
        "cards": MAX_CARDS,
    }
    last = count = findings = 0
    for name, index, (text, size) in reader.records(limits):
        if name == "cards" and not allow_cards:
            raise ValueError("Импорт карточек Captain Knowledge доступен только владельцу")
        check(size)
        row = decode(text)
        if name == "analyses":
            text = None
            if isinstance(row.get("result"), dict) and isinstance(
                row["result"].get("findings"), list
            ):
                findings += len(row["result"]["findings"])
            if findings > MAX_FINDINGS:
                raise ValueError("Слишком много выводов")
            count += _stage_analysis(stage, row, index, steamid, budget)
        elif name == "seen":
            sid, mid, seq = row["steamid"], row["match_id"], row["seq"]
            if not steamid or sid == steamid:
                if (
                    not all(
                        isinstance(v, str) and 0 < len(v) <= 256 for v in (sid, mid)
                    )
                    or type(seq) is not int
                    or seq <= last
                ):
                    raise ValueError("Неверный порядок первого импорта")
                db.execute("INSERT INTO ledger VALUES(?,?,?)", (seq, sid, mid))
                last = seq
        elif not steamid or row["owner" if name == "cards" else "steamid"] == steamid:
            db.execute("INSERT INTO pending VALUES(?,?)", (name, text))
        del row, text
        check(done=count)
    if reader.version == b"1":
        if reader.fields != {"analyses", "version"}:
            raise ValueError("Для журнала развития нужна версия 2")
        db.execute("INSERT INTO ledger SELECT * FROM development_seen ORDER BY seq")
    else:
        if db.execute("""SELECT 1 FROM origins LEFT JOIN ledger USING(steamid,match_id)
                         WHERE ledger.seq IS NULL LIMIT 1""").fetchone():
            raise ValueError("Нет записи первого импорта")
        for kind, body in db.execute("SELECT kind,body FROM pending"):
            check(len(body.encode("utf-8")))
            if kind == "cards":
                db.execute(
                    "INSERT INTO captain_cards VALUES(?,?,?,?)",
                    _restore_card(decode(body), stage, warnings),
                )
            else:
                db.execute(
                    "INSERT INTO practice_history VALUES(?,?,?,?,?)",
                    _entry(decode(body), stage, warnings),
                )
    db.commit()
    check()
    return count


def _publish(store, stage, check):
    db = store.db
    with store._lock:
        if db.in_transaction:
            raise ImportBusy("Профиль занят. Повтори импорт после завершения записи.")
        _publish_locked(store, stage, check)


def _publish_locked(store, stage, check):
    db = store.db
    moved = []
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            base = db.execute(
                "SELECT coalesce(max(seq),0) FROM development_seen"
            ).fetchone()[0]
            for table, columns, where, message in (
                (
                    "analyses",
                    "steamid,match_id",
                    "steamid=? AND match_id=?",
                    "Матч уже есть в профиле. Данные не перезаписаны.",
                ),
                (
                    "ledger",
                    "steamid,match_id",
                    "steamid=? AND match_id=?",
                    "Конфликт истории первого импорта",
                ),
                ("captain_cards", "id", "id=?", "Карточка уже существует"),
                (
                    "practice_history",
                    "steamid,task",
                    "steamid=? AND task=?",
                    "Занятие уже существует",
                ),
            ):
                target = "development_seen" if table == "ledger" else table
                for i, key in enumerate(
                    stage.db.execute(f"SELECT {columns} FROM {table}")
                ):
                    if i % 128 == 0:
                        check()
                    if db.execute(
                        f"SELECT 1 FROM {target} WHERE {where}", key
                    ).fetchone():
                        raise ValueError(message)
            if (
                stage.db.execute("SELECT coalesce(max(seq),0) FROM ledger").fetchone()[
                    0
                ]
                > (1 << 63) - 2 - base
            ):
                raise ValueError("Переполнение порядка первого импорта")
            for table, query, args, marks in (
                (
                    "development_seen",
                    "SELECT seq+?,steamid,match_id FROM ledger ORDER BY seq",
                    (base,),
                    "?,?,?",
                ),
                ("analyses", "SELECT * FROM analyses", (), "?,?,?,?,?,?,?,?,?"),
                ("findings", "SELECT * FROM findings", (), "?,?,?,?,?,?,?,?"),
                ("captain_cards", "SELECT * FROM captain_cards", (), "?,?,?,?"),
                (
                    "practice_history",
                    "SELECT steamid,task,completed,cutoff+?,payload FROM practice_history",
                    (base,),
                    "?,?,?,?,?",
                ),
            ):
                for i, row in enumerate(stage.db.execute(query, args)):
                    if i % 64 == 0 or table == "analyses":
                        check()
                    db.execute(f"INSERT INTO {table} VALUES({marks})", row)
            for path in stage.telemetry_dir.iterdir():
                check()
                target = store.telemetry_dir / path.name
                # Both operations fail on existing destinations, including dangling links.
                if os.name == "nt":
                    path.rename(target)
                else:
                    os.link(path, target)
                moved.append(target)
            check(final=True)
    except BaseException:
        for path in moved:
            path.unlink(missing_ok=True)
        raise


def import_bundle(
    store: Store,
    path: str | Path,
    steamid: str | None = None,
    *,
    progress=None,
    cancelled=None,
    warnings=None,
    allow_cards=True,
) -> int:
    source = Path(path).expanduser()
    if str(source).startswith(("//", "\\\\")):
        raise ValueError("Для импорта выбери локальную копию файла")
    if not source.is_file():
        raise ValueError("Файл бандла не найден")
    total = source.stat().st_size
    if total > MAX_BUNDLE_BYTES:
        raise ValueError(f"Файл бандла превышает лимит {MAX_BUNDLE_BYTES:,} байт")
    real = isinstance(store, Store)
    gate = store._import_gate if real else threading.Lock()
    if not gate.acquire(False):
        raise ImportBusy("Импорт уже выполняется.")
    try:
        with staging(store if real else None) as (folder, marker):
            require_disk(Path(folder), 1 << 20)
            stage = Store(Path(folder) / "transfer.sqlite")
            try:
                phase = "Проверка"
                count = 0

                def check(size=0, done=None, final=False):
                    nonlocal count
                    if done is not None:
                        count = done
                    if progress:
                        progress(
                            "Завершение" if final else phase, count, reader.used, total
                        )
                    if cancelled and cancelled():
                        raise ValueError("Импорт отменён. Профиль не изменён.")
                    require_disk(Path(folder), size)

                with source.open("rb", buffering=0) as stream:
                    reader = Reader(stream, MAX_BUNDLE_BYTES, check)
                    stale = {}
                    count = _prepare(stage, reader, steamid, check, stale, allow_cards=allow_cards)
                phase = "Перенос"
                check(Path(stage.path).stat().st_size)
                if real:
                    if marker:
                        probe = next(stage.telemetry_dir.iterdir(), None)
                        if probe:
                            marker.write(b"\n" + probe.name.encode("ascii"))
                            marker.flush()
                    _publish(store, stage, check)
                else:
                    for row in stage.db.execute(
                        "SELECT payload,source_path FROM analyses"
                    ):
                        store.save(stage._hydrate(row[0], telemetry_only=True), row[1])
                if warnings is not None:
                    warnings.update(stale)
                return count
            finally:
                stage.close()
    except OSError as exc:
        if exc.errno == errno.ENOSPC:
            raise ValueError(
                "Недостаточно места для импорта. Освободи место и повтори."
            ) from exc
        raise
    except sqlite3.IntegrityError as exc:
        raise ValueError("Дубликат или конфликт записей профиля") from exc
    except sqlite3.Error as exc:
        if getattr(exc, "sqlite_errorcode", None) == sqlite3.SQLITE_FULL:
            raise ValueError(
                "Нет места или превышен лимит временной базы. Выбери один профиль."
            ) from exc
        raise ValueError(
            "Ошибка базы импорта. Проверьте место на диске и повторите."
        ) from exc
    except (KeyError, AttributeError, IndexError, OverflowError, RecursionError) as exc:
        raise ValueError("Некорректная запись бандла") from exc
    finally:
        gate.release()


def _entry(row, stage, warnings):
    sid, task, date, cutoff = (
        row["steamid"],
        row["task"],
        row["completed"],
        row["cutoff"],
    )
    plan = decode(row["payload"])
    counts = plan["baseline"]
    if (
        not isinstance(sid, str)
        or not sid
        or not re.fullmatch("[a-f0-9]{64}", task)
        or not all(isinstance(plan[k], str) and plan[k] for k in ("map", "role"))
        or sid != plan["steamid"]
        or task != plan["id"]
        or type(cutoff) is not int
        or type(date) not in (int, float)
        or not math.isfinite(date)
        or plan["side"] not in ("CT", "T")
        or not isinstance(plan.get("verified_pair", False), bool)
        or not isinstance(plan["proofs"], list)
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
            not isinstance(e["match_id"], str)
            or not e["match_id"]
            or not stage.db.execute(
                "SELECT 1 FROM ledger WHERE steamid=? AND match_id=? AND seq<=?",
                (*key, cutoff),
            ).fetchone()
            or type(e["round"]) is not int
            or e["round"] <= 0
            or type(e["tick"]) is not int
            or e["tick"] < 0
            or e["kind"] != plan["kind"]
            or e["side"] != plan["side"]
        ):
            raise ValueError("Некорректная привязка занятия к профилю")
        record = _origin(stage, key, e["revision"])
        if not record:
            warnings["proofs"] = warnings.get("proofs", 0) + 1
            plan["verified_pair"] = False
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
    cutoff = stage.db.execute(
        "SELECT max(seq) FROM ledger WHERE steamid=? AND seq<=?", (sid, cutoff)
    ).fetchone()[0]
    return sid, task, date, cutoff, json.dumps(plan, ensure_ascii=False)


def _restore_card(row, stage, warnings):
    from .captain import Card
    from .coach_evidence import _verified

    raw = decode(row["payload"])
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
        if not card.steamid or (
            "event" in raw and raw["event"]["player"] != card.steamid
        ):
            raise ValueError("Неверная привязка контакта к профилю")
        origin = _origin(stage, (card.steamid, a.match_id), raw["revision"])
        if not origin:
            warnings["contacts"] = warnings.get("contacts", 0) + 1
        data.update(revision=None, source=f"kills[{a.index}]")
        if card.kind == "fact":
            data.update(
                title="Контакт требует проверки",
                note="",
                category="situation",
                position="",
                situation="",
            )
        if origin:
            report = origin["result"]
            event = next(
                (
                    e
                    for e in _verified(report, contact_only=True)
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
        if not re.fullmatch("[a-f0-9]{64}", raw["chunk_hash"]):
            raise ValueError("Неверная ссылка на фрагмент")
        data["chunk_hash"] = raw["chunk_hash"]
    elif card.episode_id:
        ref = raw["reference"]
        if (
            ref["id"] != card.episode_id
            or ref["map"] != card.map_name
            or type(ref["round"]) is not int
            or ref["round"] <= 0
            or type(ref["tick"]) is not int
            or ref["tick"] < 0
            or (ref.get("sha256") and not re.fullmatch("[a-f0-9]{64}", ref["sha256"]))
        ):
            raise ValueError("Неверная ссылка на эпизод")
        data["reference"] = ref
    return row["id"], row["owner"], row["created"], json.dumps(data, ensure_ascii=False)
