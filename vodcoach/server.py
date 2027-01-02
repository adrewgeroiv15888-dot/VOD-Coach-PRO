from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import sqlite3
import struct
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import wave
from contextlib import asynccontextmanager
from functools import partial
from importlib.util import find_spec
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from fastapi import FastAPI, HTTPException
from fastapi import Request as LocalRequest
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    Response,
    StreamingResponse,
)
from pydantic import BaseModel, StrictBool

from . import (
    __version__,
    asset_limits,
    coach_evidence,
    llm,
    map_diagnostics,
    map_instances,
    replay_cache,
    voice_cache,
)
from .ai_cache import AICache
from .ai_cache import review_identity as _demo_ai_cache_identity
from .captain import register as register_captain
from .coach_library import CoachLibrary
from .demo_files import (
    DemoSizeLimitError,
    prepare_demo_file,
    require_disk,
    source_stamp,
)
from .engine import ANALYSIS_VERSION
from .jobs import JobBusy, JobManager
from .local_training import LocalTrainingData
from .paths import ensure_dirs, is_portable
from .perf import machine_info
from .pro_knowledge import ProKnowledge
from .profile_storage import snapshot as storage_snapshot
from .recurring import recurring_patterns
from .replay_cache import (
    export_cache_key,
    installed_map_root,
    map_complete,
    map_path,
    map_revisions,
    normalize_export_paths,
    ready_map,
    scene_valid,
    source2viewer_executable,
    steam_cs2_candidates,
)
from .replay_crosscheck import diagnose_demo
from .report import save_report
from .settings import Settings
from .shared_knowledge import SharedKnowledge
from .shared_knowledge_api import register_routes as register_shared_knowledge_routes
from .store import Store
from .sync import ImportBusy, export_bundle, import_bundle
from .training import build_plan

try:
    from pydantic_core import to_json as _to_json
except ImportError:
    _to_json = None

OVERVIEW_STREAM = "application/x-ndjson; profile=aqviro-overview-v1"


def _overview_line(report, job_id):
    """Project only the match centre. Never pass these counts off as replay frames."""
    if (report.get("analysis_version") != ANALYSIS_VERSION or coach_evidence.partial(report)
            or not report.get("map_snapshots") or not report.get("rounds")
            or not report.get("players") or not isinstance(report.get("kills"), list)):
        return None
    # The UI infers teams from first observations and votes by frame count.
    # Preserve both, including conflicting samples and original order on tick ties.
    groups = {}
    for index, frame in enumerate(report["map_snapshots"]):
        sid, side = frame.get("steamid"), frame.get("side")
        rnd, tick = frame.get("round"), frame.get("tick")
        if not (isinstance(sid, str) and isinstance(side, (int, str))
                and type(rnd) is int and type(tick) is int):
            return None
        key = (sid, side, rnd)
        if key not in groups:
            if len(groups) >= 4096:
                return None
            groups[key] = [tick, index, 0]
        sample = groups[key]
        if tick < sample[0]:
            sample[:2] = tick, index
        sample[2] += 1
    votes = [{"steamid": sid, "side": side, "round": rnd, "tick": tick, "count": count}
             for (sid, side, rnd), (tick, _, count) in sorted(groups.items(), key=lambda g: g[1][1])]
    overview = {k: report[k] for k in ("analysis_version", "match_id", "steamid", "player_name", "map_name",
                                      "players", "player_stats", "rounds", "kills", "warnings") if k in report}
    overview["item_events"] = [e for e in report.get("item_events", []) if e.get("event") == "round_buy"]
    stats = report.get("personal_stats") or {}
    overview["personal_stats"] = {k: stats[k] for k in ("kills", "deaths", "utility") if k in stats}
    data = JSONResponse({"job_id": job_id, "overview": overview, "votes": votes}).body
    return data + b"\n" if len(data) <= 1024 * 1024 else None


class _OverviewResponse(StreamingResponse):
    async def __call__(self, scope, receive, send):
        # Prefer latency over the smallest gzip on loopback. The application
        # middleware passes an already encoded response through unchanged.
        await GZipMiddleware(super().__call__, compresslevel=1)(scope, receive, send)


def _report_bytes(report):
    """Encode the verified JSON tree without a second, report-sized Unicode string."""
    payload = {"result": report}
    if _to_json is not None:
        try:
            body = _to_json(payload, inf_nan_mode="constants")
        except (TypeError, ValueError, OverflowError):
            pass  # Older core or unsupported input. Keep Starlette's strict encoder.
        else:
            # Never silently turn non-finite numbers into null. A string containing
            # either token is harmless and only sends this report down the slow path.
            if b"NaN" not in body and b"Infinity" not in body:
                return body
            del body
    return JSONResponse(payload).body


def _report_stream(first, report):
    # The second record is the ordinary full response, from the very same
    # verified read. StreamingResponse runs this iterator off the event loop.
    yield first
    yield _report_bytes(report)


def web_dir() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent.parent))
    p = base / "vodcoach" / "web"
    return p if p.exists() else Path(__file__).parent / "web"


class JobReq(BaseModel):
    kind: str
    path: str
    steamid: str = ""
    role: str = "auto"
    team: bool = False


class ScanReq(BaseModel):
    path: str


class AnalyzeReq(BaseModel):
    path: str
    steamid: str
    role: str = "auto"
    team: bool = False


class ExplainReq(BaseModel):
    finding: dict
    url: str = "http://127.0.0.1:11434"
    model: str = "qwen2.5:7b-instruct"


class DemoExplainReq(BaseModel):
    analysis: dict
    url: str = "http://127.0.0.1:11434"
    model: str = "qwen2.5:7b-instruct"


class PathReq(BaseModel):
    path: str = ""
    match_id: str = ""


class BundleReq(PathReq):
    steamid: str | None = None


def _cs2_folder(value: str) -> str:
    """Accept one pair of Explorer quotes around a local absolute game root."""
    if '"' in value:
        text = value.strip()
        if text.count('"') != 2 or not (text.startswith('"') and text.endswith('"')):
            raise HTTPException(400, "Проверьте кавычки в пути к CS2")
        value = text[1:-1]
        if not Path(value).is_absolute():
            raise HTTPException(400, "Укажите полный путь к папке CS2")
    if re.match(r"^[\\/]{2}", value) or any(c in value for c in "\r\n\0"):
        raise HTTPException(400, "Укажите локальную установку CS2")
    return value


class Map3DReq(BaseModel):
    map_name: str
    game_path: str = ""


class LocalResourcesReq(Map3DReq):
    map_key: str | None = None


class AssetReq(LocalResourcesReq):
    identity: str | None = None
    extract: StrictBool = False


class ViewModelReq(AssetReq):
    weapon: str


class PlanReq(LocalResourcesReq):
    weapons: list[str]
    effects: list[str]


class CachedEffectsReq(LocalResourcesReq):
    keys: list[str]


class FaceitResolveReq(BaseModel):
    steamids: list[str]


class ReportReq(BaseModel):
    match_id: str
    steamid: str


class FolderReq(BaseModel):
    name: str


class ProImportReq(BaseModel):
    source: str = ""
    rights: StrictBool = False
    folder: str | None = None


class ProSearchReq(BaseModel):
    context: dict
    limit: int = 5


class TrainingExampleReq(BaseModel):
    example: dict


class CoachYouTubeReq(BaseModel):
    url: str


class CoachVideoReq(BaseModel):
    path: str


class CoachTranscriptReq(BaseModel):
    title: str
    text: str
    source_url: str = ""
    segments: list[dict] = []
    tags: list[str] = []


class CoachSearchReq(BaseModel):
    query: str
    limit: int = 8


log = logging.getLogger('vodcoach.server')
DEMO_SUFFIXES = (".dem", ".dem.gz", ".dem.bz2", ".dem.zst", ".dem.zstd")


def _drives() -> list:
    if sys.platform != "win32":
        return []
    if hasattr(os, "listdrives"):
        return list(os.listdrives())
    import string
    return [f"{c}:\\" for c in string.ascii_uppercase if os.path.exists(f"{c}:\\")]


def _configured_ai_key(config: dict) -> str:
    """Only the local DeepSeek client may use the environment credential."""
    saved = str(config.get("ai_api_key") or "").strip()
    if saved or config.get("ai_provider", "deepseek") != "deepseek":
        return saved
    return os.environ.get("DEEPSEEK_API_KEY", "").strip()


def _configured_ai_model(config: dict, task: str = "demo") -> str:
    if config.get("ai_provider") == "ollama":
        return str(config.get("ollama_model") or "qwen2.5:7b-instruct")
    if config.get("ai_provider") == "deepseek":
        return str(config.get("ai_model") or "deepseek-flash")
    selected = str(config.get("ai_model") or "gpt-6.2-sol")
    # Use Luna for a short single-finding explanation when Sol is the default.
    if selected == "gpt-6.2-sol" and task == "finding":
        return "gpt-6-luna"
    return selected


def create_app(store: Store | None = None, loader=None, *, loader_spec: str | None = None,
               max_job_seconds: float | None = None, captain_owner: bool = False) -> FastAPI:
    """One isolated profile per server. Only the trusted owner process may opt in.

    Never share an owner process or its data directory with ordinary users.
    HTTP inputs, Steam IDs and browser settings cannot grant access.
    """
    from contextlib import nullcontext

    from .profile_upgrade import protect_profile

    dirs = ensure_dirs()
    with protect_profile(dirs) if store is None else nullcontext():
        return _build_app(dirs, store, loader, loader_spec, max_job_seconds, captain_owner is True)


def _build_app(dirs, store, loader, loader_spec, max_job_seconds, captain_owner):
    @asynccontextmanager
    async def lifespan(_app):
        try:
            yield
        finally:
            shutdown_resources()

    app = FastAPI(title="zequant", version=__version__, lifespan=lifespan)
    app.add_middleware(GZipMiddleware, minimum_size=1000)
    settings = Settings(dirs["home"] / "settings.json")
    configured_db = str(settings.get().get("database_path") or "").strip()
    database_file = Path(configured_db).expanduser() if configured_db else dirs["data"] / "vodcoach.sqlite"
    store = store or Store(database_file)
    kw = {"max_seconds": max_job_seconds} if max_job_seconds else {}
    pro_knowledge = ProKnowledge(dirs["data"] / "pro_knowledge.sqlite3", dirs["data"] / "pro_demos")
    coach_library = CoachLibrary(dirs["data"] / "coach_library.sqlite3", dirs["data"] / "coach_media")
    if loader is not None:      # injected loader (tests/dev): thread mode, cannot be interrupted mid-parse
        manager = JobManager(store, dirs, mode="thread", loader=loader,
                             on_analysis_saved=pro_knowledge.learn_file if captain_owner else None, **kw)
    else:                       # production: separate worker process
        manager = JobManager(store, dirs, mode="process",
                             loader_spec=loader_spec or "vodcoach.parser:load_demo",
                             on_analysis_saved=pro_knowledge.learn_file if captain_owner else None, **kw)
    app.state.jobs = manager

    def shutdown_resources():
        external_process_shutdown_event.set()
        with external_process_lock:
            active_extractors = list(external_processes)
        for process in active_extractors:
            if process.poll() is None:
                try:
                    process.terminate()
                except OSError:
                    log.warning("Не удалось остановить Source2Viewer при завершении приложения", exc_info=True)
        for process in active_extractors:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            except OSError:
                log.warning("Ошибка ожидания Source2Viewer при завершении приложения", exc_info=True)
        with map_preparation_lock:
            workers = list(map_workers)
        for worker in workers:
            worker.join(timeout=5)
        coach_library.shutdown()
        pro_knowledge.shutdown()
        manager.shutdown()
        local_training.close()
        store.close()
    faceit_cache: dict[str, tuple[float, dict | None]] = {}
    faceit_cache_lock = threading.Lock()
    map_preparation_lock = threading.Lock()
    source2viewer_lock = threading.Lock()
    # Published model revisions are immutable and their pointers switch atomically.
    # Bound validation separately so playback never queues behind a CLI export.
    model_read_lock = threading.Lock()
    external_process_lock = threading.Lock()
    external_processes: set[subprocess.Popen] = set()
    external_process_shutdown_event = threading.Event()
    agent_preparation_lock = threading.Lock()
    replay_parse_lock = threading.Lock()
    map_workers = set()
    map_preparation_jobs: dict[str, dict] = {}
    app.state.pro_knowledge = pro_knowledge
    app.state.coach_library = coach_library
    local_training = LocalTrainingData(dirs['data'] / 'local_training.sqlite3')
    app.state.local_training = local_training
    shared_knowledge = SharedKnowledge(dirs["data"] / "shared_knowledge.sqlite3")
    ai_cache = AICache(dirs["data"] / "ai_cache.sqlite3")
    app.state.ai_cache = ai_cache
    app.state.shared_knowledge = shared_knowledge
    if captain_owner:
        register_shared_knowledge_routes(app, shared_knowledge)
        register_captain(app, store, pro_knowledge, coach_library)

    def report_only(payload):
        # Never retrieve Captain material for Coach, including legacy opt-in profiles.
        return {k: v for k, v in payload.items()
                if k not in ("coach_method_references", "shared_reference_cases", "context_sources")}

    @app.exception_handler(asset_limits.AssetLimit)
    async def asset_limit_error(request, exc):
        return JSONResponse(status_code=422, content={"detail": str(exc)}, headers={"X-Asset-Limit": "1"})

    @app.exception_handler(Exception)
    async def unhandled(request, exc):
        log.exception("Необработанная ошибка в %s", request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Внутренняя ошибка сервера. Подробности записаны в vodcoach.log."})

    @app.get("/api/browse")
    def browse(path: str = ""):
        """Server-side folder listing for the in-app file picker (used when the native pywebview dialog is unavailable).
        Lists sub-folders and demo files only; the server listens on 127.0.0.1 only."""
        if path:
            p = Path(path)
        else:
            last = settings.get().get("last_demo", "")
            p = Path(last).parent if last and Path(last).parent.exists() else Path.home()
        if not p.exists():
            raise HTTPException(404, f"Папка не найдена: {p}")
        if p.is_file():
            p = p.parent
        entries = []
        try:
            with os.scandir(p) as it:
                for e in it:
                    try:
                        if e.is_dir():
                            entries.append({"name": e.name, "type": "dir"})
                        elif e.name.lower().endswith(DEMO_SUFFIXES):
                            entries.append({"name": e.name, "type": "file", "size": e.stat().st_size})
                    except OSError:
                        continue
        except PermissionError:
            raise HTTPException(403, f"Нет доступа к папке: {p}")
        entries.sort(key=lambda e: (e["type"] != "dir", e["name"].lower()))
        return {"path": str(p), "parent": str(p.parent) if p.parent != p else None, "entries": entries, "drives": _drives()}

    @app.get("/api/grenade-lineups")
    def grenade_lineups():
        """MIT-licensed community grenade lineups bundled with the desktop app."""
        path = web_dir() / "grenade_lineups.json"
        if not path.exists():
            raise HTTPException(404, "Библиотека раскидок не найдена")
        return FileResponse(path, media_type="application/json")

    @app.get("/api/maps/{map_name}")
    def map_radar(map_name: str, lower: bool = False):
        """Serve Valve-derived CS2 radar assets with their matching world transform."""
        if not re.fullmatch(r"[a-z0-9_]{2,48}", map_name):
            raise HTTPException(400, "Некорректное имя карты")
        try:
            from .map_assets import (
                MapAssetError,
                MapAssetUnavailable,
                get_map_asset,
                read_radar_png,
            )
            asset = get_map_asset(map_name, lower=lower, cache_dir=dirs["data"] / "map_assets")
            encoded = base64.b64encode(read_radar_png(asset)).decode("ascii")
            return {"map": asset["map"], "image": "data:image/png;base64," + encoded,
                    "lower": lower, "has_lower_level": asset["has_lower_level"],
                    "verticalsections": asset["verticalsections"],
                    "transform": asset["transform"], "source": asset["source"]}
        except MapAssetUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        except MapAssetError as exc:
            raise HTTPException(404, str(exc)) from exc
        except Exception as exc:
            log.exception("Не удалось загрузить радар карты %s", map_name)
            raise HTTPException(503, f"Не удалось получить радар карты: {exc}") from exc

    @app.get("/api/local-training/status")
    def local_training_status():
        return local_training.status()

    @app.get("/api/local-training/examples")
    def local_training_examples(limit: int = 100):
        return local_training.list(limit)

    @app.post("/api/local-training/examples")
    def local_training_add(req: TrainingExampleReq):
        try:
            return local_training.add(req.example)
        except (ValueError, TypeError) as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get("/api/local-training/export.jsonl")
    def local_training_export():
        return Response(local_training.export_jsonl(), media_type="application/x-ndjson",
                        headers={"Content-Disposition": "attachment; filename=vodcoach-reviewed-examples.jsonl"})

    def public_settings():
        data = settings.get()
        data["ai_key_configured"] = bool(data.pop("ai_api_key", ""))
        data["faceit_key_configured"] = bool(data.pop("faceit_api_key", ""))
        return data

    # Opaque correlation handles for this process/profile only. They convey no
    # authority, do not grant data access and never enter report JSON or URLs.
    view_contexts = {}
    context_lock = threading.Lock()

    def remember_view(kind, value):
        handle = uuid.uuid4().hex
        with context_lock:
            if len(view_contexts) >= 256:
                del view_contexts[next(iter(view_contexts))]
            view_contexts[handle] = (kind, value)
        return handle

    def report_headers(mid, sid, revision):
        return {"Cache-Control": "private, no-store",
                "X-VOD-Report-Context": remember_view("report", (mid, sid, revision))}

    @app.get("/api/3d-viewer/status")
    def three_d_viewer_status():
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent.parent))
        frontend = web_dir() / "3d-viewer" / "index.html"
        parser_exe = base / "tools" / "cs2-replay-viewer" / ("cs2-parser.exe" if os.name == "nt" else "cs2-parser")
        extractor = base / "tools" / "source2viewer" / "Source2Viewer-CLI.exe"
        return {
            "frontend": frontend.is_file(),
            "parser": parser_exe.is_file(),
            "extractor": extractor.is_file(),
            "icons": (web_dir() / "3d-viewer" / "equipment-icons" / "ak47.svg").is_file(),
            "secondary_parser": find_spec("demoparser2") is not None,
        }

    def replay_cache_path(match_id: str) -> Path:
        # Match IDs are the same content-derived SHA-1 prefix used by go_parser._to_match.
        # The parser version belongs in the cache filename so format changes invalidate old data.
        if not re.fullmatch(r"[0-9a-f]{16}", match_id):
            raise HTTPException(400, "Некорректный match_id")
        return dirs["data"] / "3d_replay" / f"replay-{match_id}-v14.pb"

    def replay_size(path: Path):
        try:
            return replay_cache.replay_size(path)
        except (OSError, ValueError) as exc:
            raise HTTPException(409, "Проверьте доступ и ссылки в каталоге 3D Replay.") from exc

    def bound_response(path, match_id, size, blocks, linked, cache, record, revision, source):
        context = {}
        if linked == "analysis-set":
            context["X-VOD-Replay-Context"] = remember_view(
                "replay", ((match_id, record, revision, source), source_stamp(path))
            )
        return StreamingResponse(
            replay_cache.checked_stream(path, size, blocks), media_type="application/octet-stream",
            headers={**context, "Cache-Control": "no-store", "Content-Length": str(size),
                     "X-VOD-Replay-Cache": cache, "X-VOD-Replay-Version": "v14",
                     "X-VOD-Replay-Origin": linked,
                     "X-VOD-Replay-Stale": "false", "X-VOD-Match-ID": match_id},
        )

    def replay_hit(match_id: str, *, offline=False, expected_source=None):
        cached = replay_cache_path(match_id)
        bound = cached.with_suffix(".bound.pb")
        limit = replay_cache.REPLAY_BYTES
        length = replay_size(bound)
        if length is not None:
            if length > limit:
                raise HTTPException(413, "Сохранённый 3D Replay превышает 256 МиБ.")
            try:
                digest, blocks = replay_cache.inspect_pb(bound, length)
                record = store.replay_origin(match_id)
                revision, source = replay_cache.verify_origin(
                    record, match_id, length, digest, expected_source,
                )
                linked = store.replay_link(match_id, revision, source)
            except (ValueError, OSError, sqlite3.Error) as exc:
                raise HTTPException(409, "Не подтверждена целостность 3D Replay.") from exc
            return bound_response(bound, match_id, length, blocks, linked, "HIT", record, revision, source)
        size = replay_size(cached)
        if size and size <= limit:
            return cached_replay(match_id, cached)
        oversized = bool(size and size > limit)
        # An occupied v14 cannot safely be replaced. Prefer a compatible older
        # replay over repeatedly launching a parser that cannot publish.
        if offline or size is not None:
            for version in range(13, 6, -1):
                older = cached.with_name(f"replay-{match_id}-v{version}.pb")
                length = replay_size(older)
                if length and length <= limit:
                    return cached_replay(match_id, older)
                oversized |= bool(length and length > limit)
            if oversized:
                raise HTTPException(413, "Сохранённый 3D Replay превышает 256 МиБ. Файл сохранён. Откройте 2D Replay.")
            if offline:
                raise HTTPException(404, "Сохранённые данные 3D Replay для этого матча не найдены")
        return None

    def cached_replay(match_id: str, cached: Path):
        current = replay_cache_path(match_id)
        version = cached.stem.rsplit("-", 1)[1]
        return FileResponse(
            cached, media_type="application/octet-stream",
            headers={"Cache-Control": "no-store", "X-VOD-Replay-Cache": "HIT",
                     "X-VOD-Replay-Version": version, "X-VOD-Replay-Origin": "unverified",
                     "X-VOD-Replay-Stale": "false" if cached == current else "true",
                     "X-VOD-Match-ID": match_id},
        )

    @app.get("/api/3d-viewer/replay/{match_id}")
    def get_3d_replay(match_id: str):
        return parse_3d_demo(PathReq(match_id=match_id))

    @app.post("/api/3d-viewer/parse")
    def parse_3d_demo(req: PathReq):
        out_dir = dirs["data"] / "3d_replay"
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
            replay_cache.check_replay_folder(out_dir)
        except (OSError, ValueError) as exc:
            raise HTTPException(409, "Проверьте доступ и место для кэша 3D Replay.") from exc

        # A match ID is sufficient to reopen the durable replay. The source demo is
        # deliberately not required once the protobuf has been committed.
        source = req.path
        if req.match_id:
            if hit := replay_hit(req.match_id):
                return hit
            if not source or not Path(source).expanduser().is_file():
                source = next((path for path in store.demo_sources(req.match_id)
                               if Path(path).is_file()), "")
            if not source:
                return replay_hit(req.match_id, offline=True)

        if not source:
            raise HTTPException(400, "Укажи путь к демке или match_id")
        source_demo = Path(source).expanduser().resolve()
        name = source_demo.name.lower()
        supported = (".dem", ".dem.gz", ".dem.bz2", ".dem.zst", ".dem.zstd")
        if not source_demo.is_file() or not name.endswith(supported):
            raise HTTPException(400, "Для 3D Replay выбери файл .dem, .dem.gz, .dem.bz2 или .dem.zst")

        base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent.parent))
        parser_exe = base / "tools" / "cs2-replay-viewer" / ("cs2-parser.exe" if os.name == "nt" else "cs2-parser")
        if not parser_exe.is_file():
            raise HTTPException(503, "Компонент 3D-парсера не установлен в этой сборке")

        def reserve_parser() -> bool:
            if external_process_shutdown_event.is_set():
                raise HTTPException(503, "Приложение завершает работу.")
            if not replay_parse_lock.acquire(blocking=False):
                raise HTTPException(409, "3D-парсер уже обрабатывает другую демку. Дождись завершения текущего разбора.")
            return True

        # A plain DEM can be identified without a worker or a temporary copy.
        # Keep decompression and parser execution mutually exclusive.
        reserved = False
        stage = None
        try:
            if not name.endswith(".dem"):
                reserved = reserve_parser()
                stage = tempfile.TemporaryDirectory(prefix=".parse-", dir=out_dir)
            unpacked = Path(stage.name) / "source.dem" if stage else source_demo
            demo_to_parse = prepare_demo_file(source_demo, unpacked)
            # Match this ID to the one generated by vodcoach.go_parser for analysis.
            digest = hashlib.sha1()
            source_digest = hashlib.sha256()
            with demo_to_parse.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    if external_process_shutdown_event.is_set():
                        raise HTTPException(503, "Приложение завершает работу.")
                    digest.update(chunk)
                    source_digest.update(chunk)
            match_id = digest.hexdigest()[:16]
            if req.match_id and req.match_id != match_id:
                raise HTTPException(409, "Переданная демка не соответствует match_id выбранного анализа")
            cached = replay_cache_path(match_id)
            if hit := replay_hit(match_id, expected_source=source_digest.hexdigest()):
                return hit
            if not reserved:
                reserved = reserve_parser()
                if hit := replay_hit(match_id, expected_source=source_digest.hexdigest()):
                    return hit
            if replay_size(cached) is not None:
                raise HTTPException(409, "Пустой файл занимает путь 3D Replay. Переместите его и повторите.")
            if stage is None:
                stage = tempfile.TemporaryDirectory(prefix=".parse-", dir=out_dir)
            revision = store.replay_revision(match_id)
            output = Path(stage.name) / "result.pb"

            def check_output():
                if external_process_shutdown_event.is_set():
                    raise HTTPException(503, "Подготовка 3D Replay остановлена при закрытии приложения.")
                size = replay_size(output) or 0
                if size > replay_cache.REPLAY_BYTES:
                    raise HTTPException(413, "3D Replay превышает 256 МиБ. Откройте 2D Replay.")
                try:
                    require_disk(out_dir, replay_cache.REPLAY_BYTES - size)
                except OSError as exc:
                    raise HTTPException(507, "Недостаточно места для 3D Replay. Освободите место и повторите.") from exc
                return size

            completed = _run_external_process(
                [str(parser_exe), str(demo_to_parse), "--output", str(output)],
                cwd=parser_exe.parent, timeout=900, asset=True, check=check_output,
            )
            try:
                receipt = json.loads(completed.stdout)
            except (ValueError, RecursionError):
                receipt = None
            if completed.returncode != 0:
                detail = receipt.get("error") if isinstance(receipt, dict) else None
                if not isinstance(detail, str) or not detail:
                    detail = completed.stderr.strip() or "Ошибка 3D-парсера"
                raise HTTPException(422, f"Не удалось разобрать демку для 3D: {detail[:1200]}")
            size = check_output()
            if not size:
                raise HTTPException(422, "3D-парсер не создал данные повтора. Повторите подготовку.")
            if not isinstance(receipt, dict) or receipt.get("success") is not True or receipt.get("path") != str(output):
                raise HTTPException(422, "3D-парсер не подтвердил запись файла. Повторите подготовку.")
            if receipt.get("format") != "v14" or receipt.get("dem_sha256") != source_digest.hexdigest():
                raise HTTPException(409, "3D-парсер не подтвердил исходную демку и версию повтора.")
            pb_digest, blocks = replay_cache.inspect_pb(output, size)
            if receipt.get("pb_sha256") != pb_digest:
                raise HTTPException(409, "3D-парсер не подтвердил содержимое повтора.")
            record = replay_cache.origin_record(match_id, revision, source_digest.hexdigest(), size, pb_digest)
            bound = cached.with_suffix(".bound.pb")

            def publish():
                check_output()
                if replay_size(cached) is not None:
                    raise FileExistsError
                # Windows rename and POSIX link both refuse an occupied destination.
                if os.name == "nt":
                    output.rename(bound)
                else:
                    os.link(output, bound)
                    output.unlink()

            try:
                store.publish_replay(match_id, revision, record, publish)
                linked = store.replay_link(match_id, revision, source_digest.hexdigest())
            except FileExistsError as exc:
                raise HTTPException(409, "Файл 3D Replay уже создан. Откройте матч повторно.") from exc
            except (sqlite3.Error, ValueError) as exc:
                raise HTTPException(409, "Не удалось сохранить привязку 3D Replay к отчёту.") from exc
            return bound_response(bound, match_id, size, blocks, linked, "MISS", record, revision, source_digest.hexdigest())
        except (asset_limits.ProcessDeadline, subprocess.TimeoutExpired) as e:
            raise HTTPException(504, "Разбор демки для 3D превысил лимит времени") from e
        except asset_limits.AssetLimit as e:
            raise HTTPException(503 if external_process_shutdown_event.is_set() else 422, str(e)) from e
        except DemoSizeLimitError as e:
            raise HTTPException(413, str(e)) from e
        except (OSError, EOFError, ValueError) as e:
            raise HTTPException(422, f"Не удалось подготовить 3D Replay: {e}") from e
        finally:
            try:
                if stage is not None:
                    stage.cleanup()
            except OSError:
                log.warning("Не удалось убрать временный каталог 3D Replay", exc_info=True)
            finally:
                if reserved:
                    replay_parse_lock.release()

    def _voice_access(request: LocalRequest):
        if request.headers.get("sec-fetch-site", "same-origin") != "same-origin":
            raise HTTPException(403, "Голос доступен только в локальном просмотрщике.")

    voice_errors = (OSError, ValueError, struct.error, RecursionError, asset_limits.AssetLimit)

    def _cached_voice(root):
        try:
            replay_cache.check_replay_folder(root.parent)
            return voice_cache.voice_ids(root)
        except voice_errors as exc:
            raise HTTPException(409, "Кэш голосов не прошёл проверку. Закройте приложение, перенесите папку "
                                "этого матча из data/3d_voice в безопасное место и повторите.") from exc

    @app.post("/api/3d-viewer/voice")
    def extract_replay_voice(req: PathReq, request: LocalRequest, response: Response):
        _voice_access(request)
        response.headers["Cache-Control"] = "no-store"
        if not re.fullmatch(r"[0-9a-f]{16}", req.match_id):
            raise HTTPException(400, "Сначала открой 3D Replay")
        root = dirs["data"] / "3d_voice" / req.match_id

        def response_for(ids):
            return {"match_id": req.match_id, "status": "ready" if ids else "no_voice", "tracks": [
                {"steam_id": sid, "url": f"/api/3d-viewer/voice/{req.match_id}/{sid}"}
                for sid in ids
            ]}

        try:
            root.parent.mkdir(exist_ok=True)
        except OSError as exc:
            raise HTTPException(409, "Проверьте доступ к локальному каталогу голосов.") from exc
        existing = _cached_voice(root)
        if existing is not None:
            return response_for(existing)
        if not req.path:
            return {"match_id": req.match_id, "status": "source_missing", "tracks": []}
        source = Path(req.path).expanduser().resolve()
        if not source.is_file() or not source.name.lower().endswith(DEMO_SUFFIXES):
            raise HTTPException(400, "Укажите исходную демку для извлечения голосов")

        base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent.parent))
        install = dirs["data"] / "voice-extractor" / "csgove.exe"
        candidates = [base / "tools" / "voice-extractor" / "csgove.exe", install]
        if configured := os.environ.get("VODCOACH_CSGOVE"):
            candidates.append(Path(configured))
        extractor = next((p for p in candidates if p.name.lower() == "csgove.exe" and p.is_file()
                          and not p.is_symlink() and p.resolve() == p.absolute()), None)
        if not extractor:
            return {"match_id": req.match_id, "status": "extractor_missing", "tracks": [],
                    "install_path": str(install)}

        if not replay_parse_lock.acquire(blocking=False):
            raise HTTPException(409, "Дождитесь завершения текущего разбора и повторите.")
        try:
            existing = _cached_voice(root)
            if existing is not None:
                return response_for(existing)
            stop = external_process_shutdown_event
            with tempfile.TemporaryDirectory(prefix=".voice-", dir=root.parent) as tmp:
                stage = Path(tmp) / "tracks"
                stage.mkdir()
                voice_cache.check_stage(stage, stop, 128 << 20)
                demo = prepare_demo_file(source, Path(tmp) / "source.dem")
                digest = hashlib.sha1()
                with demo.open("rb") as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                        if stop.is_set():
                            raise HTTPException(503, "Приложение завершает работу.")
                        digest.update(chunk)
                if digest.hexdigest()[:16] != req.match_id:
                    raise HTTPException(409, "Демка не соответствует матчу")
                completed = _run_external_process(
                    [str(extractor.absolute()), "-mode", "split-full", "-output", str(stage), str(demo)],
                    cwd=extractor.parent, timeout=900, asset=True,
                    check=partial(voice_cache.check_stage, stage, stop),
                )
                if completed.returncode != 0:
                    raise HTTPException(422, f"csgove.exe · split-full · код {completed.returncode}. Проверьте совместимость модуля с DEM.")
                return response_for(voice_cache.publish(stage, root, stop))
        except DemoSizeLimitError as exc:
            raise HTTPException(413, str(exc)) from exc
        except (asset_limits.ProcessDeadline, subprocess.TimeoutExpired) as exc:
            raise HTTPException(504, "Извлечение голосов превысило лимит времени.") from exc
        except asset_limits.AssetLimit as exc:
            raise HTTPException(503 if external_process_shutdown_event.is_set() else 413, str(exc)) from exc
        except FileExistsError as exc:
            raise HTTPException(409, "Каталог голосов занят. Повторите запрос.") from exc
        except OSError as exc:
            raise HTTPException(507, "Проверьте место на диске и доступ к файлам голосов.") from exc
        except (ValueError, EOFError, struct.error, RecursionError) as exc:
            raise HTTPException(422, "Проверьте исходную демку, формат WAV и идентификаторы дорожек.") from exc
        finally:
            replay_parse_lock.release()

    @app.get("/api/3d-viewer/voice/{match_id}/{steam_id}")
    def replay_voice_track(match_id: str, steam_id: str, request: LocalRequest):
        _voice_access(request)
        if not re.fullmatch(r"[0-9a-f]{16}", match_id) or not voice_cache.valid_id(steam_id):
            raise HTTPException(400, "Некорректный идентификатор")
        track = dirs["data"] / "3d_voice" / match_id / (steam_id + ".wav")
        try:
            replay_cache.check_replay_folder(track.parent.parent)
            if steam_id not in (voice_cache.voice_ids(track.parent) or []):
                raise ValueError("unpublished")
        except voice_errors as exc:
            raise HTTPException(404, "Голосовая дорожка не найдена") from exc
        return FileResponse(track, media_type="audio/wav", headers={
            "Cache-Control": "no-store", "Cross-Origin-Resource-Policy": "same-origin",
            "X-Content-Type-Options": "nosniff"})

    @app.post("/api/3d-viewer/diagnostics")
    def diagnose_3d_demo(req: PathReq):
        """Run the independent Rust parser and report tick/position coverage."""
        source_demo = Path(req.path).expanduser().resolve()
        name = source_demo.name.lower()
        if not source_demo.is_file() or not name.endswith(DEMO_SUFFIXES):
            raise HTTPException(400, "Выбери файл демки CS2")
        temporary = dirs["data"] / "3d_replay" / f"crosscheck-{uuid.uuid4().hex}.dem"
        temporary.parent.mkdir(parents=True, exist_ok=True)
        demo_to_check = source_demo
        if not replay_parse_lock.acquire(blocking=False):
            raise HTTPException(409, "3D-парсер уже обрабатывает другую демку. Дождись завершения текущего разбора.")
        try:
            demo_to_check = prepare_demo_file(source_demo, temporary)
            try:
                return diagnose_demo(demo_to_check)
            except ImportError as exc:
                raise HTTPException(503, "Rust demoparser2 не установлен в этой сборке") from exc
            except Exception as exc:
                log.exception("demoparser2 cross-check failed")
                raise HTTPException(422, f"Независимая проверка демки не удалась: {exc}") from exc
        except DemoSizeLimitError as exc:
            raise HTTPException(413, str(exc)) from exc
        except (OSError, EOFError, ValueError) as exc:
            raise HTTPException(422, f"Не удалось распаковать демку: {exc}") from exc
        finally:
            try:
                temporary.unlink(missing_ok=True)
            finally:
                replay_parse_lock.release()

    def _run_external_process(args: list[str], *, cwd: Path, timeout: int, asset=False, check=None) -> subprocess.CompletedProcess:
        if external_process_shutdown_event.is_set():
            if asset:
                raise asset_limits.AssetLimit("Операция отменена при закрытии приложения.")
            raise RuntimeError("Приложение завершает работу; запуск Source2Viewer отменён")
        if check:
            check()
        pipes = {"bufsize": 0} if asset else {"text": True, "encoding": "utf-8", "errors": "replace"}
        process = subprocess.Popen(
            args, cwd=str(cwd), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, **pipes,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        with external_process_lock:
            if external_process_shutdown_event.is_set():
                process.terminate()
            else:
                external_processes.add(process)
        try:
            if asset:
                stdout, stderr = asset_limits.collect(process, args, timeout, external_process_shutdown_event, check)
            else:
                stdout, stderr = process.communicate(timeout=timeout)
            return subprocess.CompletedProcess(args, process.returncode, stdout, stderr)
        except subprocess.TimeoutExpired as exc:
            if asset:
                raise asset_limits.AssetLimit("Не удалось дождаться остановки внешнего процесса.") from exc
            if process.poll() is None:
                process.terminate()
            try:
                stdout, stderr = process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                stdout, stderr = process.communicate()
            raise subprocess.TimeoutExpired(args, timeout, output=stdout, stderr=stderr) from exc
        except BaseException:
            if process.poll() is None:
                try:
                    process.terminate()
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            raise
        finally:
            with external_process_lock:
                external_processes.discard(process)

    def _resolve_cs2_root(game_path: str, map_name: str) -> Path:
        saved = settings.get().get("cs2_game_path", "")
        root = installed_map_root(map_name, game_path, saved)
        if root:
            if str(root) != saved:
                settings.update({"cs2_game_path": str(root)})
            return root
        raise HTTPException(404, "Не найдена установленная карта CS2. Укажи корневую папку игры, содержащую game/csgo/maps.", headers={"X-Map-Error": "game-path"})

    def _inspect_cs2_root(root: Path) -> dict:
        root = root.expanduser().resolve()
        gameinfo = root / "game" / "csgo" / "gameinfo.gi"
        windows_engine = root / "game" / "bin" / "win64" / "cs2.exe"
        linux_engine = root / "game" / "cs2.sh"
        pak = root / "game" / "csgo" / "pak01_dir.vpk"
        tools_launcher = root / "game" / "bin" / "win64" / "csgocfg.exe"
        engine = windows_engine if windows_engine.is_file() else linux_engine
        valid = gameinfo.is_file() and engine.is_file()
        return {"root": str(root), "valid": valid,
                "gameinfo": str(gameinfo) if gameinfo.is_file() else None,
                "engine": str(engine) if engine.is_file() else None,
                "base_vpk": str(pak) if pak.is_file() else None,
                "workshop_tools_launcher": str(tools_launcher) if tools_launcher.is_file() else None,
                "workshop_tools_installed": tools_launcher.is_file(),
                "missing": [x for x, ok in (("game/csgo/gameinfo.gi", gameinfo.is_file()),
                    ("game/bin/win64/cs2.exe or game/cs2.sh", engine.is_file())) if not ok]}

    @app.get("/api/cs2/installations")
    def cs2_installations():
        saved = settings.get().get("cs2_game_path", "")
        candidates = ([Path(saved)] if saved else []) + steam_cs2_candidates()
        found, seen = [], set()
        for candidate in candidates:
            try:
                key = str(candidate.resolve()).lower()
                if key in seen:
                    continue
                seen.add(key)
                info = _inspect_cs2_root(candidate)
                if info["valid"]:
                    found.append(info)
            except OSError:
                continue
        return {"installations": found, "saved_path": saved, "steam_detected": bool(found),
                "message": None if found else "CS2 не найден автоматически. Укажи корневую папку игры."}

    @app.post("/api/cs2/installation")
    def set_cs2_installation(req: PathReq):
        if not req.path.strip():
            raise HTTPException(400, "Укажите папку CS2")
        root = Path(_cs2_folder(req.path)).expanduser()
        if not root.is_dir():
            raise HTTPException(404, "Папка игры не найдена")
        info = _inspect_cs2_root(root)
        if not info["valid"]:
            raise HTTPException(400, "Не найдены game/csgo/gameinfo.gi и исполняемый файл CS2.")
        settings.update({"cs2_game_path": info["root"]})
        return {"saved": True, **info}

    map_probe_gate = threading.Lock()

    def _run_map_probe(*args, **kwargs):
        # Serialize with normal VRF exports, releasing the gate between maps.
        if not source2viewer_lock.acquire(blocking=False):
            raise HTTPException(409, "Идёт подготовка 3D. Повторите после её завершения.")
        try:
            return _run_external_process(*args, **kwargs)
        finally:
            source2viewer_lock.release()

    @app.post("/api/cs2/map-evidence")
    def map_evidence(request: LocalRequest):
        if (request.headers.get("sec-fetch-site", "same-origin") != "same-origin"
                or request.headers.get("X-Aqviro-Local") != "map-evidence"):
            raise HTTPException(403, "Откройте настройки приложения.")
        if not map_probe_gate.acquire(blocking=False):
            raise HTTPException(409, "Проверка карт уже выполняется.")
        try:
            saved = settings.get().get("cs2_game_path", "")
            root = Path(saved)
            if (not root.is_absolute() or root.anchor.startswith(("//", "\\\\"))
                    or not _inspect_cs2_root(root)["valid"]):
                raise HTTPException(400, "Сначала сохраните папку установленной CS2.")
            result = map_diagnostics.collect(root, dirs["data"], source2viewer_executable(),
                                             _run_map_probe, external_process_shutdown_event)
            return JSONResponse(result, headers={"Cache-Control": "private, no-store"})
        except (OSError, ValueError, RuntimeError):
            raise HTTPException(503, "Не удалось проверить папку карт или встроенные инструменты.") from None
        finally:
            map_probe_gate.release()

    def _export_cache_key(asset: Path) -> str:
        try:
            return export_cache_key(asset)
        except OSError as exc:
            raise HTTPException(503, "Не удалось проверить ресурсы CS2 или Source 2 Viewer CLI") from exc

    def _map_result(map_name: str, cache_key: str) -> dict:
        return {"status": "ready", "map_name": map_name, "cache_key": cache_key,
                "url": f"/api/3d-viewer/maps/{map_name}/{cache_key}/maps/{map_name}.gltf"}

    def _cached_map(cache, name):
        try:
            return ready_map(cache, name)
        except (OSError, ValueError) as exc:
            raise HTTPException(409, "Проверьте доступ и ссылки в каталоге карт.") from exc

    def _stage_map(map_name, vpk, cache):
        if ready_map(cache, map_name):
            return
        target = next((p for p in map_revisions(cache) if not os.path.lexists(p)), None)
        if not target:
            raise RuntimeError("Все ревизии заняты. Проверьте повреждённые копии карт перед повтором.")
        extractor = source2viewer_executable()
        cache.parent.mkdir(parents=True, exist_ok=True)
        map_path(dirs["data"], cache.parent)
        with tempfile.TemporaryDirectory(prefix=".map-", dir=cache.parent) as tmp:
            stage = Path(tmp) / "export"
            stage.mkdir()
            budget = asset_limits.MapBudget(cache.parents[1], Path(tmp), external_process_shutdown_event)
            scene = stage / "maps" / f"{map_name}.gltf"
            stamp = map_instances.source_stamp(vpk)
            args = [
                str(extractor), "-i", str(vpk), "-o", str(stage), "-d",
                "--game", str(vpk.parents[1]),
                "--vpk_filepath", f"maps/{map_name}.vmap_c",
                "--gltf_export_format", "gltf", "--gltf_export_materials", "--gltf_export_extras",
                "--gltf_textures_adapt", "--threads", str(max(2, min(8, os.cpu_count() or 4))),
            ]
            completed = _run_external_process(args, cwd=extractor.parent, timeout=1800,
                                              asset=True, check=budget.check)
            budget.check()
            if completed.returncode != 0 or not scene.is_file():
                detail = (completed.stderr or completed.stdout or "Source 2 extractor failed").strip()
                raise RuntimeError(f"Не удалось извлечь 3D-карту {map_name}: {detail[-1200:]}")
            try:
                placements = {}
                normalize_export_paths(scene, budget.check, placements=placements)
            except (ValueError, KeyError, TypeError, RecursionError, AttributeError) as exc:
                raise RuntimeError(f"Ошибка glTF карты. Проверьте ресурсы игры и повторите. {str(exc)[:200]}") from exc
            if not scene_valid(scene):
                raise RuntimeError("Экспорт карты повреждён или нет привязанных цветовых текстур. Проверьте pak01_dir.vpk и части pak01_*.vpk в game\\csgo.")
            budget.check(64)
            with (stage / ".extraction-complete").open("x", encoding="utf-8") as marker:
                marker.write(map_name)
            report = replay_cache.write_instance_report(scene, vpk, stamp, placements, budget)
            if export_cache_key(vpk) != cache.name:
                raise RuntimeError("Файлы CS2 изменились. Повторите подготовку карты.")
            map_path(dirs["data"], target)
            try:
                budget.finish()
            except asset_limits.AssetLimit:
                # The final entry count includes the optional report. Only
                # discard the file we created in this unpublished stage.
                if report is None or budget.shutdown.is_set():
                    raise
                report.unlink()
                budget.finish()
            if os.path.lexists(target):
                raise RuntimeError("Ревизия уже занята. Повторите запрос карты.")
            stage.rename(target)

    def _extract_3d_map(map_name, vpk, cache):
        result = {"status": "error", "error": "Подготовка карты прервана. Повторите запрос."}
        try:
            deadline = time.monotonic() + 1860
            while not source2viewer_lock.acquire(timeout=0.1):
                if external_process_shutdown_event.is_set() or time.monotonic() >= deadline:
                    raise RuntimeError("Ожидание подготовки карты прервано. Повторите запрос.")
            try:
                if not external_process_shutdown_event.is_set():
                    _stage_map(map_name, vpk, cache)
                    result = {"status": "ready"}
            finally:
                source2viewer_lock.release()
        except Exception as exc:
            log.exception("Не удалось подготовить 3D-карту %s", map_name)
            result["error"] = str(exc)[:1500] or result["error"]
        finally:
            with map_preparation_lock:
                map_preparation_jobs[f"{map_name}:{cache.name}"] = result
                map_workers.discard(threading.current_thread())

    @app.post("/api/3d-viewer/map")
    def prepare_3d_map(req: Map3DReq, status_only: bool = False):
        map_name = req.map_name.strip().lower()
        if not re.fullmatch(r"de_[a-z0-9_]{2,48}", map_name):
            raise HTTPException(400, "Неподдерживаемое имя карты CS2")
        game_root = _resolve_cs2_root(_cs2_folder(req.game_path), map_name)
        vpk = game_root / "game" / "csgo" / "maps" / f"{map_name}.vpk"
        cache_key = _export_cache_key(vpk)
        with map_preparation_lock:
            if map_preparation_jobs.get(f"{map_name}:{cache_key}", {}).get("status") == "preparing":
                return {"status": "preparing", "map_name": map_name, "job_id": cache_key}
        cache = dirs["data"] / "3d_maps" / map_name / cache_key
        ready = _cached_map(cache, map_name)
        if ready:
            return _map_result(map_name, ready.name)
        job_key = f"{map_name}:{cache_key}"
        if status_only:
            with map_preparation_lock:
                job = map_preparation_jobs.get(job_key)
                if job is not None and job.get("status") != "ready":
                    return {"status": job.get("status", "preparing"), "map_name": map_name,
                            "job_id": cache_key, "error": job.get("error", "")}
            return {"status": "error", "map_name": map_name, "job_id": cache_key,
                    "error": "Подготовка карты была прервана. Запусти её повторно."}
        with map_preparation_lock:
            job = map_preparation_jobs.get(job_key)
            if job is None or job.get("status") in {"error", "ready"}:
                if external_process_shutdown_event.is_set():
                    raise HTTPException(503, "Приложение завершает работу.")
                if len(map_workers) >= 2:
                    raise HTTPException(429, "Очередь карт занята. Дождитесь завершения и повторите.")
                map_preparation_jobs.pop(job_key, None)
                if len(map_preparation_jobs) >= 32:
                    oldest = next(k for k, v in map_preparation_jobs.items() if v["status"] != "preparing")
                    del map_preparation_jobs[oldest]
                worker = threading.Thread(target=_extract_3d_map, args=(map_name, vpk, cache),
                                          name=f"cs2-map-{map_name}", daemon=True)
                map_preparation_jobs[job_key] = {"status": "preparing"}
                map_workers.add(worker)
                try:
                    worker.start()
                except Exception as exc:
                    map_workers.discard(worker)
                    map_preparation_jobs[job_key] = {"status": "error", "error": str(exc)}
                    raise HTTPException(503, "Не удалось запустить подготовку 3D-карты") from exc
        return {"status": "preparing", "map_name": map_name, "job_id": cache_key}

    @app.get("/api/3d-viewer/map/{map_name}/{cache_key}")
    def three_d_map_status(map_name: str, cache_key: str):
        if not re.fullmatch(r"de_[a-z0-9_]{2,48}", map_name) or not re.fullmatch(r"(?:v4-[0-9a-f]{20}(?:-r[1-4])?|v3-[0-9]+-[0-9]+|v2-[0-9]+-[0-9]+|[0-9]+-[0-9]+)", cache_key):
            raise HTTPException(400, "Некорректный идентификатор подготовки карты")
        job_key = f"{map_name}:{cache_key}"
        with map_preparation_lock:
            if map_preparation_jobs.get(f"{map_name}:{cache_key}", {}).get("status") == "preparing":
                return {"status": "preparing", "map_name": map_name, "job_id": cache_key}
        cache = dirs["data"] / "3d_maps" / map_name / cache_key
        ready = _cached_map(cache, map_name)
        if ready:
            return _map_result(map_name, ready.name)
        with map_preparation_lock:
            job = map_preparation_jobs.get(job_key)
            if job is None or job.get("status") == "ready":
                return {"status": "error", "map_name": map_name,
                        "error": "Подготовка карты не найдена или была прервана. Запросите карту повторно."}
            return {"status": job.get("status", "preparing"), "map_name": map_name,
                    "error": job.get("error", "")}

    from . import viewmodel as vm
    run_asset = partial(_run_external_process, asset=True)
    ASSET_ERRORS = (ValueError, TypeError, KeyError, AttributeError, IndexError, OSError,
                    subprocess.SubprocessError, wave.Error, EOFError, struct.error, OverflowError)
    VIEWMODEL_FILES = {model + ".glb" for _, model, _, _ in vm.WEAPONS.values()}

    def _check_loaded_map(req: LocalResourcesReq, pak: Path):
        if req.map_key is None:
            return
        # Only compare against server-derived keys. Never resolve a client key as a path.
        asset = pak.parent / "maps" / f"{req.map_name.strip().lower()}.vpk"
        if (not asset.is_file() or asset.resolve() != asset
                or req.map_key not in {p.name for p in map_revisions(Path(_export_cache_key(asset)))}):
            raise HTTPException(409, "Карта или установка CS2 изменилась. Откройте 3D заново.")

    def _local_assets(req: LocalResourcesReq, *, readonly=False):
        name = req.map_name.strip().lower()
        if not re.fullmatch(r"de_[a-z0-9_]{2,48}", name):
            raise HTTPException(400, "Неподдерживаемое имя карты CS2")
        game_path = _cs2_folder(req.game_path)
        if readonly:
            path = game_path or settings.get().get("cs2_game_path", "")
            if not path:
                detected = installed_map_root(name, "", "")
                path = str(detected) if detected else ""
            if not path or path.startswith(("//", "\\\\")):
                raise HTTPException(409, "Не определена локальная установка CS2")
            root = Path(path).expanduser().resolve()
        else:
            root = _resolve_cs2_root(game_path, name)
        pak = root / "game" / "csgo" / "pak01_dir.vpk"
        if not pak.is_file() or pak.resolve() != pak or str(pak).startswith(("//", "\\\\")):
            raise HTTPException(404, "Не найден локальный game/csgo/pak01_dir.vpk. Проверьте корневую папку CS2.")
        try:
            _check_loaded_map(req, pak)
            cache = vm.asset_folder(dirs["data"], _export_cache_key(pak))
            if not readonly:
                cache.mkdir(parents=True, exist_ok=True)
        except (ValueError, OSError) as exc:
            raise HTTPException(422, "Недоступен каталог локальных ресурсов") from exc
        return pak, cache, source2viewer_executable()

    def _plan_item(cache, kind, key):
        item = {"kind": kind, "key": key, "status": "unsupported", "selectable": False, "detail": ""}
        if kind == "pov" and key not in vm.WEAPONS:
            item["detail"] = "Нет подтверждённого комплекта POV"
            return item
        if kind == "effect" and key == "unknownshot":
            return {**item, "status": "unknown", "detail": "Нет подтверждённого оружия в момент выстрела"}
        if kind == "effect" and key not in vm.EFFECTS:
            item["detail"] = "Нет подходящего эффекта в каталоге"
            return item
        if cache is None:
            return {**item, "status": "unknown", "detail": "Не удалось определить версию кэша CS2"}
        tag = vm.WEAPONS[key][1] if kind == "pov" else ""
        try:
            if kind == "effect":
                vm.cached_pcm(cache, key)
                return {**item, "status": "ready", "detail": "PCM WAV"}
            current = vm.revision(dirs["data"], cache, tag)
            manifest = vm.read_manifest(current, key)
            missing = manifest["missing"]
            return {
                **item,
                "status": "partial" if missing or key in vm.LIMITS else "ready",
                "selectable": bool(missing) and key != "aug",
                "detail": " · ".join(
                    filter(
                        None,
                        [
                            ", ".join(manifest["clips"]),
                            "нет " + ", ".join(missing) if missing else "",
                            vm.LIMITS.get(key),
                        ],
                    )
                ),
            }
        except vm.LegacyClips as exc:
            return {**item, "status": "missing", "selectable": True, "detail": str(exc)}
        except ASSET_ERRORS:
            if kind == "pov" and key == "aug":
                return {**item, "detail": "AUG · путь основной модели не подтверждён"}
            files = [tag + ".current", tag + ".v2.json"] if tag else [vm.effect_filename(key)]
            invalid = any((cache / f).exists() or (cache / f).is_symlink() for f in files)
            detail = vm.LIMITS.get(key, "") if tag else ""
            return {
                **item,
                "status": "invalid" if invalid else "missing",
                "selectable": True,
                "detail": (
                    " · ".join(filter(None, [", ".join(vm.actions(key)), detail])) if tag else "PCM WAV"
                ),
            }

    plan_gate = threading.Lock()

    @app.post("/api/3d-viewer/asset-plan")
    def asset_plan(req: PlanReq):
        if len(req.weapons) + len(req.effects) > 96 or any(
            not re.fullmatch(r"[a-zA-Z0-9 ._+-]{1,64}", v) for v in req.weapons + req.effects
        ):
            raise HTTPException(400, "Недопустимый список ресурсов")
        detail = ""
        auto_ready = False
        try:
            pak, cache, _ = _local_assets(req, readonly=True)
            # Only a plan bound to the loaded map and a complete local installation
            # may start without a click. Keep manual cache inspection available.
            if req.map_key:
                installation = _inspect_cs2_root(pak.parents[2])
                auto_ready = installation["valid"] and installation["base_vpk"] == str(pak)
                if not auto_ready:
                    detail = "Проверьте установку CS2. Отсутствует " + ", ".join(
                        installation["missing"] or ["game/csgo/pak01_dir.vpk"]
                    )
        except HTTPException as exc:
            cache, detail = None, exc.detail
        except OSError:
            cache, detail = None, "Не удалось проверить локальные ресурсы CS2"
        if not plan_gate.acquire(False):
            raise HTTPException(409, "Проверка кэша уже выполняется. Обновите план.")
        try:
            items = []
            for kind, group in (("pov", req.weapons), ("effect", req.effects)):
                unique = {}
                for value in group:
                    key = vm.canonical(value) if kind == "pov" else value
                    unique.setdefault(key, []).append(value)
                for key, names in unique.items():
                    items.append({**_plan_item(cache, kind, key), "names": names})
            return {"identity": cache.name if cache else None, "items": items, "detail": detail,
                    "auto_ready": auto_ready}
        finally:
            plan_gate.release()

    def _check_plan(req, pak, cache):
        _check_loaded_map(req, pak)
        if req.identity is not None and (
            cache.name != req.identity or _export_cache_key(pak) != req.identity
        ):
            raise HTTPException(409, "Установка CS2 изменилась. Обновите план.")

    @app.post("/api/3d-viewer/viewmodel")
    def prepare_viewmodel(req: ViewModelReq, inspect_only: bool = False):
        weapon = vm.canonical(req.weapon)
        if weapon not in vm.WEAPONS:
            raise HTTPException(400, "Нет подтверждённой модели POV для этого предмета")
        pak, cache, cli = _local_assets(req, readonly=req.identity is not None)
        tag = vm.WEAPONS[weapon][1]
        lock = source2viewer_lock if req.extract or inspect_only else model_read_lock
        with lock:
            _check_plan(req, pak, cache)
            try:
                current = vm.revision(dirs["data"], cache, tag)
                result = vm.read_manifest(current, weapon)
            except ASSET_ERRORS:
                result = None
            try:
                if inspect_only:
                    return {
                        "source": vm.inventory(cli, pak, weapon, run_asset),
                        "cached": list(result["clips"]) if result else [],
                    }
                if weapon == "aug" and not result:
                    raise HTTPException(400, "Путь модели AUG не подтверждён")
                if req.extract and weapon != "aug" and (not result or result["missing"]):
                    cache.mkdir(parents=True, exist_ok=True)
                    with tempfile.TemporaryDirectory(dir=cache) as tmp:
                        stage = Path(tmp) / "export"
                        budget = asset_limits.ExportBudget(
                            cache, Path(tmp), asset_limits.MODEL_BYTES, external_process_shutdown_event
                        )
                        fresh = vm.prepare(weapon, pak, stage, cli, partial(run_asset, check=budget.check))
                        budget.finish()
                        if result and not set(fresh["clips"]) > set(result["clips"]):
                            raise ValueError("Нет новых совместимых клипов. Прежняя модель сохранена")
                        _check_plan(req, pak, cache)
                        current = vm.publish(cache, stage, tag, budget=budget)
                        result = fresh
                if not result:
                    raise HTTPException(404, "Нет проверенного кэша. Откройте настройки 3D → Ресурсы CS2")
                if req.identity is not None:
                    return _plan_item(cache, "pov", weapon)
                return {
                    **result,
                    "limitation": vm.LIMITS.get(weapon, ""),
                    "base": f"/api/3d-viewer/agents/{current.name}/",
                }
            except ValueError as exc:
                raise HTTPException(422, str(exc)[:180]) from exc
            except ASSET_ERRORS as exc:
                raise HTTPException(422, "Экспорт POV прерван. Проверьте установку и место на диске") from exc

    @app.post("/api/3d-viewer/effects/cache")
    def cached_effects(req: CachedEffectsReq):
        if len(req.keys) > 32 or any(not re.fullmatch(r"[a-z0-9]{1,48}", k) for k in req.keys):
            raise HTTPException(400, "Недопустимый список эффектов")
        pak, cache, _ = _local_assets(req, readonly=True)
        remaining = 12 << 20
        results = {}
        for key in dict.fromkeys(req.keys):
            if key not in vm.EFFECTS:
                results[key] = "unsupported"
                continue
            target = cache / vm.effect_filename(key)
            if not target.exists() and not target.is_symlink():
                results[key] = "missing"
            else:
                try:
                    data = vm.cached_pcm(cache, key)
                except ASSET_ERRORS:
                    results[key] = "corrupt"
                    continue
                if len(data) > remaining:
                    results[key] = "limit"
                    continue
                remaining -= len(data)
                results[key] = {"pcm": base64.b64encode(data).decode("ascii")}
                source = vm.effect_source(cache, key, data)
                if source:
                    results[key]["source"] = source
        if cache.name != _export_cache_key(pak):
            raise HTTPException(409, "Установка CS2 изменилась")
        return JSONResponse(results, headers={"Cache-Control": "no-store"})

    @app.post("/api/3d-viewer/effect")
    def prepare_effect(req: ViewModelReq):
        if not req.extract or req.weapon not in vm.EFFECTS:
            raise HTTPException(400, "Выберите поддерживаемый эффект CS2")
        pak, cache, cli = _local_assets(req, readonly=req.identity is not None)
        try:
            with source2viewer_lock:
                _check_plan(req, pak, cache)
                cache.mkdir(parents=True, exist_ok=True)
                sample = vm.sound_sample(
                    req.weapon, pak, cache, cli, run_asset, external_process_shutdown_event, _export_cache_key
                )
                if req.identity is not None:
                    _check_plan(req, pak, cache)
                    return _plan_item(cache, "effect", req.weapon)
            return FileResponse(sample, media_type="audio/wav", headers={"Cache-Control": "no-store"})
        except ValueError as exc:
            raise HTTPException(422, str(exc)[:180]) from exc
        except ASSET_ERRORS as exc:
            raise HTTPException(422, "Нет совместимого PCM WAV или экспорт прерван") from exc

    def _prepare_3d_agents(req: AssetReq):
        pak, cache, extractor = _local_assets(req, readonly=req.identity is not None)
        _check_plan(req, pak, cache)
        if req.extract:
            cache.mkdir(parents=True, exist_ok=True)

        def glb_has_meshes(asset: Path) -> bool:
            try:
                with asset.open("rb") as stream:
                    header = stream.read(12)
                    if len(header) != 12 or header[:4] != b"glTF":
                        return False
                    chunk_size = int.from_bytes(stream.read(4), "little")
                    chunk_type = int.from_bytes(stream.read(4), "little")
                    if chunk_type != 0x4E4F534A or chunk_size > 16 * 1024 * 1024:
                        return False
                    document = json.loads(stream.read(chunk_size).decode("utf-8").rstrip(" \\0"))
                    return isinstance(document, dict) and bool(document.get("meshes"))
            except (OSError, ValueError, UnicodeDecodeError):
                return False

        def glb_has_agent_animations(asset: Path) -> bool:
            try:
                with asset.open("rb") as stream:
                    header = stream.read(12)
                    if len(header) != 12 or header[:4] != b"glTF":
                        return False
                    chunk_size = int.from_bytes(stream.read(4), "little")
                    chunk_type = int.from_bytes(stream.read(4), "little")
                    if chunk_type != 0x4E4F534A or chunk_size > 16 * 1024 * 1024:
                        return False
                    document = json.loads(stream.read(chunk_size).decode("utf-8").rstrip(" \\0"))
                    if not isinstance(document, dict):
                        return False
                    names = [str(item.get("name", "")).lower() for item in document.get("animations", [])]
                    return (
                        any(re.search(r"idle|stand", name) for name in names) and
                        any(re.search(r"walk|run|move", name) for name in names)
                    )
            except (OSError, ValueError, UnicodeDecodeError, AttributeError):
                return False

        model_paths = {
            "ct": (
                "agents/models/ctm_sas/ctm_sas_variantf.vmdl_c",
                "agents/models/ctm_sas/ctm_sas.vmdl_c",
                "agents/models/ctm_swat/ctm_swat.vmdl_c",
                "agents/models/ctm_fbi/ctm_fbi.vmdl_c",
            ),
            "t": (
                "agents/models/tm_leet/tm_leet_varianta.vmdl_c",
                "agents/models/tm_leet/tm_leet.vmdl_c",
                "agents/models/tm_phoenix/tm_phoenix.vmdl_c",
                "agents/models/tm_anarchist/tm_anarchist.vmdl_c",
            ),
        }
        locomotion = ",".join(["idle_rifle", "idle_crouch_rifle"] + [
            f"{gait}_{direction}_rifle"
            for gait in ("walk", "run", "crouch")
            for direction in ("n", "ne", "e", "se", "s", "sw", "w", "nw")
        ])
        available = {}
        warnings = []
        for side, candidates in model_paths.items():
            previous = []
            try:
                current = vm.revision(dirs["data"], cache, side)
                previous = vm.geometry(current, side + ".glb")
                available[side] = f"/api/3d-viewer/agents/{current.name}/{side}.glb"
                if not any("death" in c.lower() for c in previous):
                    warnings.append(side.upper() + " · нет клипа смерти в кэше")
                    # Automatic plan reuses moving agents. Manual export can seek extra clips.
                    if (req.identity is not None
                            and any(re.search(r"idle|stand", c, re.IGNORECASE) for c in previous)
                            and any(re.search(r"walk|run|move", c, re.IGNORECASE) for c in previous)):
                        continue
                else:
                    continue
            except ASSET_ERRORS:
                if not req.extract:
                    present = any(os.path.lexists(cache / (side + ext)) for ext in (".current", ".glb"))
                    reason = "модель или её зависимости не прошли проверку" if present else "нет модели для этой версии"
                    warnings.append(f"{side.upper()} · {reason}. Откройте настройки 3D → Ресурсы CS2")
            if not req.extract:
                continue
            export_deadline = time.monotonic() + 180
            with tempfile.TemporaryDirectory(dir=cache) as tmp:
                stage = Path(tmp) / "export"
                stage.mkdir()
                budget = asset_limits.ExportBudget(cache, Path(tmp), asset_limits.MODEL_BYTES, external_process_shutdown_event)
                output = stage / f"{side}.glb"
                last_error = "Модель не найдена в VPK или GLB без геометрии"
                exported = False
                # CS2 builds use both characters/models and agents/models.
                paths = [candidate.replace("agents/", "characters/") for candidate in candidates]
                run = partial(run_asset, check=budget.check)
                entries = vm.vpk_entries(extractor, pak, list(candidates) + paths, run)
                for model_path in list(candidates) + paths:
                    if model_path not in entries or entries[model_path] > 64 << 20:
                        continue
                    for mesh_filter in ("thirdperson_body,thirdperson_default_gloves", None):
                        for animation_filter in (locomotion + ",death_chest_a", locomotion, "idle_rifle,walk_n_rifle,run_n_rifle,idle_crouch_rifle", "idle,walk,run,crouch,duck,death,die", "idle,walk,run", None, "disabled"):
                            output.unlink(missing_ok=True)
                            args = [
                                str(extractor), "-i", str(pak), "-f", model_path, "-o", str(output), "-d",
                                "--game", str(pak.parent),
                                "--gltf_export_format", "glb", "--gltf_export_materials",
                                "--gltf_textures_adapt",
                            ]
                            if animation_filter != "disabled":
                                args.append("--gltf_export_animations")
                            if animation_filter and animation_filter != "disabled":
                                args.extend(["--gltf_animation_list", animation_filter])
                            if mesh_filter:
                                args.extend(["--gltf_mesh_list", mesh_filter])
                            remaining = export_deadline - time.monotonic()
                            if remaining <= 0:
                                raise asset_limits.AssetLimit("Истекло время извлечения модели агента.")
                            completed = run(args, cwd=extractor.parent, timeout=max(1, int(remaining)))
                            if (
                                completed.returncode == 0 and output.is_file() and
                                0 < output.stat().st_size <= 100 * 1024 * 1024 and
                                glb_has_meshes(output) and
                                (animation_filter == "disabled" or glb_has_agent_animations(output))
                            ):
                                last_error = ""
                                exported = True
                                break
                            output.unlink(missing_ok=True)
                            last_error = (
                                completed.stderr or completed.stdout or
                                "Source 2 export did not produce a GLB with mesh geometry"
                            ).strip()[-500:]
                        if exported or time.monotonic() >= export_deadline:
                            break
                    if exported or time.monotonic() >= export_deadline:
                        break
                if last_error:
                    warnings.append(f"{side.upper()}: {last_error}")
                    continue
                try:
                    clips = vm.geometry(stage, output.name)
                    if side in available and not set(clips) > set(previous):
                        warnings.append(side.upper() + " · дополнительных совместимых клипов нет")
                        continue
                    budget.finish()
                    _check_plan(req, pak, cache)
                    dest = vm.publish(cache, stage, side)
                    available[side] = f"/api/3d-viewer/agents/{dest.name}/{side}.glb"
                    if any("death" in c.lower() for c in clips):
                        warnings = [w for w in warnings if not w.startswith(side.upper())]
                    else:
                        warnings.append(side.upper() + " · смерть не экспортирована")
                except ASSET_ERRORS:
                    warnings.append(side.upper() + " · не удалось проверить модель или текстуры")
        return {"available": bool(available), "models": available, "warnings": warnings,
                "source": "local_cs2_install"}

    @app.post("/api/3d-viewer/agents")
    def prepare_3d_agents(req: AssetReq):
        if req.extract and not agent_preparation_lock.acquire(blocking=False):
            raise HTTPException(409, "Экспорт моделей агентов уже выполняется. Дождитесь его завершения.")
        try:
            lock = source2viewer_lock if req.extract else model_read_lock
            with lock:
                return _prepare_3d_agents(req)
        except ASSET_ERRORS as exc:
            raise HTTPException(422, "Ошибка экспорта агентов. Проверьте VPK и свободное место") from exc
        finally:
            if req.extract:
                agent_preparation_lock.release()

    @app.get("/api/3d-viewer/agents/{cache_key}/{asset_name}")
    def serve_3d_agent_asset(cache_key: str, asset_name: str):
        if not re.fullmatch(r"(?:v4-[0-9a-f]{20}|v3-[0-9]+-[0-9]+|v2-[0-9]+-[0-9]+)", cache_key) or not (
            asset_name in ("ct.glb", "t.glb", "arms.glb") or asset_name in VIEWMODEL_FILES or re.fullmatch(r"[a-zA-Z0-9_.-]{1,240}\.png", asset_name)
        ):
            raise HTTPException(400, "Некорректный путь к модели агента")
        try:
            root = vm.asset_folder(dirs["data"], cache_key)
            target = vm.local_file(root, asset_name, (64 if asset_name.endswith(".png") else 100) << 20)
        except (ValueError, OSError) as exc:
            raise HTTPException(404, "Недоступный ресурс") from exc
        if not target.is_relative_to(root) or not target.is_file():
            raise HTTPException(404, "Модель агента не найдена")
        # Source 2 Viewer writes PNGs beside binary GLTF, even for GLB exports.
        texture = asset_name.endswith(".png")
        if texture:
            if target != root / asset_name:
                raise HTTPException(404, "Недопустимый путь к текстуре")
            with target.open("rb") as stream:
                if stream.read(8) != b"\x89PNG\r\n\x1a\n":
                    raise HTTPException(404, "Повреждённая текстура агента")
        return FileResponse(target, media_type="image/png" if texture else "model/gltf-binary",
                            headers={"Cache-Control": "public, max-age=31536000, immutable"})

    @app.get("/api/3d-viewer/maps/{map_name}/{cache_key}/{asset_path:path}")
    def serve_3d_map_asset(map_name: str, cache_key: str, asset_path: str):
        if not re.fullmatch(r"de_[a-z0-9_]{2,48}", map_name) or not re.fullmatch(r"(?:v4-[0-9a-f]{20}(?:-r[1-4])?|v3-[0-9]+-[0-9]+|v2-[0-9]+-[0-9]+)", cache_key):
            raise HTTPException(400, "Некорректный путь к ресурсу карты")
        try:
            root = map_path(dirs["data"], dirs["data"] / "3d_maps" / map_name / cache_key)
            target = map_path(root, root / asset_path)
            if (not map_complete(root, map_name) or not target.is_file()
                    or target.name.startswith(".") or target.resolve().name.startswith(".")):
                raise ValueError
        except (OSError, ValueError) as exc:
            raise HTTPException(404, "Ресурс карты не найден") from exc
        return FileResponse(target, headers={"Cache-Control": "public, max-age=31536000, immutable"})

    @app.get("/3d-viewer", include_in_schema=False)
    @app.get("/3d-viewer/", include_in_schema=False)
    def three_d_viewer_index():
        path = web_dir() / "3d-viewer" / "index.html"
        if not path.is_file():
            raise HTTPException(503, "3D Replay frontend ещё не собран")
        return FileResponse(path, media_type="text/html")

    @app.get("/3d-viewer/{asset_path:path}", include_in_schema=False)
    def three_d_viewer_asset(asset_path: str):
        root = (web_dir() / "3d-viewer").resolve()
        target = (root / asset_path).resolve()
        if not target.is_relative_to(root) or not target.is_file():
            raise HTTPException(404, "3D Replay asset not found")
        return FileResponse(target, headers={"Cache-Control": "public, max-age=31536000, immutable"})

    @app.post("/api/faceit/resolve")
    def faceit_resolve(req: FaceitResolveReq):
        """Resolve demo SteamID64 values to FACEIT nicknames; never substitutes guessed names."""
        key = settings.get().get("faceit_api_key", "")
        if not key:
            return {"configured": False, "players": {}}
        import time
        from concurrent.futures import ThreadPoolExecutor
        def resolve_one(raw_sid):
            sid = str(raw_sid).strip()
            if not sid.isdigit() or len(sid) != 17:
                return sid, None
            with faceit_cache_lock:
                cached = faceit_cache.get(sid)
            if cached and cached[0] > time.time():
                return sid, cached[1]
            profile = None
            for game in ("cs2", "csgo"):
                url = "https://open.faceit.com/data/v4/players?" + urlencode({"game": game, "game_player_id": sid})
                request = Request(url, headers={"Authorization": "Bearer " + key, "Accept": "application/json", "User-Agent": "zequant"})
                try:
                    with urlopen(request, timeout=7) as response:
                        payload = json.loads(response.read().decode("utf-8"))
                    nickname = str(payload.get("nickname") or "").strip()
                    if nickname:
                        profile = {"nickname": nickname, "avatar": payload.get("avatar") or "", "url": payload.get("faceit_url") or "", "player_id": payload.get("player_id") or ""}
                        break
                except HTTPError as exc:
                    if exc.code == 404:
                        continue
                    if exc.code in (401, 403):
                        raise HTTPException(503, "FACEIT API отклонил ключ. Проверь API key в настройках.") from exc
                    if exc.code == 429:
                        raise HTTPException(503, "FACEIT API временно ограничил запросы. Повтори позже.") from exc
                    raise HTTPException(502, f"FACEIT API вернул HTTP {exc.code}") from exc
                except (URLError, TimeoutError, ValueError, OSError) as exc:
                    raise HTTPException(503, f"FACEIT API временно недоступен: {exc}") from exc
            with faceit_cache_lock:
                faceit_cache[sid] = (time.time() + 86400, profile)
            return sid, profile
        steamids = list(dict.fromkeys(req.steamids[:20]))
        with ThreadPoolExecutor(max_workers=5) as pool:
            rows = list(pool.map(resolve_one, steamids))
        return {"configured": True, "players": {sid: profile for sid, profile in rows if profile}}

    @app.post("/api/database/location")
    def set_database_location(req: PathReq):
        raw = str(req.path or "").strip()
        if not raw:
            raise HTTPException(400, "Выбери папку для локальной базы данных")
        folder = Path(raw).expanduser()
        try:
            folder.mkdir(parents=True, exist_ok=True)
            folder = folder.resolve(strict=True)
            if not folder.is_dir():
                raise HTTPException(400, "Нужно выбрать папку, а не файл")
            target = folder / "vodcoach.sqlite"
            if target.resolve() == Path(store.path).resolve():
                settings.update({"database_path": str(target)})
                return {"ok": True, "path": str(target), "restart_required": False, "message": "Эта папка уже используется."}
            probe = folder / ".vodcoach_write_test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            copied = store.backup_to(target)
            settings.update({"database_path": str(copied)})
            return {"ok": True, "path": str(copied), "restart_required": True,
                    "message": "База и файлы телеметрии скопированы. Перезапусти zequant, чтобы переключиться на новое расположение."}
        except HTTPException:
            raise
        except FileExistsError as exc:
            raise HTTPException(409, str(exc)) from exc
        except OSError as exc:
            raise HTTPException(400, f"Не удалось использовать выбранную папку: {exc}") from exc

    storage_gate = threading.Lock()

    @app.post("/api/settings/storage")
    def local_storage(response: Response):
        if not storage_gate.acquire(blocking=False):
            raise HTTPException(409, "Проверка хранилища уже выполняется. Повторите позже.")
        try:
            response.headers["Cache-Control"] = "no-store"
            return storage_snapshot(dirs["home"], dirs["data"], store.path)
        finally:
            storage_gate.release()

    @app.get("/api/settings")
    def get_settings():
        return public_settings()

    @app.put("/api/settings")
    def put_settings(patch: dict):
        if isinstance(patch.get("cs2_game_path"), str):
            patch["cs2_game_path"] = _cs2_folder(patch["cs2_game_path"])
        settings.update(patch)
        return public_settings()

    @app.post("/api/report")
    def report(req: ReportReq):
        res = store.get(req.match_id, req.steamid)
        if not res:
            raise HTTPException(404, "Анализ не найден")
        p = save_report(res, dirs["reports"])
        log.info("Отчёт сохранён: %s", p)
        return {"path": str(p)}

    @app.post("/api/open-folder")
    def open_folder(req: FolderReq):
        if req.name not in ("data", "reports", "logs", "pro_demos"):
            raise HTTPException(400, "unknown folder")
        path = (dirs["data"] / "pro_demos") if req.name == "pro_demos" else dirs[req.name]
        if sys.platform == "win32":
            os.startfile(path)
        return {"path": str(path)}

    if captain_owner:
        @app.get("/pro-knowledge.js")
        def pro_knowledge_script():
            path = web_dir() / "pro_knowledge.js"
            if not path.exists():
                raise HTTPException(404, "Pro Knowledge UI не найдена")
            return FileResponse(path, media_type="application/javascript")

    @app.get("/covers.webp")
    def map_covers():
        return FileResponse(web_dir() / "covers.webp", media_type="image/webp")

    @app.get("/mirage.webp")
    def mirage_banner():
        return FileResponse(web_dir() / "mirage.webp", media_type="image/webp")

    @app.get("/Aqviro-logo.png", include_in_schema=False)
    def aqviro_logo():
        return FileResponse(web_dir() / "Aqviro-logo.png", media_type="image/png")

    @app.get("/tactical.css")
    def tactical_styles():
        return FileResponse(web_dir() / "tactical.css", media_type="text/css")

    # No report upload, account state or API bridge. These three assets
    # also work from a local file tree without the desktop process.
    @app.get("/local-report/", include_in_schema=False)
    def private_reader():
        return FileResponse(web_dir() / "local-report" / "index.html", headers={
            "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
                                       "connect-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            "Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
        })

    @app.get("/local-report/report.js", include_in_schema=False)
    def private_reader_script():
        return FileResponse(web_dir() / "local-report" / "report.js", media_type="application/javascript",
                            headers={"Cache-Control": "no-store"})

    @app.get("/local-report/report.css", include_in_schema=False)
    def private_reader_style():
        return FileResponse(web_dir() / "local-report" / "report.css", media_type="text/css",
                            headers={"Cache-Control": "no-store"})

    @app.get("/tactical.js")
    def tactical_components():
        return FileResponse(web_dir() / "tactical.js", media_type="application/javascript")

    if captain_owner:
        @app.get("/coach-library.js")
        def coach_library_script():
            path = web_dir() / "coach-library.js"
            if not path.is_file():
                raise HTTPException(404, "Coach Library UI не найдена")
            return FileResponse(path, media_type="application/javascript")

    @app.get("/", response_class=HTMLResponse)
    def index():
        # Keep the main UI self-contained and load the optional Captain Knowledge panel.
        html = (web_dir() / "index.html").read_text(encoding="utf-8")
        if captain_owner:
            html = html.replace("</body>", '<script src="/coach-library.js"></script></body>')
        else:
            html = html.replace('<body id="ti">', '<body id="ti" data-captain="off">')
        return HTMLResponse(html, headers={"Cache-Control": "private, no-store"})

    if captain_owner:
        @app.get("/knowledge", response_class=HTMLResponse)
        def captain_workspace():
            return index()

        @app.get("/api/coach-library")
        def coach_library_status():
            return coach_library.status()

        @app.post("/api/coach-library/youtube")
        def coach_library_youtube(req: CoachYouTubeReq):
            try:
                return coach_library.add_youtube(req.url)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc

        @app.post("/api/coach-library/video")
        def coach_library_video(req: CoachVideoReq):
            try:
                return coach_library.add_mp4(req.path)
            except (ValueError, OSError) as exc:
                raise HTTPException(400, str(exc)) from exc

        @app.post("/api/coach-library/transcript")
        def coach_library_transcript(req: CoachTranscriptReq):
            try:
                return coach_library.add_transcript(title=req.title, text=req.text,
                    source_url=req.source_url, segments=req.segments, tags=req.tags)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc

        @app.post("/api/coach-library/search")
        def coach_library_search(req: CoachSearchReq):
            return {"matches": coach_library.search(req.query, limit=req.limit)}

        @app.delete("/api/coach-library/{source_id}")
        def coach_library_delete(source_id: str):
            if not coach_library.delete_source(source_id):
                raise HTTPException(404, "Источник не найден")
            return {"deleted": True}

        @app.get("/api/pro-knowledge/notes")
        def knowledge_notes():
            return pro_knowledge.notes()

        @app.post("/api/pro-knowledge/notes")
        def save_note(payload: dict[str, str]):
            try:
                pro_knowledge.annotate(payload["id"], payload["category"], payload["note"])
            except (ValueError, KeyError) as exc:
                raise HTTPException(422, str(exc)) from exc
            return {"ok": True}

        @app.get("/api/pro-knowledge")
        def pro_knowledge_status():
            return pro_knowledge.status()

        @app.post("/api/pro-knowledge/import")
        def pro_knowledge_import(req: ProImportReq):
            if not req.rights or not req.source.strip():
                raise HTTPException(400, "Укажи происхождение DEM и подтверди право локального использования.")
            try:
                return pro_knowledge.start_import(req.folder, source=req.source, rights=req.rights)
            except RuntimeError as e:
                raise HTTPException(409, str(e))
            except ValueError as e:
                raise HTTPException(400, str(e))

        @app.get("/api/pro-knowledge/episodes")
        def pro_knowledge_episodes(map_name: str = "", kind: str = "", limit: int = 100):
            return pro_knowledge.list_episodes(map_name, kind, limit)

        @app.post("/api/pro-knowledge/similar")
        def pro_knowledge_similar(req: ProSearchReq):
            return pro_knowledge.find_similar(req.context, req.limit)

    @app.get("/api/system")
    def system():
        cfg = settings.get()
        return {"version": __version__, "gpu": llm.gpu_info(), "ai_configured": bool(_configured_ai_key(cfg)), "db": store.path,
                "database_mode": "local", "cloud_database_configured": False,
                "cloud_backend_ready": False, "local_training_db": local_training.path,
                "home": str(dirs["home"]), "configured_database": str(cfg.get("database_path") or store.path), "log": str(dirs["logs"] / "vodcoach.log"), "portable": is_portable(), "machine": machine_info(), "active_job": manager.active_job()}

    def submit(kind: str, spec: dict):
        try:
            return {"job_id": manager.submit(kind, spec).id}
        except JobBusy as e:
            return JSONResponse(status_code=409, content={"detail": str(e), "active_job_id": e.active_id})
        except (OSError, RuntimeError) as e:
            raise HTTPException(503, "Не удалось запустить обработку. Проверьте ресурсы компьютера и повторите.") from e
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.post("/api/jobs")
    def create_job(req: JobReq):
        return submit(req.kind, {"path": req.path, "steamid": req.steamid, "role": req.role, "team": req.team})

    @app.post("/api/scan")            # kept for compatibility: same as POST /api/jobs {kind: scan}
    def scan(req: ScanReq):
        return submit("scan", {"path": req.path})

    @app.post("/api/analyze")         # kept for compatibility: same as POST /api/jobs {kind: analyze}
    def analyze_ep(req: AnalyzeReq):
        return submit("analyze", {"path": req.path, "steamid": req.steamid, "role": req.role, "team": req.team})

    @app.get("/api/jobs/active")
    def active_job():
        return manager.active_job()

    @app.get("/api/jobs/{job_id}")
    def job(job_id: str):
        j = manager.get(job_id)
        if j is None:
            raise HTTPException(404, "job not found")
        # Keep frequent status polling lightweight; replay telemetry is fetched separately.
        j["result"] = None
        return j

    @app.get("/api/jobs/{job_id}/result")
    def job_result(job_id: str, request: LocalRequest):
        j = manager.get(job_id)
        if j is None:
            raise HTTPException(404, "job not found")
        if j["status"] != "done":
            raise HTTPException(409, "Результат задачи ещё не готов")
        if j["kind"] == "analyze":
            meta = j.get("result") or {}
            mid, sid = meta.get("match_id", ""), meta.get("steamid", "")
            if request.headers.get("accept") == OVERVIEW_STREAM:
                revision = manager.report_revision(job_id)
                result = store.get(mid, sid, revision=revision) if revision else None
                if not result or result.get("match_id") != mid or result.get("steamid") != sid:
                    raise HTTPException(409, "Сохранённый отчёт изменился. Открой его заново из истории.")
                if (result.get("timeline") or {}).get("unavailable") == "telemetry_sidecar":
                    raise HTTPException(409, "Телеметрия повреждена или недоступна. Повтори анализ демки.")
                report = coach_evidence.desktop_report(result)
                first = _overview_line(report, job_id)
                headers = {**report_headers(mid, sid, revision), "Vary": "Accept"}
                if first:
                    return _OverviewResponse(_report_stream(first, report), media_type=OVERVIEW_STREAM, headers=headers)
                return JSONResponse({"result": report}, headers=headers)
            saved = store.get(mid, sid, with_revision=True)
            if saved is None:
                raise HTTPException(500, "Сохранённый результат анализа не найден в локальном хранилище")
            result, revision = saved
            return JSONResponse({"result": coach_evidence.desktop_report(result)},
                                headers=report_headers(mid, sid, revision))
        return {"result": j["result"]}

    @app.post("/api/jobs/{job_id}/cancel")
    def cancel_job(job_id: str):
        if manager.get(job_id) is None:
            raise HTTPException(404, "job not found")
        return {"ok": manager.cancel(job_id)}

    @app.post("/api/jobs/{job_id}/retry")
    def retry_job(job_id: str):
        try:
            return {"job_id": manager.retry(job_id).id}
        except KeyError:
            raise HTTPException(404, "job not found")
        except JobBusy as e:
            return JSONResponse(status_code=409, content={"detail": str(e), "active_job_id": e.active_id})
        except (OSError, RuntimeError) as e:
            raise HTTPException(503, "Не удалось запустить обработку. Проверьте ресурсы компьютера и повторите.") from e
        except ValueError as e:
            raise HTTPException(409, str(e))

    @app.get("/api/development/{steamid}")
    def player_development(steamid: str):
        return store.development(steamid)

    @app.post("/api/development/{steamid}/complete/{task_id}")
    def complete_practice(steamid: str, task_id: str, snapshot: str | None = None, verify_only: bool = False):
        if not store.complete_practice(steamid, task_id, snapshot, verify_only):
            raise HTTPException(409, "Эпизоды не подтверждены или отчёт изменился. Обнови план и проверь исходный DEM.")
        return {"completed": not verify_only, "verified": True}

    @app.get("/api/development/{steamid}/proof/{match_id}")
    def development_proof(steamid: str, match_id: str, revision: str, kind: str, round_number: int, tick: int):
        report = store.development_proof(steamid, match_id, revision, kind, round_number, tick)
        if not report:
            raise HTTPException(409, "Эпизод изменился или телеметрия повреждена. Обнови выборку и проверь DEM.")
        return JSONResponse(coach_evidence.desktop_report(report))

    changed_report = "Отчёт изменился. Обновите историю."

    def expected_revision(request):
        tag = request.headers.get("If-Match")
        if tag is None:
            return None
        if not re.fullmatch(r'"[a-f0-9]{64}"', tag):
            raise HTTPException(412, changed_report)
        return tag[1:-1]

    @app.get("/api/analyses")
    def analyses():
        rows = store.list_analyses()
        for row in rows:
            try:
                row["source_available"] = bool(row["source_path"] and Path(row["source_path"]).is_file())
            except (OSError, ValueError):
                row["source_available"] = False
        return JSONResponse(rows, headers={"Cache-Control": "private, no-store"})

    @app.get("/api/analyses/{match_id}/{steamid}")
    def get_analysis(match_id: str, steamid: str, request: LocalRequest):
        report_id = request.headers.get("X-VOD-Report-Context")
        replay_id = request.headers.get("X-VOD-Replay-Context")
        if report_id is not None or replay_id is not None:
            with context_lock:
                kind, report = view_contexts.get(report_id, (None, None))
                other, replay = view_contexts.get(replay_id, (None, None))
            state = "stale"
            if kind == "report" and report[:2] == (match_id, steamid) and (replay_id is None or other == "replay"):
                if replay is None:
                    state = store.check_viewer_context(report, None)
                else:
                    binding, stamp = replay
                    # Veto removal/replacement during scene loading. Positive
                    # evidence comes only from the verified response and Store.
                    path = replay_cache_path(binding[0]).with_suffix(".bound.pb")
                    try:
                        if replay_cache.replay_size(path) and source_stamp(path) == stamp:
                            state = store.check_viewer_context(report, binding)
                    except (OSError, ValueError):
                        pass
            return JSONResponse({"context": state}, headers={"Cache-Control": "private, no-store"})

        expected = expected_revision(request)
        saved = store.get(match_id, steamid, revision=expected, with_revision=True)
        if not saved and expected is not None:
            raise HTTPException(412, changed_report)
        if not saved:
            raise HTTPException(404, "not found")
        r, revision = saved
        headers = report_headers(match_id, steamid, revision)
        headers["ETag"] = f'"{revision}"'
        return JSONResponse(coach_evidence.desktop_report(r), headers=headers)

    @app.post("/api/analyses/{match_id}/{steamid}/tactics")
    def refresh_tactics(match_id: str, steamid: str, cache_key: str):
        from .analyzers.tactics import tactical_episodes
        from .analyzers.trade_line import trade_lines

        snapshot = store.tactical_snapshot(match_id, steamid)
        if not snapshot:
            raise HTTPException(404, "Отчёт выбранного игрока не найден в истории.")
        original, report = snapshot
        if report.get("match_id") != match_id or report.get("steamid") != steamid:
            raise HTTPException(409, "Идентификаторы отчёта не совпадают.")
        frames = report.get("map_snapshots") or []
        if not (report.get("rounds") and report.get("tick_rate") and "kills" in report
                and isinstance(report.get("smoke_effects"), list)
                and any(f.get("steamid") == steamid and f.get("eye") and f.get("view_recorded") for f in frames)):
            raise HTTPException(422, "В отчёте недостаточно телеметрии. Повторно импортируйте исходную DEM.")
        req = Map3DReq(map_name=report["map_name"])
        def verify_export():
            state = prepare_3d_map(req, status_only=True)
            if state.get("status") != "ready" or state.get("cache_key") != cache_key:
                raise HTTPException(409, "Экспорт карты изменился или не готов. Обновите тактику ещё раз.")
        verify_export()
        episodes = tactical_episodes(report)
        lines = trade_lines(episodes)
        if any(line.get("export") not in (None, cache_key) for line in lines):
            raise HTTPException(409, "Изменился экспорт карты. Повторите обновление.")
        verify_export()
        if not store.commit_tactics(match_id, steamid, original, episodes, cache_key):
            raise HTTPException(409, "Отчёт изменился. Откройте его заново из истории.")
        return {"tactical_episodes": episodes, "tactical_map_key": cache_key, "tactical_episodes_version": 2}

    @app.delete("/api/analyses/{match_id}/{steamid}")
    def del_analysis(match_id: str, steamid: str, request: LocalRequest):
        if not store.delete(match_id, steamid, revision=expected_revision(request)):
            raise HTTPException(412, changed_report)
        return {"ok": True}

    @app.get("/api/recurring/{steamid}")
    def recurring(steamid: str):
        return recurring_patterns(store, steamid)

    @app.get("/api/plan/{steamid}")
    def plan(steamid: str, role: str = "rifler"):
        return build_plan(recurring_patterns(store, steamid), role)

    @app.get("/api/ollama/models")
    def ollama_models():
        # Never let an arbitrary HTTP request turn this localhost API into an SSRF proxy.
        configured_url = settings.get().get("ollama_url") or "http://127.0.0.1:11434"
        return llm.list_models(configured_url)

    @app.post("/api/explain")
    def explain(req: ExplainReq):
        try:
            cfg = settings.get()
            payload = {"finding": report_only(req.finding), "provider": cfg.get("ai_provider", "deepseek"), "model": _configured_ai_model(cfg, "finding"), "ollama_url": cfg.get("ollama_url", "http://127.0.0.1:11434")}
            payload["geometry_guidance"] = llm.GEOMETRY_GUIDANCE
            result, cached = ai_cache.get_or_compute("finding", payload, lambda: llm.explain(payload["finding"], url=payload["ollama_url"], model=payload["model"], api_key=_configured_ai_key(cfg), provider=payload["provider"]))
            result["cache_hit"] = cached
            return result
        except (RuntimeError, OSError, ValueError, TypeError, TimeoutError) as e:
            raise HTTPException(503, f"Облачный AI недоступен: {e}")

    @app.post("/api/explain-moment")
    def explain_moment(req: ExplainReq):
        try:
            cfg = settings.get()
            f = req.finding
            facts = ""
            if f.get("match_id"):
                sid = str(f.get("steamid", ""))
                saved = store.get(str(f["match_id"]), sid)
                if not saved or coach_evidence.partial(saved):
                    raise HTTPException(409, "Нет полного отчёта игрока. Проверь исходный DEM.")
                if not coach_evidence.matches_moment(saved, f):
                    raise HTTPException(409, "Эпизод не подтверждён. Открой актуальный отчёт из истории.")
                round_only = f.get("scope") == "round"
                facts = coach_evidence.duel_review(saved, f["round"], None if round_only else f["metrics"]["tick"])
                if round_only:
                    return {"local": True, "cache_hit": False, "text": facts}
            payload = {"finding": report_only(f), "provider": cfg.get("ai_provider", "deepseek"), "model": _configured_ai_model(cfg), "ollama_url": cfg.get("ollama_url", "http://127.0.0.1:11434")}
            payload["geometry_guidance"] = llm.GEOMETRY_GUIDANCE
            payload["prompt_revision"] = "moment-2"

            def compute_moment():
                return llm.explain_moment(payload["finding"], url=payload["ollama_url"],
                                          model=payload["model"], api_key=_configured_ai_key(cfg),
                                          provider=payload["provider"])

            try:
                result, cached = ai_cache.get_or_compute("moment", payload, compute_moment)
            except (RuntimeError, OSError, ValueError, TypeError, TimeoutError):
                if not f.get("match_id"):
                    raise
                return {"local": True, "cache_hit": False, "text": facts + "\nAI недоступен или ответ не проверен. "
                        "Показан локальный разбор по событиям DEM."}
            result = {**result, "facts": facts, "cache_hit": cached}
            result["context_sources"] = []
            return result
        except (RuntimeError, OSError, ValueError, TypeError, TimeoutError):
            raise HTTPException(503, "AI недоступен. Проверь события в Replay.") from None

    @app.post("/api/explain-demo")
    def explain_demo(req: DemoExplainReq, request: LocalRequest):
        bound = None

        def check_current():
            # A slow provider (or another request filling the cache) can outlive the report.
            if bound and store.check_viewer_context(bound, None) == "stale":
                raise HTTPException(409, changed_report)

        def checked(result):
            check_current()
            return result

        try:
            source = req.analysis
            structured = source.get("structured_review") is True
            cfg = settings.get()
            from .models import Role
            if structured:
                mid, sid = str(source.get("match_id", "")), str(source.get("steamid", ""))
                handle = request.headers.get("X-VOD-Report-Context")
                if handle is not None:
                    with context_lock:
                        kind, bound = view_contexts.get(handle, (None, None))
                    if kind != "report" or bound[:2] != (mid, sid):
                        raise HTTPException(409, changed_report)
                saved = store.get(mid, sid, revision=bound[2] if bound else None)
                if bound and not saved:
                    raise HTTPException(409, changed_report)
                if not saved:
                    raise HTTPException(404, "Открой сохранённый отчёт игрока.")
                for field in ("match_id", "steamid", "analysis_version", "personal_stats", "kills"):
                    if field in source and source[field] != saved.get(field):
                        raise HTTPException(409, "Отчёт устарел. Открой его заново из истории.")
                source = {**saved, "structured_review": True,
                          "question": str(source.get("question", ""))[:400],
                          "round_roles": source.get("round_roles", {}),
                          "weapon_roles": source.get("weapon_roles", {}),
                          "round_observations": coach_evidence.round_evidence(saved)}
            assignments = source.get("round_roles", {})
            valid_rounds = {str(r["round"]) for r in source.get("rounds", []) if isinstance(r, dict) and "round" in r}
            valid_roles = {role.value for role in Role if role != Role.AUTO}
            if not isinstance(assignments, dict) or any(
                n not in valid_rounds or not isinstance(role, str) or role not in valid_roles
                for n, role in assignments.items()
            ):
                raise HTTPException(422, "Проверь номера раундов и роли")
            weapon_roles = source.get("weapon_roles", {})
            if not isinstance(weapon_roles, dict) or any(
                n not in valid_rounds or role not in ("awper", "rifler") for n, role in weapon_roles.items()
            ):
                raise HTTPException(422, "Проверь оружейные роли раундов")
            if structured and (coach_evidence.partial(source) or not coach_evidence.events(source)):
                return checked(coach_evidence.fallback(source, "Недостаточно телеметрии. Проверь исходный DEM."))
            analysis_payload = report_only(source)
            provider = cfg.get("ai_provider", "deepseek")
            model = _configured_ai_model(cfg)
            url = cfg.get("ollama_url", "http://127.0.0.1:11434")
            prepared = llm.prepare_demo(analysis_payload, model)
            identity = _demo_ai_cache_identity(analysis_payload, provider, model, prepared,
                                               url if provider == "ollama" else None)

            if bound and identity is not None:
                identity["saved_revision"] = bound[2]

            def compute():
                check_current()
                key = _configured_ai_key(cfg)
                if provider != "ollama" and not key:
                    raise RuntimeError("Нет ключа")
                return llm.run_demo(prepared, url, model, key, provider)

            if identity is None:
                result, cached = compute(), False
            else:
                result, cached = ai_cache.get_or_compute("demo", identity, compute)
            if structured:
                cards = coach_evidence.round_reviews(saved)
                result = {**result, "round_reviews": cards, "facts": coach_evidence.duel_review(saved, cards=cards)}
            return checked({**result, "cache_hit": cached})
        except llm.InvalidReview as exc:
            return checked(coach_evidence.fallback(source, str(exc)))
        except (RuntimeError, OSError, ValueError, TypeError, TimeoutError):
            if structured:
                return checked(coach_evidence.fallback(source, "AI недоступен или ответ не прошёл проверку."))
            raise HTTPException(503, "Полный разбор демки не выполнен.")

    export_gate = threading.Lock()
    export_status = {}

    @app.get("/api/export/progress")
    def export_progress():
        return dict(export_status)

    @app.post("/api/export")
    def export(req: BundleReq):
        if not export_gate.acquire(False):
            raise HTTPException(409, "Экспорт уже выполняется.")

        def progress(done, total, size):
            export_status.update(done=done,total=total,bytes=size)

        try:
            return {"exported": export_bundle(store, req.path, req.steamid, progress=progress,
                                              allow_cards=captain_owner)}
        except (ValueError, OSError, TypeError) as e:
            raise HTTPException(400, str(e)) from e
        finally:
            export_status.clear()
            export_gate.release()

    import_lock = threading.Lock()
    import_status = {}
    cancel_import = threading.Event()

    @app.get("/api/import/recovery")
    def import_recovery():
        from .transfer_recovery import inspect_transfers

        items = inspect_transfers(store)
        return {"items": items, "parent": str(store.telemetry_dir.parent) if items else ""}

    @app.get("/api/import/progress")
    def import_progress():
        with import_lock:
            return dict(import_status)

    @app.post("/api/import/cancel")
    def request_import_cancel(operation: str):
        with import_lock:
            if import_status.get("operation") != operation or import_status.get("phase") == "Завершение":
                raise HTTPException(409, "Импорт уже завершён или завершается.")
            cancel_import.set()
            return {"requested": True}

    @app.post("/api/import")
    def imp(req: BundleReq, operation: uuid.UUID | None = None):
        with import_lock:
            if import_status:
                raise HTTPException(409, "Импорт уже выполняется.")
            cancel_import.clear()
            import_status.update(operation=(operation or uuid.uuid4()).hex, phase="Проверка", done=0, bytes=0, total=0)

        def progress(phase, done, size, total):
            with import_lock:
                import_status.update(phase=phase, done=done, bytes=size, total=total)

        try:
            warnings = {}
            count = import_bundle(store, req.path, req.steamid, progress=progress,
                                  cancelled=cancel_import.is_set, warnings=warnings, allow_cards=captain_owner)
            return {"imported": count, **({"unverified": warnings} if warnings else {})}
        except ImportBusy as e:
            raise HTTPException(409, str(e)) from e
        except (ValueError, OSError, TypeError) as e:
            raise HTTPException(400, str(e)) from e
        finally:
            with import_lock:
                import_status.clear()

    return app
