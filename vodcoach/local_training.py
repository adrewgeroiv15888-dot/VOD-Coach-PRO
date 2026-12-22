"""Local, opt-in coaching dataset. Stores reviewed examples separately from raw match analytics."""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
import threading
from pathlib import Path


class LocalTrainingData:
    def __init__(self, path: str | Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, check_same_thread=False, timeout=15)
        # FastAPI may execute sync endpoints on different worker threads. A single
        # sqlite3 connection must not have overlapping transactions/cursors.
        self._lock = threading.RLock()
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA busy_timeout=5000")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS coaching_examples(
          id TEXT PRIMARY KEY, created_at REAL NOT NULL, match_id TEXT, steamid TEXT,
          round_number INTEGER, tick INTEGER, category TEXT NOT NULL, evidence_json TEXT NOT NULL,
          coach_output TEXT NOT NULL, reviewer_label TEXT NOT NULL DEFAULT 'unreviewed',
          reviewer_note TEXT NOT NULL DEFAULT '', rating INTEGER
        );
        CREATE INDEX IF NOT EXISTS ix_examples_category ON coaching_examples(category, reviewer_label);
        """)
        self.db.commit()

    def add(self, item: dict) -> dict:
        category = str(item.get("category") or "general").strip()[:80]
        evidence = item.get("evidence") or {}
        output = str(item.get("coach_output") or "").strip()
        if not isinstance(evidence, dict):
            raise ValueError("evidence должен быть JSON-объектом")
        if not output:
            raise ValueError("Добавь проверенный вывод тренера")
        if len(output) > 20000:
            raise ValueError("coach_output превышает 20 000 символов")
        label = str(item.get("reviewer_label") or "unreviewed")
        if label not in {"unreviewed", "good", "bad", "needs_context"}:
            raise ValueError("Недопустимая reviewer_label")
        rating = item.get("rating")
        if rating is not None and (isinstance(rating, bool) or not isinstance(rating, int) or not 1 <= rating <= 5):
            raise ValueError("rating должен быть целым числом от 1 до 5")
        evidence_json = json.dumps(evidence, ensure_ascii=False)
        if len(evidence_json.encode("utf-8")) > 1024 * 1024:
            raise ValueError("evidence превышает 1 MiB")
        row = {
            "id": uuid.uuid4().hex, "created_at": time.time(),
            "match_id": str(item.get("match_id") or "")[:160],
            "steamid": str(item.get("steamid") or "")[:40],
            "round_number": item.get("round"), "tick": item.get("tick"),
            "category": category, "evidence_json": evidence_json,
            "coach_output": output, "reviewer_label": label,
            "reviewer_note": str(item.get("reviewer_note") or "")[:4000], "rating": rating,
        }
        with self._lock, self.db:
            self.db.execute("""INSERT INTO coaching_examples
            (id,created_at,match_id,steamid,round_number,tick,category,evidence_json,coach_output,reviewer_label,reviewer_note,rating)
            VALUES (:id,:created_at,:match_id,:steamid,:round_number,:tick,:category,:evidence_json,:coach_output,:reviewer_label,:reviewer_note,:rating)""", row)
        return self.get(row["id"])

    def get(self, example_id: str) -> dict | None:
        with self._lock:
            row = self.db.execute("SELECT * FROM coaching_examples WHERE id=?", (example_id,)).fetchone()
            return self._decode(row) if row else None

    @staticmethod
    def _decode(row) -> dict:
        item = dict(row)
        item["evidence"] = json.loads(item.pop("evidence_json"))
        return item

    def list(self, limit: int = 100) -> list[dict]:
        with self._lock:
            rows = self.db.execute("SELECT * FROM coaching_examples ORDER BY created_at DESC LIMIT ?", (max(1, min(int(limit), 500)),)).fetchall()
            return [self._decode(row) for row in rows]

    def status(self) -> dict:
        with self._lock:
            rows = self.db.execute("SELECT reviewer_label,COUNT(*) n FROM coaching_examples GROUP BY reviewer_label").fetchall()
            counts = {r["reviewer_label"]: r["n"] for r in rows}
            return {"database": self.path, "total": sum(counts.values()), "labels": counts,
                    "training_ready": counts.get("good", 0), "note": "Это локальный набор размеченных примеров для retrieval/оценки. Он не меняет веса LLM автоматически."}

    def close(self) -> None:
        """Close the shared SQLite connection during application shutdown."""
        with self._lock:
            self.db.close()

    def export_jsonl(self) -> str:
        with self._lock:
            rows = self.db.execute("SELECT * FROM coaching_examples WHERE reviewer_label='good' ORDER BY created_at").fetchall()
            return "".join(json.dumps(self._decode(row), ensure_ascii=False) + "\n" for row in rows)
