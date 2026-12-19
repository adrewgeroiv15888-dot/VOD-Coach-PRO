"""Local SQLite storage. All data stays on the machine."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from pathlib import Path


def default_db_path() -> Path:
    from .paths import ensure_dirs
    return ensure_dirs()["data"] / "vodcoach.sqlite"


SCHEMA = """
CREATE TABLE IF NOT EXISTS analyses(
  match_id TEXT, steamid TEXT, analyzed_at REAL, map_name TEXT, player_name TEXT,
  role_used TEXT, team_analysis INTEGER, source_path TEXT, payload TEXT,
  PRIMARY KEY(match_id, steamid));
CREATE TABLE IF NOT EXISTS findings(
  match_id TEXT, steamid TEXT, key TEXT, level TEXT, confidence REAL, is_issue INTEGER, severity REAL, payload TEXT);
CREATE INDEX IF NOT EXISTS ix_f ON findings(steamid, key);
"""


class Store:
    def __init__(self, path: str | Path | None = None):
        self.path = str(path or default_db_path())
        self.db = sqlite3.connect(self.path, check_same_thread=False, timeout=10)
        self.db.row_factory = sqlite3.Row
        self._lock = threading.RLock()   # one connection shared by server threads: serialize all access
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA busy_timeout=5000")
        self.db.executescript(SCHEMA)

    def integrity_check(self) -> list:
        with self._lock:
            return [r[0] for r in self.db.execute("PRAGMA integrity_check").fetchall()]

    def save(self, result: dict, source_path: str = "") -> None:
        with self._lock:
            return self._save(result, source_path)

    def _save(self, result: dict, source_path: str = "") -> None:
        mid, sid = result["match_id"], result["steamid"]
        with self.db:
            self.db.execute("DELETE FROM findings WHERE match_id=? AND steamid=?", (mid, sid))
            self.db.execute("INSERT OR REPLACE INTO analyses VALUES(?,?,?,?,?,?,?,?,?)",
                            (mid, sid, time.time(), result["map_name"], result["player_name"], result["role_used"],
                             int(result["team_analysis"]), source_path, json.dumps(result, ensure_ascii=False)))
            for f in result["findings"]:
                self.db.execute("INSERT INTO findings VALUES(?,?,?,?,?,?,?,?)",
                                (mid, sid, f["key"], f["level"], f["confidence"], int(f["is_issue"]), f["severity"],
                                 json.dumps(f, ensure_ascii=False)))

    def list_analyses(self) -> list[dict]:
        with self._lock:
            return self._list_analyses()

    def _list_analyses(self) -> list[dict]:
        rows = self.db.execute("SELECT match_id,steamid,analyzed_at,map_name,player_name,role_used,team_analysis "
                               "FROM analyses ORDER BY analyzed_at DESC").fetchall()
        return [dict(r) for r in rows]

    def get(self, match_id: str, steamid: str) -> dict | None:
        with self._lock:
            return self._get(match_id, steamid)

    def _get(self, match_id: str, steamid: str) -> dict | None:
        r = self.db.execute("SELECT payload FROM analyses WHERE match_id=? AND steamid=?", (match_id, steamid)).fetchone()
        return json.loads(r["payload"]) if r else None

    def delete(self, match_id: str, steamid: str) -> None:
        with self._lock:
            return self._delete(match_id, steamid)

    def _delete(self, match_id: str, steamid: str) -> None:
        with self.db:
            self.db.execute("DELETE FROM analyses WHERE match_id=? AND steamid=?", (match_id, steamid))
            self.db.execute("DELETE FROM findings WHERE match_id=? AND steamid=?", (match_id, steamid))

    def issue_findings(self, steamid: str, last_n: int = 20) -> tuple[int, list[dict]]:
        with self._lock:
            return self._issue_findings(steamid, last_n)

    def _issue_findings(self, steamid: str, last_n: int = 20) -> tuple[int, list[dict]]:
        ids = [r["match_id"] for r in self.db.execute(
            "SELECT match_id FROM analyses WHERE steamid=? ORDER BY analyzed_at DESC LIMIT ?", (steamid, last_n))]
        if not ids:
            return 0, []
        q = ",".join("?" * len(ids))
        rows = self.db.execute(f"SELECT match_id,payload FROM findings WHERE steamid=? AND is_issue=1 AND match_id IN ({q})",
                               (steamid, *ids)).fetchall()
        return len(ids), [{"match_id": r["match_id"], **json.loads(r["payload"])} for r in rows]

    def export_rows(self) -> list[dict]:
        """Return a consistent export snapshot while holding the connection lock."""
        with self._lock:
            rows = self.db.execute(
                "SELECT payload, source_path FROM analyses ORDER BY analyzed_at, match_id, steamid"
            ).fetchall()
            return [{"result": json.loads(r["payload"]), "source_path": r["source_path"]} for r in rows]

    def all_rows(self) -> dict:
        with self._lock:
            return self._all_rows()

    def _all_rows(self) -> dict:
        return {"analyses": [dict(r) for r in self.db.execute("SELECT * FROM analyses")]}
