"""Private, local coaching cards. No provider, uploader or remote content fetch."""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from contextlib import closing
from itertools import chain
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .coach_evidence import _verified, partial
from .engine import ANALYSIS_VERSION
from .practice import DRILLS


class Contact(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    match_id: str = Field(min_length=1, max_length=256)
    index: int = Field(ge=0)
    round: int = Field(gt=0)
    tick: int = Field(ge=0)


class Card(BaseModel):
    model_config = ConfigDict(
        extra="forbid", str_strip_whitespace=True, str_max_length=180
    )
    steamid: str = ""
    category: Literal[
        "principle", "role", "concept", "map", "position", "situation", "recommendation"
    ]
    kind: Literal["general", "observation", "hypothesis", "fact"]
    title: str = Field(min_length=1)
    note: str = Field(max_length=2000, default="")
    source: str = ""
    map_name: str = ""
    role: str = ""
    position: str = ""
    situation: str = ""
    contact: Contact | None = None
    episode_id: str = ""
    chunk_id: str = ""


def _resolve(store, sid, anchor, revision=None, *, full=False):
    row = store._proof_row(sid, anchor.match_id)
    if not row or (revision and store._report_revision(row) != revision):
        raise HTTPException(
            409, "Отчёт изменился. Открой актуальный матч и проверь эпизод."
        )
    report = store._hydrate(row["payload"], telemetry_only=not full)
    if (
        report.get("analysis_version") != ANALYSIS_VERSION
        or report.get("match_id") != anchor.match_id
        or report.get("steamid") != sid
        or partial(report)
    ):
        raise HTTPException(409, "Нет целого актуального отчёта игрока.")
    event = next(
        (
            e
            for e in _verified(report, contact_only=True)
            if (e["index"], e["tick"], e["round"])
            == (anchor.index, anchor.tick, anchor.round)
        ),
        None,
    )
    current = store._proof_row(sid, anchor.match_id)
    if (
        not event
        or not current
        or store._report_revision(current) != store._report_revision(row)
    ):
        raise HTTPException(409, "Контакт игрока не подтверждён.")
    return report, event, store._report_revision(row)


def _episode(pro, episode_id):
    with pro._connect() as db:
        row = db.execute(
            """SELECT e.payload,e.match_id,e.round_no,e.tick,s.digest,s.label,s.quality
             FROM episodes e LEFT JOIN library_sources s ON s.match_id=e.match_id WHERE e.episode_id=?""",
            (episode_id,),
        ).fetchone()
    if not row:
        raise HTTPException(409, "Исходный эпизод недоступен.")
    e = json.loads(row["payload"])
    if (
        e.get("match_id"),
        e.get("round"),
        e.get("start_tick"),
        e.get("episode_id"),
    ) != (row["match_id"], row["round_no"], row["tick"], episode_id):
        raise HTTPException(409, "Метка эпизода не совпала с каталогом.")
    return {
        "id": episode_id,
        "map": e["map"],
        "round": row["round_no"],
        "tick": row["tick"],
        "type": e["kind"],
        "sha256": row["digest"],
        "source": row["label"] or "Происхождение не подтверждено",
        "quality": row["quality"] or "unknown",
    }


def _chunk(library, chunk_id):
    with closing(library._connect()) as db:
        row = db.execute(
            """SELECT c.source_id,c.title,c.start_seconds,c.end_seconds,c.text
            FROM chunks c JOIN sources s ON s.source_id=c.source_id WHERE chunk_id=?""",
            (chunk_id,),
        ).fetchone()
    if not row:
        raise HTTPException(409, "Фрагмент отсутствует в локальной библиотеке.")
    digest = hashlib.sha256(
        json.dumps(list(row), ensure_ascii=False).encode()
    ).hexdigest()
    return dict(row), digest


def register(app, store, pro, library):
    @app.post("/api/captain")
    def add(card: Card):
        if sum(map(bool, (card.contact, card.episode_id, card.chunk_id))) > 1:
            raise HTTPException(422, "Выбери один источник.")
        if (card.contact or card.kind != "general") and not card.steamid:
            raise HTTPException(422, "Сначала открой отчёт игрока.")
        if card.kind == "fact" and not card.contact:
            raise HTTPException(422, "Для факта нужен контакт выбранного игрока.")
        if card.kind != "fact" and not card.note:
            raise HTTPException(422, "Добавь текст карточки.")
        data = card.model_dump()
        if card.contact:
            report, e, revision = _resolve(store, card.steamid, card.contact)
            data.update(
                map_name=report["map_name"],
                role=report["role_used"],
                revision=revision,
                source="kills[" + str(e["index"]) + "]",
                event=e,
            )
            if card.kind == "fact":
                # Never present user-supplied prose as a verified conclusion.
                data.update(
                    title="Фраг" if e["action"] == "kill" else "Гибель",
                    category="situation",
                    note="",
                    position="",
                    situation="",
                )
        elif card.chunk_id:
            chunk, digest = _chunk(library, card.chunk_id)
            data.update(source=chunk["title"][:180], chunk_hash=digest)
        elif card.episode_id:
            ref = _episode(pro, card.episode_id)
            data.update(reference=ref, map_name=ref["map"], source=ref["source"])
        else:
            data["source"] = card.source or "Личная запись без источника"
        uid = uuid.uuid4().hex
        with store._lock, store.db:
            store.db.execute(
                "INSERT INTO captain_cards VALUES(?,?,?,?)",
                (uid, card.steamid, time.time(), json.dumps(data, ensure_ascii=False)),
            )
        return {"id": uid}

    @app.get("/api/captain")
    def search(
        steamid: str = "",
        q: str = "",
        kind: str = "",
        category: str = "",
        map_name: str = "",
        role: str = "",
        position: str = "",
        situation: str = "",
        offset: int = 0,
    ):
        # Expose unscoped local principles and the selected player's own cards only.
        common = [
            {
                "id": "method-" + key,
                "category": "recommendation",
                "kind": "general",
                "title": goal,
                "note": exercise,
                "situation": metric,
                "source": "Методика zequant · " + key,
            }
            for key, (goal, metric, _, exercise) in DRILLS.items()
        ]

        def match(item):
            if any(
                value and item.get(field) != value
                for field, value in (("kind", kind), ("category", category))
            ):
                return False
            if any(
                value.casefold() not in item.get(field, "").casefold()
                for field, value in (
                    ("map_name", map_name),
                    ("role", role),
                    ("position", position),
                    ("situation", situation),
                )
            ):
                return False
            return (
                q.strip().casefold()
                in " ".join(
                    item.get(k, "")
                    for k in (
                        "title",
                        "note",
                        "source",
                        "map_name",
                        "role",
                        "position",
                        "situation",
                        "episode_id",
                    )
                ).casefold()
            )

        offset = max(0, offset)
        page = []
        total = 0
        with store._lock:
            rows = store.db.execute(
                "SELECT id,payload FROM captain_cards WHERE owner IN ('',?) ORDER BY created DESC",
                (steamid,),
            ).fetchall()
        for item in chain(
            ({**json.loads(r["payload"]), "id": r["id"]} for r in rows), common
        ):
            if not match(item):
                continue
            total += 1
            if total <= offset or len(page) >= 40:
                continue
            if item.get("contact"):
                row = store._proof_row(steamid, item["contact"]["match_id"])
                item["status"] = (
                    "check"
                    if row and store._report_revision(row) == item["revision"]
                    else "stale"
                )
            page.append(item)
        return {"items": page, "total": total}

    @app.get("/api/captain/{uid}/source")
    def source(uid: str, steamid: str = ""):
        with store._lock:
            row = store.db.execute(
                "SELECT payload FROM captain_cards WHERE id=? AND owner IN ('',?)",
                (uid, steamid),
            ).fetchone()
        if not row:
            raise HTTPException(404, "Нет карточки")
        card = json.loads(row[0])
        if card.get("chunk_id"):
            chunk, digest = _chunk(library, card["chunk_id"])
            if digest != card.get("chunk_hash"):
                raise HTTPException(409, "Фрагмент изменился.")
            return {"chunk": chunk}
        if card["episode_id"]:
            ref = _episode(pro, card["episode_id"])
            if ref != card["reference"]:
                raise HTTPException(409, "Источник изменился.")
            return {"reference": ref}
        if not card["contact"] or not card.get("revision"):
            raise HTTPException(409, "Нет проверяемого эпизода")
        report, event, _ = _resolve(
            store, steamid, Contact(**card["contact"]), card["revision"], full=True
        )
        from .coach_evidence import desktop_report

        return {"report": desktop_report(report), "event": event}
