"""Local SQLite storage. All data stays on the machine."""
from __future__ import annotations

import gzip
import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import threading
import time
import uuid
import zlib
from contextlib import contextmanager
from pathlib import Path

from .demo_files import CHUNK_SIZE, EncodedSnapshots, from_json, source_stamp


def default_db_path() -> Path:
    from .paths import ensure_dirs
    return ensure_dirs()["data"] / "vodcoach.sqlite"


SCHEMA = """
CREATE TABLE IF NOT EXISTS parsed_origins(
  cache_key TEXT PRIMARY KEY, source TEXT NOT NULL, binding TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS analysis_origins(
  match_id TEXT, steamid TEXT, binding TEXT NOT NULL, PRIMARY KEY(match_id, steamid));
CREATE TABLE IF NOT EXISTS replay_origins(
  match_id TEXT PRIMARY KEY, record TEXT NOT NULL CHECK(length(record) <= 512));
CREATE TABLE IF NOT EXISTS analyses(
  match_id TEXT, steamid TEXT, analyzed_at REAL, map_name TEXT, player_name TEXT,
  role_used TEXT, team_analysis INTEGER, source_path TEXT, payload TEXT,
  PRIMARY KEY(match_id, steamid));
CREATE INDEX IF NOT EXISTS ix_development_history ON analyses(steamid, analyzed_at DESC, match_id);
CREATE TABLE IF NOT EXISTS development_seen(
  seq INTEGER PRIMARY KEY, steamid TEXT NOT NULL, match_id TEXT NOT NULL, UNIQUE(steamid,match_id));
CREATE TABLE IF NOT EXISTS captain_cards(
  id TEXT PRIMARY KEY, owner TEXT NOT NULL, created REAL NOT NULL, payload TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_captain_owner ON captain_cards(owner,created DESC);
CREATE TABLE IF NOT EXISTS practice_history(
  steamid TEXT NOT NULL, task TEXT NOT NULL, completed REAL NOT NULL, cutoff INTEGER NOT NULL,
  payload TEXT NOT NULL, PRIMARY KEY(steamid, task));
CREATE TABLE IF NOT EXISTS findings(
  match_id TEXT, steamid TEXT, key TEXT, level TEXT, confidence REAL, is_issue INTEGER, severity REAL, payload TEXT);
CREATE INDEX IF NOT EXISTS ix_f ON findings(steamid, key);
CREATE INDEX IF NOT EXISTS ix_findings_steam_issue_match ON findings(steamid, is_issue, match_id);
"""


# High-volume replay telemetry is stored as a compressed sidecar, not one SQLite TEXT value.
# SQLite remains the index and source of truth for compact analysis metadata/findings.
log = logging.getLogger("vodcoach.store")


TELEMETRY_FIELDS = (
    "timeline", "map_snapshots", "grenade_trajectories", "item_events", "player_stats", "error_timeline",
    "shot_events", "damage_events", "bomb_events", "blind_events",
    "chat_events", "raw_events", "event_counts", "kill_events",
)


def _field_digest(value, output=None):
    """Hash exactly the UTF-8 JSON written, batching large row arrays."""
    digest = hashlib.sha256()

    def emit(chunk):
        digest.update(chunk)
        if output is not None:
            output.write(chunk)

    def encode(data):
        return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()

    if isinstance(value, EncodedSnapshots) and output is not None:
        # Same canonical UTF-8 JSON as the list encoder. Hash and compress
        # the verified slice without rebuilding every frame in the parent.
        for start in range(0, len(value.data), CHUNK_SIZE):
            emit(value.data[start:start + CHUNK_SIZE])
    elif isinstance(value, list):
        emit(b"[")
        for start in range(0, len(value), 512):
            if start:
                emit(b",")
            emit(encode(value[start:start + 512])[1:-1])
        emit(b"]")
    else:
        emit(encode(value))
    return digest.hexdigest()


def _write_fields(stream, telemetry):
    manifest = {}
    stream.write(b"{")
    for key, value in telemetry.items():
        if isinstance(value, EncodedSnapshots) and key != "map_snapshots":
            raise ValueError("invalid snapshot field")
        if manifest:
            stream.write(b",")
        stream.write(json.dumps(key).encode() + b":")
        manifest[key] = _field_digest(value, stream)
    stream.write(b"}")
    return manifest


def _valid_field(key, value):
    if key == "timeline":
        return (isinstance(value, dict) and type(value.get("version", 1)) is int
                and isinstance(value.get("events", []), list))
    if key == "player_stats":
        return isinstance(value, dict) and all(isinstance(v, dict) for v in value.values())
    if key == "event_counts":
        return isinstance(value, dict) and all(type(v) is int and v >= 0 for v in value.values())
    if not isinstance(value, list):
        return False
    for row in value:
        if not isinstance(row, dict):
            return False
        if any(row.get(k) is not None and type(row[k]) is not int
               for k in ("round", "tick", "start_tick", "throw_tick")):
            return False
        if row.get("fields") is not None and not isinstance(row["fields"], dict):
            return False
        points = row.get("points")
        if points is not None and (not isinstance(points, list) or any(not isinstance(p, dict) for p in points)):
            return False
    return True


def _matches_index(index, rebuilt):
    # Reuse the canonical bounds, tick fallbacks and source ordering, including grenades.
    events = index.get("events")
    if not isinstance(events, list) or len(events) != len(rebuilt["events"]):
        return False
    diagnostics = index.get("diagnostics", {})
    if not isinstance(diagnostics, dict) or diagnostics.get("indexed", len(events)) != len(events):
        return False
    for event, expected in zip(events, rebuilt["events"]):
        if not isinstance(event, dict) or event.get("source") != expected["source"]:
            return False
        for key in ("index", "round_id", "tick"):
            if type(event.get(key)) is not int or event[key] != expected[key]:
                return False
    return True


def _decode_telemetry(data: bytes):
    """Avoid a second, decoded copy of the full sidecar before field validation."""
    if from_json is not None:
        try:
            return from_json(data, cache_strings="keys", allow_partial=False)
        except (TypeError, ValueError):
            # Older decoder options or input outside its supported JSON subset.
            # Preserve the original reader's compatibility and corruption errors.
            pass
    return json.loads(data)


def _merge_telemetry(result, data, manifest):
    if not isinstance(data, dict) or not data or not isinstance(manifest, dict):
        raise ValueError("invalid telemetry payload")
    damaged = bool(manifest and data.keys() != manifest.keys())
    for key, value in data.items():
        if (key not in TELEMETRY_FIELDS or key in result or not _valid_field(key, value)
                or (manifest and manifest.get(key) != _field_digest(value))):
            damaged = True
            continue
        result[key] = value
    if damaged:
        raise ValueError("неполные или повреждённые поля sidecar")


class Store:
    def __init__(self, path: str | Path | None = None):
        self.path = str(path or default_db_path())
        self.telemetry_dir = Path(self.path).resolve().parent / (Path(self.path).name + ".telemetry")
        self.telemetry_dir.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, check_same_thread=False, timeout=10)
        self.db.row_factory = sqlite3.Row
        # Bind the displayed summary to the same SQLite snapshot, without reading sidecars.
        self.db.create_function("report_revision", 2, lambda at, payload:
                                self._report_revision({"analyzed_at": at, "payload": payload}))
        self._proof_cache = {}
        self._proof_gate = threading.Lock()
        self._import_gate = threading.Lock()
        self._lock = threading.RLock()   # one connection shared by server threads: serialize all access
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA busy_timeout=5000")
        self.db.executescript(SCHEMA)
        # One-time registration of reports saved by versions before practice history.
        with self.db:
            if not self.db.execute("SELECT 1 FROM development_seen LIMIT 1").fetchone():
                self.db.execute("""INSERT OR IGNORE INTO development_seen(steamid,match_id)
                                SELECT steamid,match_id FROM analyses""")
        self._cleanup_orphan_telemetry()

    def _cleanup_orphan_telemetry(self) -> None:
        """Remove stale sidecars left behind by a crash, without touching recent writes."""
        if self.telemetry_dir.resolve() != self.telemetry_dir:
            return
        with self._lock, self.db:
            # Exclude another process publishing files before committing its rows.
            try:
                self.db.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError:
                return
            rows = self.db.execute("SELECT payload FROM analyses")
            referenced = set()
            for row in rows:
                try:
                    filename = json.loads(row["payload"]).get("_telemetry_file")
                except (AttributeError, TypeError, ValueError, RecursionError):
                    return  # Cannot prove which sidecars are orphaned.
                if filename is not None:
                    if not isinstance(filename, str) or Path(filename).name != filename or "/" in filename or "\\" in filename:
                        return
                    referenced.add(os.path.normcase(filename))

            cutoff = time.time() - 24 * 60 * 60
            for path in self.telemetry_dir.iterdir():
                if not path.is_file() or os.path.normcase(path.name) in referenced:
                    continue
                if path.is_symlink() or not re.fullmatch(r"[a-f0-9]{64}-[a-f0-9]{32}\.json\.gz(?:\.\d+\.tmp)?", path.name):
                    continue
                try:
                    if path.stat().st_mtime < cutoff:
                        path.unlink(missing_ok=True)
                except OSError:
                    log.warning("Не удалось удалить осиротевший файл телеметрии %s", path, exc_info=True)

    def backup_to(self, destination: str | Path) -> Path:
        """Create a consistent copy of the match database and telemetry sidecars."""
        target = Path(destination).expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        if target == Path(self.path).resolve():
            return target
        if target.exists():
            raise FileExistsError(f"Файл базы уже существует: {target}")
        telemetry_target = target.parent / (target.name + ".telemetry")
        if telemetry_target.exists():
            if any(telemetry_target.iterdir()):
                raise FileExistsError(f"Папка телеметрии уже существует и не пуста: {telemetry_target}")
            telemetry_target.rmdir()
        temp_target = target.with_name(target.name + ".moving")
        temp_telemetry = telemetry_target.with_name(telemetry_target.name + ".moving")
        try:
            with self._lock:
                destination_db = sqlite3.connect(str(temp_target))
                try:
                    self.db.backup(destination_db)
                    destination_db.commit()
                finally:
                    # Windows cannot atomically rename an open SQLite file.
                    destination_db.close()
                if self.telemetry_dir.is_dir():
                    shutil.copytree(self.telemetry_dir, temp_telemetry, dirs_exist_ok=True)
            temp_target.replace(target)
            if temp_telemetry.exists():
                temp_telemetry.replace(telemetry_target)
            return target
        except Exception:
            temp_target.unlink(missing_ok=True)
            if temp_telemetry.is_dir():
                shutil.rmtree(temp_telemetry, ignore_errors=True)
            raise

    def close(self) -> None:
        """Close the persistent SQLite connection during application shutdown."""
        with self._lock:
            self.db.close()

    def integrity_check(self) -> list:
        with self._lock:
            return [r[0] for r in self.db.execute("PRAGMA integrity_check").fetchall()]

    def save(self, result: dict, source_path: str = "") -> str:
        with self._lock:
            return self._save(result, source_path)

    @staticmethod
    def _binding(*values):
        return hashlib.sha256(json.dumps(values, separators=(",", ":")).encode()).hexdigest()

    def _parsed_source(self, origin, path):
        if source_stamp(path) != origin["stamp"]:
            raise ValueError("Исходный файл изменился до сохранения результата.")
        key, cache = origin.get("key"), origin.get("cache")
        source = origin.get("source")
        if source is not None and not re.fullmatch("[0-9a-f]{64}", source):
            raise ValueError("Неверная запись источника разбора.")
        if not cache:
            return source
        if not re.fullmatch("[0-9a-f]{32}", key) or not re.fullmatch("[0-9a-f]{64}", cache):
            raise ValueError("Неверная запись кэша разбора.")
        if "source" in origin:  # Only a fresh native receipt can mint this binding.
            self.db.execute("DELETE FROM parsed_origins WHERE cache_key=?", (key,))
            if source:
                binding = self._binding("parse-1", key, origin["mid"], cache, source)
                self.db.execute("INSERT INTO parsed_origins VALUES(?,?,?)", (key, source, binding))
                self.db.execute("DELETE FROM parsed_origins WHERE rowid NOT IN "
                                "(SELECT rowid FROM parsed_origins ORDER BY rowid DESC LIMIT 32)")
            return source
        row = self.db.execute("SELECT source, binding FROM parsed_origins WHERE cache_key=?", (key,)).fetchone()
        if not row:
            return None
        if row["binding"] != self._binding("parse-1", key, origin["mid"], cache, row["source"]):
            raise ValueError("Кэш разбора изменился. Повторите разбор демки.")
        return row["source"]

    def record_scan(self, origin, path):
        with self._lock, self.db:
            self._parsed_source(origin, path)

    def save_analysis(self, result, source_path, origin):
        with self._lock:
            if result["match_id"] != origin["mid"]:
                raise ValueError("Неверный матч анализа.")
            return self._save(result, source_path, origin=origin)

    def _telemetry_path(self, match_id: str, steamid: str, token: str | None = None) -> Path:
        key = hashlib.sha256(f"{match_id}|{steamid}".encode()).hexdigest()
        suffix = f"-{token}" if token else ""
        return self.telemetry_dir / f"{key}{suffix}.json.gz"

    def _remove_telemetry_file(self, filename: str | None) -> None:
        if not isinstance(filename, str) or not re.fullmatch(r"[a-f0-9]{64}(?:-[a-f0-9]{32})?\.json\.gz", filename):
            return
        try:
            (self.telemetry_dir / filename).unlink(missing_ok=True)
        except OSError:
            log.warning("Не удалось удалить файл телеметрии %s", filename, exc_info=True)

    def _save(self, result: dict, source_path: str = "", *, open_telemetry=None, origin=None) -> str:
        mid, sid = result["match_id"], result["steamid"]
        existing = self.db.execute(
            "SELECT payload FROM analyses WHERE match_id=? AND steamid=?", (mid, sid)
        ).fetchone()
        old_filename = None
        if existing:
            try:
                old_filename = json.loads(existing["payload"]).get("_telemetry_file")
            except (TypeError, ValueError):
                pass

        compact = dict(result)
        official = (result.get("player_stats") or {}).get(sid) or {}
        if official.get("rating") is not None:
            compact["history_rating"] = official["rating"]
        telemetry = {key: compact.pop(key) for key in TELEMETRY_FIELDS if key in compact}
        new_path = None
        if any(value for value in telemetry.values()):
            new_path = self._telemetry_path(mid, sid, uuid.uuid4().hex)
            tmp = new_path.with_suffix(new_path.suffix + f".{os.getpid()}.tmp")
            try:
                # Stream JSON directly into gzip: do not create a second giant string in RAM.
                with (open_telemetry(tmp) if open_telemetry else tmp.open("wb")) as raw, gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=6) as zipped:
                    compact["_telemetry_manifest"] = _write_fields(zipped, telemetry)
                os.replace(tmp, new_path)
            finally:
                tmp.unlink(missing_ok=True)
            compact["_telemetry_file"] = new_path.name
        else:
            # Keep explicit empty collections in the compact row for stable API contracts.
            compact.update(telemetry)

        try:
            payload = json.dumps(compact, ensure_ascii=False, separators=(",", ":"))
            analyzed_at = time.time()
            revision = self._report_revision({"analyzed_at": analyzed_at, "payload": payload})
            with self.db:
                self.db.execute("DELETE FROM analysis_origins WHERE match_id=? AND steamid=?", (mid, sid))
                if origin and (source := self._parsed_source(origin, source_path)):
                    binding = self._binding("analysis-1", mid, sid, revision, source)
                    self.db.execute("INSERT INTO analysis_origins VALUES(?,?,?)", (mid, sid, binding))
                self.db.execute("DELETE FROM findings WHERE match_id=? AND steamid=?", (mid, sid))
                self.db.execute("INSERT OR REPLACE INTO analyses VALUES(?,?,?,?,?,?,?,?,?)",
                                (mid, sid, analyzed_at, result["map_name"], result["player_name"], result["role_used"],
                                 int(result["team_analysis"]), source_path, payload))
                self.db.execute("INSERT OR IGNORE INTO development_seen(steamid,match_id) VALUES(?,?)",
                                (sid,mid))
                for finding in result["findings"]:
                    self.db.execute("INSERT INTO findings VALUES(?,?,?,?,?,?,?,?)",
                                    (mid, sid, finding["key"], finding["level"], finding["confidence"],
                                     int(finding["is_issue"]), finding["severity"],
                                     json.dumps(finding, ensure_ascii=False, separators=(",", ":"))))
        except Exception:
            if new_path is not None:
                self._remove_telemetry_file(new_path.name)
            raise

        if old_filename and old_filename != (new_path.name if new_path else None):
            self._remove_telemetry_file(old_filename)
        return revision

    def tactical_snapshot(self, match_id: str, steamid: str):
        with self._lock:
            row = self.db.execute("SELECT payload FROM analyses WHERE match_id=? AND steamid=?",
                                  (match_id, steamid)).fetchone()
        if row:
            return row["payload"], self._hydrate(row["payload"], telemetry_only=True)
        return None

    def commit_tactics(self, match_id: str, steamid: str, original: str, episodes: list, key: str) -> bool:
        # Keep the telemetry reference, notes, timestamps and other players unchanged.
        payload = json.loads(original)
        payload.update(tactical_episodes=episodes, tactical_episodes_version=2, tactical_map_key=key)
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        with self._lock, self.db:
            return self.db.execute(
                "UPDATE analyses SET payload=? WHERE match_id=? AND steamid=? AND payload=?",
                (encoded, match_id, steamid, original),
            ).rowcount == 1

    def _hydrate(self, payload: str, *, telemetry_only: bool = False, telemetry_limit=None) -> dict:
        from .timeline import TIMELINE_VERSION, timeline

        result = json.loads(payload)
        manifest = result.pop("_telemetry_manifest", {})
        filename = result.pop("_telemetry_file", None)
        if filename:
            # Never allow a database value to escape the dedicated telemetry directory.
            if Path(filename).name != filename or "/" in filename or "\\" in filename:
                raise ValueError("invalid telemetry sidecar reference")
            path = self.telemetry_dir / filename
            try:
                with gzip.open(path, "rb") as stream:
                    if telemetry_limit is None:
                        if not telemetry_only and isinstance(manifest, dict) and manifest:
                            telemetry = _decode_telemetry(stream.read())
                        else:
                            telemetry = json.load(stream)
                    else:
                        # The gzip trailer is only a preflight hint. Bound actual inflation too.
                        with path.open("rb") as raw:
                            raw.seek(-4, os.SEEK_END)
                            if int.from_bytes(raw.read(4),"little") > telemetry_limit:
                                raise OverflowError("Телеметрия превышает оставшийся лимит экспорта.")
                        data = stream.read(telemetry_limit + 1)
                        if len(data) > telemetry_limit:
                            raise OverflowError("Телеметрия превышает оставшийся лимит экспорта.")
                        telemetry = json.loads(data)
                        del data
                _merge_telemetry(result, telemetry, manifest)
                index = result.get("timeline", {})
                if not isinstance(index, dict) or (index.get("version") == TIMELINE_VERSION
                        and not _matches_index(index, timeline(result))):
                    raise ValueError("некорректные ссылки индекса событий")
            except (OSError, EOFError, ValueError, zlib.error, RecursionError) as exc:
                result.setdefault("warnings", []).append(f"Не удалось загрузить телеметрию результата: {exc}")
                for key in TELEMETRY_FIELDS:
                    result.setdefault(key, {} if key in ("player_stats", "event_counts") else [])
                index = timeline(result)
                index["status"] = "partial" if index["events"] else "unavailable"
                index["unavailable"] = "telemetry_sidecar"
                result["timeline"] = index
                # Never recompute compact summaries from incomplete evidence.
                return result
        if telemetry_only:
            return result

        index = result.get("timeline")
        if not isinstance(index, dict):
            index = {}
        version = index.get("version")
        if (result.get("rounds") or index) and (
            not isinstance(version, int) or version < TIMELINE_VERSION or not index.get("diagnostics")
        ):
            result["timeline"] = timeline(result)
        if "decisions" not in result or (result.get("kills") and result.get("rounds") and result.get("tick_rate")):
            from .timeline import decisions
            result["decisions"] = decisions(result)
            situations = (result.get("personal_stats") or {}).get("situations")
            if isinstance(situations, dict) and result.get("kills") and result.get("tick_rate") and result.get("rounds"):
                situations["trade_kills"] = sum(d["kind"] == "trade" for d in result["decisions"])
                responses = {(d["round"], d["tick"]) for d in result["decisions"] if d["kind"] == "trade"}
                for rd in result["rounds"]:
                    for k in rd.get("kills", []):
                        if k.get("involves_player") and (rd["round"], k["tick"]) in responses:
                            k["trade_kill"] = True
        if "observations" not in result and result.get("rounds"):
            from .analyzers.observations import observations

            result["observations"] = observations(result)
        if "postplants" not in result and result.get("rounds"):
            from .analyzers.observations import postplants
            result["postplants"] = postplants(result)
        legacy_flashes = result.get("blind_events") and result.get("tactical_episodes_version", 1) == 1
        if result.get("rounds") and ("tactical_episodes" not in result or legacy_flashes):
            from .analyzers.tactics import tactical_episodes
            result["tactical_episodes"] = tactical_episodes(result)
            result["tactical_episodes_version"] = 2
        return result

    def replay_revision(self, match_id: str) -> str:
        return self._replay_set(match_id, None)[0]

    def replay_link(self, match_id, revision, source):
        current, verified = self._replay_set(match_id, source)
        if not revision or revision != current:
            return "source-only"
        return "analysis-set" if verified else "report-set"

    def _replay_set(self, match_id, source):
        """The PB is match-wide. Bind the exact local report set, never guess a player."""
        with self._lock:
            rows = self.db.execute("""
                SELECT steamid, analyzed_at, payload, binding FROM analyses
                LEFT JOIN analysis_origins USING(match_id,steamid)
                WHERE match_id=? ORDER BY steamid LIMIT 33
            """, (match_id,))
            tokens = []
            verified = bool(source)
            for row in rows:
                if len(tokens) == 32:
                    return "", False  # No claim about a partial selection.
                revision = self._report_revision(row)
                tokens.append((row["steamid"], revision))
                verified = verified and row["binding"] == self._binding(
                    "analysis-1", match_id, row["steamid"], revision, source
                )
            if not tokens:
                return "", False
            return hashlib.sha256(json.dumps([match_id, tokens]).encode()).hexdigest(), verified

    def check_viewer_context(self, report, replay):
        """Point-in-time check of one report and the exact PB already streamed."""
        mid, sid, revision = report
        with self._lock:
            row = self.db.execute("SELECT analyzed_at, payload FROM analyses WHERE match_id=? AND steamid=?",
                                  (mid, sid)).fetchone()
            if not row or self._report_revision(row) != revision:
                return "stale"
            if replay is None:
                return "unverified"
            replay_mid, record, group, source = replay
            if (mid != replay_mid or self.replay_origin(mid) != record
                    or self.replay_link(mid, group, source) != "analysis-set"):
                return "stale"
            return "matched"

    def replay_origin(self, match_id: str):
        with self._lock:
            row = self.db.execute("""
                SELECT record FROM replay_origins WHERE match_id=? AND length(record)<=512
            """, (match_id,)).fetchone()
            return row[0] if row else None

    def publish_replay(self, match_id, revision, record, publish):
        # Serialize writers across processes before the no-clobber filesystem
        # commit. A crash before SQL commit leaves an untrusted, blocked PB.
        with self._lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO replay_origins VALUES (?,?)", (match_id, record))
            if self.replay_revision(match_id) != revision:
                raise ValueError("Во время подготовки 3D Replay изменился отчёт.")
            publish()

    def demo_sources(self, match_id: str) -> list[str]:
        with self._lock:
            rows = self.db.execute("""
                SELECT source_path FROM analyses
                WHERE match_id=? AND source_path <> ''
                ORDER BY analyzed_at DESC
            """, (match_id,)).fetchall()
        return [r["source_path"] for r in rows]

    def development(self, steamid: str, *, include_issues=False) -> dict:
        from .coach_evidence import partial
        from .development import anchored_issues, cohorts, project
        from .engine import ANALYSIS_VERSION
        from .practice import prescribe, reassess

        matches = {}
        skipped = 0
        limit = 100
        scan_limit = 500
        sql = """SELECT match_id, analyzed_at, map_name, role_used, payload,
                 COALESCE((SELECT seq FROM development_seen s WHERE s.steamid=a.steamid
                           AND s.match_id=a.match_id),0) AS seen
                 FROM analyses a WHERE steamid=? ORDER BY analyzed_at DESC, match_id LIMIT ?"""
        # A separate WAL snapshot keeps projection and filesystem IO off the writer lock.
        if self.path == ":memory:":
            with self._lock:
                snapshot = self.db.execute(sql, (steamid, scan_limit+1)).fetchall()
            reader = None
        else:
            reader = sqlite3.connect(Path(self.path).resolve().as_uri() + "?mode=ro", uri=True)
            reader.row_factory = sqlite3.Row
        truncated = False
        try:
            rows = snapshot if reader is None else reader.execute(sql, (steamid, scan_limit+1))
            for idx, row in enumerate(rows):
                if idx == scan_limit:
                    truncated = True
                    break
                try:
                    report = json.loads(row["payload"])
                    mid = row["match_id"]
                    if (
                        report.get("steamid") != steamid or report.get("match_id") != mid
                        or report.get("analysis_version") != ANALYSIS_VERSION
                        or not report.get("rounds") or partial(report)
                    ):
                        skipped += 1
                        continue
                    filename = report.get("_telemetry_file")
                    if filename and (
                        Path(filename).name != filename or "/" in filename or "\\" in filename
                        or not self._sidecar_header(filename)
                    ):
                        skipped += 1
                        continue
                    stats = report.get("personal_stats") or {}
                    opening = stats.get("opening") or {}
                    matches[mid] = {
                        **project(report),
                        **({"issues": anchored_issues(report)} if include_issues else {}),
                        "revision": self._report_revision(row), "seen": row["seen"],
                        "telemetry": "unverified" if filename else "compact",
                        "match_id": mid, "steamid": steamid,
                        "analyzed_at": row["analyzed_at"], "map_name": row["map_name"],
                        "role_used": row["role_used"], "adr": stats.get("adr") if stats.get("adr_status") in (None,"complete") else None, "kd": stats.get("kd"),
                        "openings": opening.get("wins"), "attempts": opening.get("attempts"),
                    }
                    if len(matches) == limit:
                        break
                except (TypeError, ValueError, KeyError, AttributeError, OSError, OverflowError):
                    skipped += 1
        finally:
            if reader is not None:
                reader.close()
        groups = cohorts(matches)
        prescribe(groups, matches)
        history = []
        with self._lock:
            entries = self.db.execute("""SELECT task,completed,cutoff,payload FROM practice_history
                WHERE steamid=? ORDER BY completed DESC LIMIT 50""", (steamid,)).fetchall()
            done = {r[0] for r in self.db.execute("SELECT task FROM practice_history WHERE steamid=?", (steamid,))}
        for group in groups:
            for task in group["plans"]:
                task["done"] = task["id"] in done
                task["snapshot"] = hashlib.sha256(json.dumps(task["proofs"], sort_keys=True).encode()).hexdigest()
                task["pending"] = any(matches[e["match_id"]]["telemetry"] == "unverified" for e in task["proofs"])
        for entry in entries:
            task = json.loads(entry["payload"])
            history.append({**task, "completed": entry["completed"],
                            "after": reassess(task, matches, entry["cutoff"])})
        return {"steamid": steamid, "matches": matches, "skipped": skipped, "limit": limit,
                "truncated": truncated, "scan_limit": scan_limit, "groups": groups, "history": history}

    def _proof_row(self, sid, mid):
        with self._lock:
            return self.db.execute("SELECT payload, analyzed_at FROM analyses WHERE steamid=? AND match_id=?",
                                   (sid,mid)).fetchone()

    @staticmethod
    def _stamp(path):
        st = path.stat()
        if path.is_symlink() or not path.is_file():
            raise ValueError("Invalid sidecar")
        return (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)

    def _validate_pair(self, sid, task):
        """Hash only the two selected archives, never hold the DB lock over gzip."""
        checks = []
        for e in task["proofs"]:
            mid = e["match_id"]
            row = self._proof_row(sid,mid)
            if not row or self._report_revision(row) != e["revision"]:
                return None
            name = json.loads(row["payload"]).get("_telemetry_file")
            path = self.telemetry_dir / name if name else None
            stamp = digest = None
            if path:
                stamp = self._stamp(path)
                with path.open("rb") as stream:
                    digest = hashlib.file_digest(stream, "sha256").digest()
            key = (sid, mid, e["revision"], e["kind"], e["round"], e["tick"], stamp, digest)
            if key not in self._proof_cache:
                if not self.development_proof(sid, mid, e["revision"], e["kind"], e["round"], e["tick"]):
                    return None
                if path and stamp != self._stamp(path):
                    return None
                if len(self._proof_cache) >= 32:
                    self._proof_cache.pop(next(iter(self._proof_cache)))
                self._proof_cache[key] = True
            checks.append((mid, e["revision"], path, stamp))
        return checks if len(checks)==2 and checks[0][0]!=checks[1][0] else None

    def complete_practice(self, steamid, task_id, snapshot=None, verify_only=False):
        with self._lock:
            if not verify_only and self.db.execute("SELECT 1 FROM practice_history WHERE steamid=? AND task=?",
                                                   (steamid, task_id)).fetchone():
                return True
        with self._proof_gate:
            series = self.development(steamid)
            task = next((p for group in series["groups"] for p in group["plans"] if p["id"] == task_id), None)
            if not task or ((snapshot is not None or task["pending"]) and snapshot != task["snapshot"]):
                return False
            try:
                checks = self._validate_pair(steamid,task)
                if not checks:
                    return False
                return self._record_practice(steamid,task,series,checks,verify_only)
            except (OSError,ValueError,TypeError,KeyError):
                return False

    def _record_practice(self, steamid, task, series, checks, verify_only):
        task_id = task["id"]
        with self._lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            for mid, rev, path, stamp in checks:
                row = self._proof_row(steamid,mid)
                if not row or self._report_revision(row)!=rev or (path and self._stamp(path)!=stamp):
                    return False
            if verify_only:
                return True
            if self.db.execute("SELECT 1 FROM practice_history WHERE steamid=? AND task=?",
                               (steamid, task_id)).fetchone():
                return True
            task["steamid"] = steamid
            task["verified_pair"] = True
            task["pending"] = False
            task["done"] = True
            for mid, report in series["matches"].items():
                row = self.db.execute("SELECT analyzed_at FROM analyses WHERE steamid=? AND match_id=?",
                                      (steamid,mid)).fetchone()
                if not row or row[0] != report["analyzed_at"]:
                    return False
            cutoff = self.db.execute("SELECT COALESCE(max(seq),0) FROM development_seen").fetchone()[0]
            self.db.execute("INSERT INTO practice_history VALUES (?,?,?,?,?)",
                            (steamid, task_id, time.time(), cutoff, json.dumps(task, ensure_ascii=False)))
            return True

    def _sidecar_header(self, filename):
        # Cheap rejection only. Never claim CRC/manifest validation on this path.
        path = self.telemetry_dir / filename
        if path.is_symlink() or not path.is_file() or path.stat().st_size < 20:
            return False
        with path.open("rb") as stream:
            return stream.read(3) == b"\x1f\x8b\x08"

    @staticmethod
    def _report_revision(row):
        return hashlib.sha256(f"{row['analyzed_at']}|{row['payload']}".encode()).hexdigest()

    def development_proof(self, steamid, match_id, revision, kind, round_number, tick):
        from .coach_evidence import partial
        from .development import project

        def snapshot():
            with self._lock:
                return self.db.execute("SELECT payload, analyzed_at FROM analyses WHERE steamid=? AND match_id=?",
                                       (steamid, match_id)).fetchone()

        row = snapshot()
        if not row or self._report_revision(row) != revision:
            return None
        report = self._hydrate(row["payload"])
        if partial(report) or report["steamid"] != steamid or report["match_id"] != match_id:
            return None
        if not any((e["kind"],e["round"],e["tick"]) == (kind,round_number,tick)
                   for e in project(report)["evidence"]):
            return None
        current = snapshot()
        return report if current and self._report_revision(current) == revision else None

    def list_analyses(self) -> list[dict]:
        with self._lock:
            return self._list_analyses()

    def _list_analyses(self) -> list[dict]:
        rows = self.db.execute("""
            SELECT match_id,steamid,analyzed_at,map_name,player_name,role_used,team_analysis,source_path,
                   report_revision(analyzed_at, payload) AS revision,
                   json_extract(payload,'$.analysis_version') AS version,
                   json_extract(payload,'$.personal_stats.adr') AS adr,
                   CASE WHEN json_extract(payload,'$.personal_stats.adr_source')='scoreboard'
                        THEN json_extract(payload,'$.personal_stats.damage_total') END AS adr_damage,
                   json_extract(payload,'$.personal_stats.rounds_played') AS adr_rounds,
                   json_extract(payload,'$.personal_stats.adr_status') AS adr_status,
                   CASE WHEN json_extract(payload,'$.match_id') IS NOT match_id
                       OR json_extract(payload,'$.steamid') IS NOT steamid
                       OR json_extract(payload,'$.timeline.status') IN ('partial','unavailable')
                       OR EXISTS(SELECT 1 FROM json_each(payload,'$.warnings')
                                 WHERE value LIKE 'Не удалось загрузить телеметрию%')
                       THEN 1 ELSE 0 END AS incomplete,
                   json_extract(payload,'$.personal_stats.kd') AS kd,
                   json_extract(payload,'$.personal_stats.opening.wins') AS openings,
                   json_extract(payload,'$.personal_stats.opening.attempts') AS attempts,
                   COALESCE(json_extract(payload,'$.personal_stats.rating'),json_extract(payload,'$.history_rating')) AS rating,
                   json_array_length(payload,'$.rounds') AS rounds,
                   (SELECT count(*) FROM json_each(payload,'$.rounds')
                    WHERE CASE WHEN type='object' THEN json_type(value,'$.won')='true' END) AS wins,
                   (SELECT count(*) FROM json_each(payload,'$.rounds')
                    WHERE CASE WHEN type='object' THEN json_type(value,'$.won')='false' END) AS losses
            FROM (SELECT match_id,steamid,analyzed_at,map_name,player_name,role_used,team_analysis,source_path,
                  CASE WHEN json_valid(payload) THEN payload ELSE '{}' END payload FROM analyses)
            ORDER BY analyzed_at DESC, match_id, steamid""").fetchall()
        return [dict(r) for r in rows]

    def get(self, match_id: str, steamid: str, *, revision: str | None = None, with_revision=False):
        with self._lock:
            row = self.db.execute("SELECT analyzed_at, payload FROM analyses WHERE match_id=? AND steamid=?",
                                  (match_id, steamid)).fetchone()
            if not row or (revision is not None and self._report_revision(row) != revision):
                return None
            result = self._hydrate(row["payload"])
            return (result, revision or self._report_revision(row)) if with_revision else result

    def delete(self, match_id: str, steamid: str, *, revision: str | None = None) -> bool:
        with self._lock:
            if revision is not None:
                row = self.db.execute("SELECT analyzed_at, payload FROM analyses WHERE match_id=? AND steamid=?",
                                      (match_id, steamid)).fetchone()
                if not row or self._report_revision(row) != revision:
                    return False
            self._delete(match_id, steamid)
            return True

    def _delete(self, match_id: str, steamid: str) -> None:
        row = self.db.execute(
            "SELECT payload FROM analyses WHERE match_id=? AND steamid=?", (match_id, steamid)
        ).fetchone()
        filename = None
        if row:
            try:
                filename = json.loads(row["payload"]).get("_telemetry_file")
            except (TypeError, ValueError):
                pass
        with self.db:
            self.db.execute("DELETE FROM analysis_origins WHERE match_id=? AND steamid=?", (match_id, steamid))
            self.db.execute("DELETE FROM analyses WHERE match_id=? AND steamid=?", (match_id, steamid))
            self.db.execute("DELETE FROM findings WHERE match_id=? AND steamid=?", (match_id, steamid))
        self._remove_telemetry_file(filename)

    def issue_findings(self, steamid: str, last_n: int = 20) -> tuple[int, list[dict]]:
        series = self.development(steamid, include_issues=True)
        rows = list(series["matches"].values())[:max(0,last_n)]
        issues = []
        for row in rows:
            if not row["map_name"] or not row["role_used"] or row["role_used"] in ("unknown","auto"):
                continue
            for issue in row["issues"]:
                side = issue.get("side")
                if side and side not in ("CT","T"):
                    continue
                total = sum(r["map_name"] == row["map_name"] and r["role_used"] == row["role_used"]
                            and (not side or r["outcomes"][side][1] > 0) for r in rows)
                if side and not row["outcomes"][side][1]:
                    continue
                issues.append({**issue, "map_name":row["map_name"], "role":row["role_used"],
                               "revision":row["revision"], "cohort_count":total})
        return len(rows), issues

    @contextmanager
    def export_snapshot(self):
        """Read one consistent view. File-backed profiles use WAL outside the writer lock."""
        if self.path == ":memory:":
            reader = sqlite3.connect(":memory:")
        else:
            reader = sqlite3.connect(Path(self.path).resolve().as_uri() + "?mode=ro", uri=True)
        try:
            reader.row_factory = sqlite3.Row
            with self._lock:
                if self.path == ":memory:":
                    if self.db.in_transaction:
                        raise ValueError("Заверши запись истории перед экспортом.")
                    self.db.backup(reader)
                marker = self._export_marker()
            reader.execute("BEGIN")
            yield reader
            with self._lock:
                if marker != self._export_marker():
                    raise ValueError("История изменилась во время экспорта. Повторите экспорт.")
        finally:
            reader.close()

    def _export_marker(self):
        return self.db.total_changes, self.db.execute("PRAGMA data_version").fetchone()[0]

    def export_rows(self, steamid=None, *, reader=None, remaining=None):
        """The bundle writer consumes a cursor. Keep the list API for small legacy callers."""
        if reader is not None:
            return self._export_iter(reader,steamid,remaining)
        with self.export_snapshot() as snapshot:
            return list(self._export_iter(snapshot,steamid,None))

    def _export_iter(self,reader,steamid,remaining):
        from .coach_evidence import partial

        rows=reader.execute("""SELECT analyzed_at,payload,source_path,steamid,match_id FROM analyses
                WHERE (? IS NULL OR steamid=?) ORDER BY analyzed_at, match_id, steamid""",(steamid,steamid))
        for row in rows:
            limit = remaining() if remaining else None
            result = self._hydrate(row["payload"],telemetry_only=True,telemetry_limit=limit)
            if (partial(result) or result.get("match_id") != row["match_id"]
                    or result.get("steamid") != row["steamid"]):
                raise ValueError("Экспорт остановлен. Неполный отчёт или повреждённая телеметрия.")
            yield {"result": result, "source_path": row["source_path"],
                   "analyzed_at": row["analyzed_at"], "revision": self._report_revision(row)}
            del result
