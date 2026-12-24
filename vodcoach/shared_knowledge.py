"""Shared CS2 knowledge foundation with explicit privacy boundaries."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import urlparse

DEFAULT_CORPUS_URL = "https://raw.githubusercontent.com/adrewgeroiv15888-dot/VOD-Coach-PRO/feature/cs2-replay-final-check/research-data/knowledge.json"
MAX_CORPUS_BYTES = 20 * 1024 * 1024


def _dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


_PRIVATE_EPISODE_KEYS = {
    "sourcefile", "sourcepath", "demopath", "demofile", "filepath", "filename",
    "steamid", "steamid64", "steamid2", "playersteamid", "attackersteamid",
    "victimsteamid", "assistersteamid", "playersteamid64", "attackersteamid64",
    "victimsteamid64", "assistersteamid64", "userid", "accountid", "playerid",
    "playername", "displayname", "name", "attacker", "victim", "assister",
    "player", "team", "teamname", "teamid", "profileurl", "faceitid",
    "faceiturl", "useremail", "email", "discordid", "ipaddress",
}


def _public_value(value):
    if isinstance(value, dict):
        clean = {}
        for key, item in value.items():
            normalized = re.sub(r"[^a-z0-9]", "", str(key).lower())
            if normalized in _PRIVATE_EPISODE_KEYS:
                continue
            clean[key] = _public_value(item)
        return clean
    if isinstance(value, list):
        return [_public_value(item) for item in value]
    if isinstance(value, str):
        return re.sub(r"\b\d{17}\b", "[redacted-id]", value)
    return value


def _public_episode(raw):
    """Recursively remove player identity and local file metadata before export."""
    return _public_value(dict(raw))


class SharedKnowledge:
    """Local cache of curated shared knowledge plus opt-in, export-only contributions."""
    def __init__(self, database):
        self.database = Path(database)
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self._last_sync_attempt = 0.0
        self._sync_state = {"status": "not_started", "last_sync": None, "error": None}
        with self._connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS shared_matches (
                source_id TEXT PRIMARY KEY, source TEXT NOT NULL, map_name TEXT,
                payload TEXT NOT NULL, imported_at REAL NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS contributions (
                contribution_id TEXT PRIMARY KEY, payload TEXT NOT NULL,
                created_at REAL NOT NULL, exported INTEGER NOT NULL DEFAULT 0)""")
            db.execute("CREATE INDEX IF NOT EXISTS ix_shared_map ON shared_matches(map_name)")

    def _connect(self):
        db = sqlite3.connect(self.database, timeout=30)
        db.row_factory = sqlite3.Row
        return db

    def import_corpus(self, corpus):
        if not isinstance(corpus, dict) or corpus.get("schema_version") != 1:
            raise ValueError("Неподдерживаемая версия общей базы (ожидается schema_version=1)")
        matches = corpus.get("matches")
        if not isinstance(matches, list) or len(matches) > 5000:
            raise ValueError("Поле matches должно содержать не более 5000 матчей")
        imported = 0
        with self._connect() as db:
            for item in matches:
                if not isinstance(item, dict):
                    continue
                source_id = str(item.get("source_match_id") or item.get("match_id") or "").strip()
                source = str(item.get("source") or "").strip().lower()
                map_name = str(item.get("map") or item.get("map_name") or "").strip()
                rounds = item.get("rounds")
                if not source_id or source not in {"hltv", "approved_user"} or not isinstance(rounds, list):
                    continue
                safe_rounds = [_public_episode(ep) for ep in rounds[:40]
                               if isinstance(ep, dict) and ep.get("kind") == "round_context"]
                if not safe_rounds:
                    continue
                safe = {"source": source, "source_match_id": source_id, "map": map_name,
                        "rounds": safe_rounds, "evidence_note": str(item.get("evidence_note") or
                        "Факты демо; экспертная оценка решений не подразумевается.")}
                db.execute("INSERT OR REPLACE INTO shared_matches VALUES (?,?,?,?,?)",
                           (source_id, source, map_name, _dump(safe), time.time()))
                imported += 1
        return {"imported": imported, "rejected_or_empty": len(matches) - imported}

    def status(self):
        with self._connect() as db:
            rows = db.execute("SELECT source,COUNT(*) n FROM shared_matches GROUP BY source").fetchall()
            pending = db.execute("SELECT COUNT(*) FROM contributions WHERE exported=0").fetchone()[0]
            total = db.execute("SELECT COUNT(*) FROM shared_matches").fetchone()[0]
            maps = [r[0] for r in db.execute("SELECT DISTINCT map_name FROM shared_matches WHERE map_name<>'' ORDER BY map_name")]
        return {"matches": total, "by_source": {r["source"]:r["n"] for r in rows},
                "maps": maps, "pending_contributions": pending, "sync_mode":"opt_in_public_corpus_refresh",
                "privacy":"Локальные демки не отправляются автоматически.", "remote_sync":dict(self._sync_state)}

    def sync_from_url(self, url=DEFAULT_CORPUS_URL, timeout=25):
        parsed = urlparse(str(url))
        if parsed.scheme != "https" or parsed.hostname != "raw.githubusercontent.com" or parsed.port not in (None, 443):
            raise ValueError("Общая база должна загружаться только по HTTPS с raw.githubusercontent.com")
        request = urllib.request.Request(str(url), headers={"User-Agent": "VODCoachPRO/1.0", "Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            final_url = urlparse(getattr(response, "geturl", lambda: str(url))())
            if final_url.scheme != "https" or final_url.hostname != "raw.githubusercontent.com":
                raise ValueError("Перенаправление за пределы raw.githubusercontent.com запрещено")
            raw = response.read(MAX_CORPUS_BYTES + 1)
        if len(raw) > MAX_CORPUS_BYTES:
            raise ValueError("Общий корпус превышает лимит 20 MiB")
        corpus = json.loads(raw.decode("utf-8"))
        result = self.import_corpus(corpus)
        self._sync_state = {"status": "success", "last_sync": time.time(), "error": None,
                            "imported": result["imported"], "url": str(url)}
        return result

    def sync_if_due(self, url=DEFAULT_CORPUS_URL, interval_seconds=21600):
        now = time.time()
        if now - self._last_sync_attempt < interval_seconds:
            return {"skipped": True, **self._sync_state}
        self._last_sync_attempt = now
        try:
            return self.sync_from_url(url, timeout=4)
        except (OSError, ValueError, TypeError) as exc:
            self._sync_state = {"status": "error", "last_sync": now, "error": str(exc)[:300],
                                "url": str(url)}
            return {"skipped": False, **self._sync_state}

    def contribute(self, match_id, episodes, consent):
        if consent is not True:
            raise ValueError("Нужно явное согласие на экспорт обезличенных игровых фактов")
        if not match_id or len(match_id)>160 or not isinstance(episodes,list) or not episodes:
            raise ValueError("Нужны match_id и непустой список эпизодов")
        safe = [_public_episode(e) for e in episodes[:500]
                if isinstance(e,dict) and e.get("kind")=="round_context"]
        if not safe:
            raise ValueError("Нет подходящих эпизодов round_context")
        cid = uuid.uuid4().hex
        opaque_match_id = str(match_id).strip()
        if not re.fullmatch(r"[a-fA-F0-9]{32,64}", opaque_match_id):
            opaque_match_id = hashlib.sha256(opaque_match_id.encode("utf-8")).hexdigest()
        bundle = {"schema_version":1,"contribution_id":cid,"source":"user_submission",
                  "source_match_id":opaque_match_id,"rounds":safe,"requires_review":True,
                  "notice":"Обезличенные факты; перед публикацией нужна проверка и разрешение на распространение."}
        with self._connect() as db:
            db.execute("INSERT INTO contributions VALUES (?,?,?,0)",(cid,_dump(bundle),time.time()))
        return bundle

    def search(self, context, limit=5):
        limit=max(1,min(int(limit),10))
        with self._connect() as db:
            rows=db.execute("SELECT payload FROM shared_matches ORDER BY imported_at DESC LIMIT 2000").fetchall()
        ranked=[]
        for row in rows:
            match=json.loads(row["payload"])
            for ep in match["rounds"]:
                target=context.get("map")
                score=1.0 if target and str(ep.get("map",match.get("map",""))).lower()==str(target).lower() else 0.0
                if target and score == 0.0:
                    continue
                alive=ep.get("alive") or {}
                diff=context.get("alive_diff")
                if diff is not None:
                    actual=int(alive.get("ct_alive_estimate",0))-int(alive.get("t_alive_estimate",0))
                    score=(score+(.5 if abs(actual-int(diff))<=1 else 0.0))/1.5
                ranked.append({"episode":ep,"source":match["source"],
                    "source_match_id":match["source_match_id"],"similarity":round(score,3)})
        ranked.sort(key=lambda x:x["similarity"],reverse=True)
        return {"matches":ranked[:limit],"scope":"curated_shared_corpus",
                "method":"Сопоставление карты и доступного численного контекста; не оценка правильности решения."}
