"""Persistent cache for successful AI explanations; keys contain only request hashes."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from collections.abc import Callable
from pathlib import Path


class AICache:
    def __init__(self, path: str | Path, ttl_seconds: int = 30 * 24 * 3600, max_entries: int = 500):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.ttl_seconds = max(60, int(ttl_seconds))
        self.max_entries = max(10, int(max_entries))
        self._lock = threading.RLock()
        with self._connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS ai_responses (key TEXT PRIMARY KEY, created_at INTEGER NOT NULL, response TEXT NOT NULL)")
            db.execute("CREATE INDEX IF NOT EXISTS idx_ai_responses_created ON ai_responses(created_at)")

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.execute("PRAGMA journal_mode=WAL")
        return db

    @staticmethod
    def make_key(kind: str, payload: dict) -> str:
        encoded = json.dumps({"cache_revision": "ai-coach-cost-v1", "kind": kind, "payload": payload}, ensure_ascii=False,
                             sort_keys=True, separators=(",", ":"), default=str)
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()

    def get_or_compute(self, kind: str, payload: dict, compute: Callable[[], dict]) -> tuple[dict, bool]:
        key = self.make_key(kind, payload)
        now = int(time.time())
        with self._lock:
            with self._connect() as db:
                row = db.execute("SELECT created_at, response FROM ai_responses WHERE key=?", (key,)).fetchone()
                if row and now - int(row[0]) <= self.ttl_seconds:
                    try:
                        return json.loads(row[1]), True
                    except (TypeError, ValueError):
                        db.execute("DELETE FROM ai_responses WHERE key=?", (key,))
                elif row:
                    db.execute("DELETE FROM ai_responses WHERE key=?", (key,))
            result = compute()
            if not isinstance(result, dict):
                raise TypeError("AI response must be a dictionary")
            encoded = json.dumps(result, ensure_ascii=False, separators=(",", ":"), default=str)
            with self._connect() as db:
                db.execute("INSERT OR REPLACE INTO ai_responses(key, created_at, response) VALUES(?,?,?)",
                           (key, now, encoded))
                db.execute("DELETE FROM ai_responses WHERE key IN (SELECT key FROM ai_responses ORDER BY created_at DESC LIMIT -1 OFFSET ?)",
                           (self.max_entries,))
            return result, False


def review_identity(analysis, provider, model, prepared=None, endpoint=None):
    """Hash the actual generated instructions, evidence and request options."""
    if not all(str(analysis.get(k) or "").strip() for k in ("match_id", "steamid")):
        return None
    return {
        "provider": provider, "model": model, "endpoint": endpoint,
        "revision": "review-11",
        "request": AICache.make_key("prepared", prepared) if prepared else None,
        "report": AICache.make_key("report", {k: analysis.get(k) for k in (
            "match_id", "steamid", "analysis_version", "role_used", "round_roles", "postplants",
            "personal_stats", "player_stats", "rounds", "kills", "decisions", "tactical_episodes",
            "structured_review", "question", "coach_method_references", "warnings",
        )}),
    }
