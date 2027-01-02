"""Local CS2 episode catalogue. Import is not verification of professional status.

The module stores measured demo facts and conservative, rule-derived episodes. It does
not label round wins as good decisions and does not require Ollama or network access.
"""
from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .analyzers.context import _initial_alive_count
from .demo_files import check_input
from .go_parser import load_demo_go
from .parser import load_demo

log = logging.getLogger("vodcoach.pro_knowledge")
DEMO_SUFFIXES = (".dem", ".dem.gz", ".dem.bz2", ".dem.zst", ".dem.zstd")


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str, separators=(",", ":"))


def _name(match, steamid: str) -> str:
    return str(match.players.get(str(steamid), {}).get("name") or steamid or "Unknown")


def _round_state(match, round_no: int) -> dict:
    rd = next((r for r in match.rounds if r.num == round_no), None)
    if rd is None:
        return {}
    kills = [k for k in match.kills if k.round == round_no and k.is_duel]
    all_deaths = [k for k in match.kills if k.round == round_no and k.victim
                  and k.victim_side in {"CT", "T"}]
    ct_dead = {k.victim for k in all_deaths if k.victim_side == "CT"}
    t_dead = {k.victim for k in all_deaths if k.victim_side == "T"}
    return {
        "ct_alive_estimate": max(0, _initial_alive_count(match, round_no, "CT") - len(ct_dead)),
        "t_alive_estimate": max(0, _initial_alive_count(match, round_no, "T") - len(t_dead)),
        "kills_recorded": len(kills),
        "winner_side": rd.winner_side,
        "round_start_tick": rd.start_tick,
        "round_end_tick": rd.end_tick,
    }


def extract_episodes(match, source_file: str, team: str = "") -> list[dict]:
    """Build round, engagement and utility episodes from facts normalized by the DEM parser."""
    episodes: list[dict] = []
    tick_rate = float(match.tick_rate or 64.0)
    from .analyzers.observations import postplants

    snapshots = match.map_snapshots or []
    plants = {row["round"]: row for row in postplants({
        "tick_rate": match.tick_rate, "map_snapshots": snapshots,
        "rounds": [{"round": r.num, "start_tick": r.start_tick, "end_tick": r.end_tick} for r in match.rounds],
        "bomb_events": getattr(match, "bomb_events", []),
        "kills": [{"round": k.round, "tick": k.tick, "victim": k.victim} for k in match.kills],
    }, team_context=True)}
    for rd in match.rounds:
        state = _round_state(match, rd.num)
        round_kills = [k for k in match.kills if k.round == rd.num and k.is_duel]
        round_grenades = [g for g in match.grenade_trajectories if g.get("round") == rd.num]
        round_items = [e for e in match.item_events if e.get("round") == rd.num]
        round_snaps = [s for s in snapshots if int(s.get("round", -1)) == rd.num]
        episodes.append({
            "episode_id": f"{match.match_id}:r{rd.num}:round",
            "match_id": match.match_id, "map": match.map_name, "round": rd.num,
            "kind": "round_context", "team": team, "source_file": source_file,
            "start_tick": rd.start_tick, "end_tick": rd.end_tick,
            "duration_seconds": round(max(0, rd.end_tick-rd.start_tick)/tick_rate, 2),
            "side_winner": rd.winner_side, "player_count": len(match.players),
            "postplant": plants.get(rd.num), "alive": state, "kills": len(round_kills), "grenades": len(round_grenades),
            "item_events": len(round_items), "position_samples": len(round_snaps),
            "facts": {
                "kill_events": [{
                    "tick": k.tick, "attacker": _name(match, k.attacker),
                    "victim": _name(match, k.victim), "attacker_side": k.attacker_side,
                    "victim_side": k.victim_side, "weapon": k.weapon,
                    "headshot": k.headshot, "assister": _name(match, k.assister) if k.assister else None
                } for k in round_kills],
                "grenade_types": [str(g.get("type") or "unknown") for g in round_grenades],
                "purchase_events": [{
                    "tick": e.get("tick"), "player": e.get("name"),
                    "item": e.get("item"), "action": e.get("action")
                } for e in round_items[:80]],
            },
            "quality": {
                "has_positions": bool(round_snaps),
                "has_grenades": bool(round_grenades),
                "has_item_events": bool(round_items),
                "has_kills": bool(round_kills),
            },
        })
        # A kill is an observable contact, not automatically a mistake or a good decision.
        for index, kill in enumerate(round_kills):
            before = [s for s in round_snaps if int(s.get("tick", 0)) <= kill.tick]
            victim_sid = str(kill.victim or "")
            victim_before = [s for s in before if str(s.get("steamid", s.get("player_steamid", ""))) == victim_sid]
            last = max(victim_before, key=lambda s: int(s.get("tick", 0))) if victim_before else None
            episodes.append({
                "episode_id": f"{match.match_id}:r{rd.num}:contact{index+1}",
                "match_id": match.match_id, "map": match.map_name, "round": rd.num,
                "kind": "contact", "team": team, "source_file": source_file,
                "start_tick": kill.tick, "end_tick": kill.tick,
                "time_remaining_seconds": round(max(0, rd.end_tick-kill.tick)/tick_rate, 2),
                "attacker": _name(match, kill.attacker), "victim": _name(match, kill.victim),
                "attacker_side": kill.attacker_side, "victim_side": kill.victim_side,
                "weapon": kill.weapon, "headshot": bool(kill.headshot),
                "assister": _name(match, kill.assister) if kill.assister else None,
                "victim_last_snapshot": last,
                "evidence_limits": [
                    "Демо подтверждает контакт и результат, но не доказывает сам по себе качество решения.",
                    "Позиционные снимки редкие; они не являются точным маршрутом.",
                    "Информация игрока, голосовая связь и видимость могут быть неизвестны."
                ],
            })
    return episodes


class ProKnowledge:
    def __init__(self, database: Path, demo_dir: Path):
        self.database = Path(database)
        self.demo_dir = Path(demo_dir)
        self.demo_dir.mkdir(parents=True, exist_ok=True)
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._job: dict | None = None
        self._shutdown_event = threading.Event()
        self._worker: threading.Thread | None = None
        self._init_db()

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(self.database, timeout=30)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA busy_timeout=30000")
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                yield db
        finally:
            db.close()

    def _init_db(self):
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=NORMAL")
            db.execute("""CREATE TABLE IF NOT EXISTS demos (
                match_id TEXT PRIMARY KEY, source_file TEXT NOT NULL, map_name TEXT,
                parsed_at REAL NOT NULL, team TEXT, rounds INTEGER NOT NULL,
                episodes INTEGER NOT NULL, warnings TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS episodes (
                episode_id TEXT PRIMARY KEY, match_id TEXT NOT NULL, map_name TEXT,
                round_no INTEGER, kind TEXT, team TEXT, tick INTEGER,
                payload TEXT NOT NULL,
                FOREIGN KEY(match_id) REFERENCES demos(match_id) ON DELETE CASCADE)""")
            db.execute("""CREATE TABLE IF NOT EXISTS private_notes(
                episode_id TEXT PRIMARY KEY, category TEXT NOT NULL, note TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS library_sources(
                match_id TEXT PRIMARY KEY REFERENCES demos(match_id) ON DELETE CASCADE,
                digest TEXT UNIQUE NOT NULL, label TEXT NOT NULL, declared_at REAL NOT NULL,
                quality TEXT NOT NULL)""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_episode_map_kind ON episodes(map_name, kind)")
            db.execute("CREATE INDEX IF NOT EXISTS idx_episode_map_kind_round_tick ON episodes(map_name, kind, round_no, tick)")
            db.execute("CREATE INDEX IF NOT EXISTS idx_episode_match ON episodes(match_id)")
            db.execute("CREATE INDEX IF NOT EXISTS idx_demo_parsed_at ON demos(parsed_at)")

    def status(self) -> dict:
        with self._connect() as db:
            demos = db.execute("SELECT COUNT(*) FROM demos").fetchone()[0]
            episodes = db.execute("SELECT COUNT(*) FROM episodes").fetchone()[0]
            maps = [r[0] for r in db.execute("SELECT DISTINCT map_name FROM demos ORDER BY map_name")]
            by_kind = {r["kind"]: r["n"] for r in db.execute(
                "SELECT kind, COUNT(*) n FROM episodes GROUP BY kind")}
            recent = [dict(r) for r in db.execute(
                "SELECT source_file,map_name,rounds,episodes,parsed_at,team FROM demos ORDER BY parsed_at DESC LIMIT 8")]
        with self._lock:
            job = dict(self._job) if self._job else None
        return {"demo_dir": str(self.demo_dir), "database": str(self.database),
                "demos": demos, "episodes": episodes, "maps": maps,
                "by_kind": by_kind, "recent": recent, "job": job}

    def start_import(self, folder: str | None = None, *, source="", rights=False) -> dict:
        target = Path(folder).expanduser() if folder else self.demo_dir
        if not target.exists() or not target.is_dir():
            raise ValueError(f"Папка не найдена: {target}")
        files = []
        for candidate in target.rglob("*"):
            if candidate.is_symlink() or not candidate.name.lower().endswith(DEMO_SUFFIXES) or not candidate.is_file():
                continue
            files.append(candidate)
            if len(files) > 100:
                raise ValueError("Выбери папку не более чем со 100 DEM.")
        files.sort()
        if not files:
            raise ValueError(f"В папке нет демок .dem/.dem.gz/.dem.bz2/.dem.zst: {target}")
        source = source.strip()
        if rights is not True or not 1 <= len(source) <= 240:
            raise ValueError("Укажи происхождение DEM и подтверди право локального использования.")
        with self._lock:
            if self._worker and self._worker.is_alive():
                raise RuntimeError("Предыдущий импорт ещё завершает работу")
            if self._job and self._job.get("status") == "running":
                raise RuntimeError("Импорт уже выполняется")
            self._shutdown_event.clear()
            job_id = uuid.uuid4().hex[:12]
            self._job = {"job_id": job_id, "status": "running", "total": len(files),
                         "processed": 0, "imported": 0, "skipped": 0, "failed": 0,
                         "current": "", "errors": [], "started_at": time.time()}
        worker = threading.Thread(target=self._run_import, args=(files,source,time.time()), daemon=True,
                                   name=f"pro-knowledge-{job_id}")
        with self._lock:
            self._worker = worker
        try:
            worker.start()
        except RuntimeError as exc:
            with self._lock:
                if self._job and self._job.get("job_id") == job_id:
                    self._job.update({"status": "failed", "error": str(exc)[:500],
                                      "finished_at": time.time()})
                    self._worker = None
            raise ValueError("Не удалось запустить импорт базы знаний.") from exc
        with self._lock:
            return dict(self._job)

    def _import_reference(self, path, source, declared_at):
        if not check_input(path):
            raise ValueError("Пустая DEM")
        initial = path.stat()
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        with self._connect() as db:
            if db.execute("SELECT 1 FROM library_sources WHERE digest=?", (digest,)).fetchone():
                return False
        # The Go parser does not fetch optional radar assets.
        match = load_demo_go(path)
        current=path.stat()
        if (initial.st_size,initial.st_mtime_ns,initial.st_ino)!=(current.st_size,current.st_mtime_ns,current.st_ino):
            raise ValueError("DEM изменилась во время импорта")
        rounds={r.num:r for r in match.rounds}
        if (not match.match_id or not match.map_name or not rounds or len(rounds)!=len(match.rounds)
                or not match.tick_rate or match.tick_rate<=0 or len(match.players)<2
                or any(r.num<=0 or not 0<=r.start_tick<r.end_tick for r in match.rounds)
                or any(k.round not in rounds or not rounds[k.round].start_tick<=k.tick<=rounds[k.round].end_tick
                       for k in match.kills if k.is_duel)):
            raise ValueError("Нет надёжной шкалы раундов или игроков")
        episodes = extract_episodes(match, path.name)
        warnings = getattr(match,"warnings",[])
        quality = "limited" if warnings or not match.map_snapshots or not match.kills else "parsed"
        for e in episodes:
            e["origin"]="library_import"
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM demos WHERE match_id=?", (match.match_id,)).fetchone():
                return False
            db.execute("INSERT INTO demos VALUES (?,?,?,?,?,?,?,?)", (
                match.match_id,path.name,match.map_name,time.time(),"",len(rounds),len(episodes),_json(warnings)))
            db.execute("INSERT INTO library_sources VALUES(?,?,?,?,?)",
                       (match.match_id,digest,source,declared_at,quality))
            db.executemany("INSERT INTO episodes VALUES (?,?,?,?,?,?,?,?)", [
                (e["episode_id"],match.match_id,e.get("map"),e.get("round"),e.get("kind"),"",
                 e.get("start_tick"),_json(e)) for e in episodes])
        return True

    def _run_import(self, files: list[Path], source: str, declared_at: float):
        try:
            for path in files:
                with self._lock:
                    if self._shutdown_event.is_set() or not self._job or self._job["status"] != "running":
                        return
                    self._job["current"] = path.name
                try:
                    added = self._import_reference(path,source,declared_at)
                    with self._lock:
                        self._job["imported" if added else "skipped"] += 1
                except Exception as exc:  # noqa: BLE001 - isolate invalid files in the local batch
                    if not self._shutdown_event.is_set():
                        log.warning("Local reference import failed (%s)", type(exc).__name__)
                        with self._lock:
                            self._job["failed"] += 1
                            self._job["errors"].append({"file": path.name, "error": str(exc)[:500]})
                            self._job["errors"] = self._job["errors"][-20:]
                finally:
                    with self._lock:
                        if self._job:
                            self._job["processed"] += 1
        finally:
            with self._lock:
                if self._job:
                    if self._shutdown_event.is_set():
                        self._job["status"] = "cancelled"
                    elif self._job.get("status") == "running":
                        self._job["status"] = "completed"
                    self._job["finished_at"] = time.time()
                    self._job["current"] = ""
                self._worker = None

    def shutdown(self) -> None:
        self._shutdown_event.set()
        with self._lock:
            if self._job and self._job.get("status") == "running":
                self._job["status"] = "cancelled"
            worker = self._worker
        from .go_parser import shutdown_parser_processes
        shutdown_parser_processes()
        if worker and worker is not threading.current_thread():
            worker.join(timeout=5)

    def learn_file(self, source_file: str, match=None) -> dict:
        """Automatically learn factual episodes from a demo after a successful player analysis.

        Reuses the parsed match from the local demo cache when the caller provides it;
        falls back to parsing the source file when no cached object is available.
        """
        path = Path(source_file).expanduser()
        if not path.is_file() or not path.name.lower().endswith(DEMO_SUFFIXES):
            raise ValueError(f"Файл демки не найден или формат не поддерживается: {path}")
        match = match or load_demo(path)
        episodes = extract_episodes(match, str(path))
        for episode in episodes:
            episode["origin"] = "player_analysis"
        with self._connect() as db:
            exists = db.execute("SELECT 1 FROM demos WHERE match_id=?", (match.match_id,)).fetchone()
            if exists:
                return {"status": "already_learned", "match_id": match.match_id, "episodes": 0}
            db.execute("INSERT INTO demos VALUES (?,?,?,?,?,?,?,?)", (
                match.match_id, str(path), match.map_name, time.time(), "",
                len(match.rounds), len(episodes), _json(getattr(match, "warnings", []))))
            db.executemany("INSERT INTO episodes VALUES (?,?,?,?,?,?,?,?)", [
                (e["episode_id"], match.match_id, e.get("map"), e.get("round"),
                 e.get("kind"), e.get("team"), e.get("start_tick"), _json(e))
                for e in episodes
            ])
        return {"status": "learned", "match_id": match.match_id, "episodes": len(episodes),
                "map": match.map_name, "rounds": len(match.rounds)}

    def annotate(self, episode_id: str, category: str, note: str):
        if category not in ("hypothesis", "observation", "principle") or len(note) > 2000:
            raise ValueError("Неверная категория или длина заметки")
        with self._connect() as db:
            if not db.execute("SELECT 1 FROM episodes WHERE episode_id=?", (episode_id,)).fetchone():
                raise ValueError("Нет такого эпизода")
            db.execute("INSERT OR REPLACE INTO private_notes VALUES(?,?,?)", (episode_id, category, note.strip()))

    def notes(self):
        with self._connect() as db:
            return {k: {"category": category, "note": note}
                    for k, category, note in db.execute("SELECT * FROM private_notes")}

    def list_episodes(self, map_name: str = "", kind: str = "", limit: int = 100) -> list[dict]:
        limit = max(1, min(int(limit), 300))
        query = """SELECT e.payload,s.label,s.digest,s.quality,s.declared_at FROM episodes e
            JOIN demos d ON d.match_id=e.match_id LEFT JOIN library_sources s ON s.match_id=e.match_id WHERE 1=1"""
        args: list = []
        if map_name:
            query += " AND e.map_name=?"; args.append(map_name)
        if kind:
            query += " AND e.kind=?"; args.append(kind)
        query += " ORDER BY d.parsed_at DESC, e.round_no DESC, e.tick DESC LIMIT ?"; args.append(limit)
        with self._connect() as db:
            return [{**json.loads(r[0]),"provenance":{"label": r["label"],"sha256": r["digest"],
                     "rights_declared_at": r["declared_at"],"quality": r["quality"] or "unknown",
                     "professional_verified": False}} for r in db.execute(query,args)]

    def find_similar(self, context: dict, limit: int = 5) -> dict:
        """Transparent weighted matching over known fields; unknown values are not treated as matches."""
        map_name = str(context.get("map") or "")
        if "postplant" in context:
            plant = context["postplant"]
            matches = []
            if (not map_name or not isinstance(plant, dict) or plant.get("site") not in ("A", "B")
                    or any(type(plant.get(k)) is not int or not 0 <= plant[k] <= 5 for k in ("ct", "t"))):
                return {"matches": [], "warning": "Нет точных данных о пленте или составе команд."}
            with self._connect() as db:
                rows = db.execute("""
                    SELECT e.payload FROM episodes e JOIN demos d ON d.match_id=e.match_id
                    WHERE e.map_name=? AND e.kind='round_context' AND e.match_id<>?
                    ORDER BY d.parsed_at DESC, e.round_no DESC
                """, (map_name, str(context.get("match_id") or "")))
                for row in rows:
                    ep = json.loads(row[0])
                    source = ep.get("postplant") or {}
                    if all(source.get(k) == plant[k] for k in ("site", "ct", "t")):
                        matches.append({"episode": ep, "matched": ["карта", "плент", "живые CT и T"]})
                        if len(matches) >= max(1, min(int(limit), 10)):
                            break
            return {"matches": matches, "method": "Точное совпадение карты, плента и числа живых при установке."}
        candidates = self.list_episodes(map_name=map_name, kind="round_context", limit=300) if map_name else []
        if not candidates:
            candidates = self.list_episodes(kind="round_context", limit=300)
        weights = {"map": 4.0, "alive_diff": 2.0, "grenades": 0.5}
        ranked = []
        for ep in candidates:
            score = 0.0; possible = 0.0; matched = []
            for key, weight in weights.items():
                target = context.get(key)
                if target is None:
                    continue
                possible += weight
                if key == "map" and str(ep.get("map", "")).lower() == str(target).lower():
                    score += weight; matched.append("та же карта")
                elif key == "alive_diff":
                    alive = ep.get("alive") or {}
                    if any(alive.get(k) is None for k in ("ct_alive_estimate", "t_alive_estimate")):
                        continue
                    diff = int(alive["ct_alive_estimate"])-int(alive["t_alive_estimate"])
                    if abs(diff-int(target)) <= 1:
                        score += weight; matched.append("похожее соотношение живых")
                elif key == "grenades" and ep.get("grenades") is not None and abs(int(ep["grenades"])-int(target)) <= 2:
                    score += weight
                    matched.append("похожее число гранат")
            confidence = round(score / possible, 3) if possible else 0.0
            ranked.append({"episode": ep, "similarity": confidence, "matched": matched})
        ranked.sort(key=lambda x: x["similarity"], reverse=True)
        return {"matches": ranked[:max(1, min(int(limit), 10))],
                "method": "Структурное сравнение известных полей; это поиск похожего контекста, не экспертная оценка решения.",
                "warning": "В текущей версии side/информация игрока и тактические намерения не считаются совпавшими без прямых данных."}
