from __future__ import annotations

import logging
import base64
import re
import os
import sys
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel

from . import __version__, llm, parser
from .jobs import JobBusy, JobManager
from .perf import machine_info
from .paths import ensure_dirs, is_portable
from .report import save_report
from .settings import Settings
from .recurring import recurring_patterns
from .store import Store
from .sync import export_bundle, import_bundle
from .training import build_plan
from .pro_knowledge import ProKnowledge
from .shared_knowledge import SharedKnowledge
from .shared_knowledge_api import register_routes as register_shared_knowledge_routes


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
    path: str


class ReportReq(BaseModel):
    match_id: str
    steamid: str


class FolderReq(BaseModel):
    name: str


class ProImportReq(BaseModel):
    folder: str | None = None


class ProSearchReq(BaseModel):
    context: dict
    limit: int = 5


log = logging.getLogger('vodcoach.server')
DEMO_SUFFIXES = (".dem", ".dem.gz", ".dem.bz2", ".dem.zst", ".dem.zstd")


def _drives() -> list:
    if sys.platform != "win32":
        return []
    if hasattr(os, "listdrives"):
        return list(os.listdrives())
    import string
    return [f"{c}:\\" for c in string.ascii_uppercase if os.path.exists(f"{c}:\\")]


def create_app(store: Store | None = None, loader=None, *, loader_spec: str | None = None,
               max_job_seconds: float | None = None) -> FastAPI:
    app = FastAPI(title="VOD Coach PRO", version=__version__)
    dirs = ensure_dirs()
    settings = Settings(dirs["home"] / "settings.json")
    store = store or Store()
    kw = {"max_seconds": max_job_seconds} if max_job_seconds else {}
    pro_knowledge = ProKnowledge(dirs["data"] / "pro_knowledge.sqlite3", dirs["data"] / "pro_demos")
    if loader is not None:      # injected loader (tests/dev): thread mode, cannot be interrupted mid-parse
        manager = JobManager(store, dirs, mode="thread", loader=loader,
                             on_analysis_saved=pro_knowledge.learn_file, **kw)
    else:                       # production: separate worker process
        manager = JobManager(store, dirs, mode="process",
                             loader_spec=loader_spec or "vodcoach.parser:load_demo",
                             on_analysis_saved=pro_knowledge.learn_file, **kw)
    app.state.jobs = manager
    app.state.pro_knowledge = pro_knowledge
    shared_knowledge = SharedKnowledge(dirs["data"] / "shared_knowledge.sqlite3")
    app.state.shared_knowledge = shared_knowledge
    register_shared_knowledge_routes(app, shared_knowledge)

    def attach_shared_examples(payload: dict) -> dict:
        enriched = dict(payload)
        cfg = settings.get()
        if cfg.get("shared_knowledge_auto_sync", True):
            shared_knowledge.sync_if_due(cfg.get("shared_knowledge_url"))
        map_name = enriched.get("map_name") or enriched.get("map")
        context = {"map": map_name}
        if enriched.get("teammates_alive") is not None and enriched.get("enemies_alive") is not None:
            context["alive_diff"] = int(enriched["teammates_alive"]) - int(enriched["enemies_alive"])
        found = shared_knowledge.search(context, 4)
        enriched["shared_reference_cases"] = [
            {"source": row["source"], "map": row["episode"].get("map"),
             "alive": row["episode"].get("alive"), "kills": row["episode"].get("kills"),
             "grenades": row["episode"].get("grenades"),
             "evidence_note": "Исторический пример из общей базы; не доказательство для текущего эпизода."}
            for row in found["matches"] if row["similarity"] > 0
        ][:3]
        return enriched

    @app.exception_handler(Exception)
    async def unhandled(request, exc):
        log.exception("Необработанная ошибка в %s", request.url.path)
        return JSONResponse(status_code=500, content={"detail": f"Внутренняя ошибка: {type(exc).__name__}: {exc}. Журнал: {dirs['logs'] / 'vodcoach.log'}"})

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
    def map_radar(map_name: str):
        """Return the official Awpy radar and its world-coordinate transform for the selected CS2 map."""
        if not re.fullmatch(r"[a-z0-9_]{2,48}", map_name):
            raise HTTPException(400, "Некорректное имя карты")
        try:
            from awpy import data as awpy_data
            radar = awpy_data.radar_path(map_name)
            meta = awpy_data.map_data().get(map_name)
            if not radar or not radar.exists() or not meta:
                raise HTTPException(404, f"Радар для карты {map_name} не найден")
            encoded = base64.b64encode(radar.read_bytes()).decode("ascii")
            return {"map": map_name, "image": "data:image/png;base64," + encoded,
                    "transform": {k: meta.get(k) for k in ("pos_x", "pos_y", "scale", "rotate", "zoom")}}
        except HTTPException:
            raise
        except Exception as e:
            log.warning("Не удалось загрузить радар карты %s: %s", map_name, e)
            raise HTTPException(503, "Не удалось получить радар карты. Проверьте подключение к интернету; после загрузки он будет доступен из кэша.") from e

    def public_settings():
        data = settings.get()
        data["ai_key_configured"] = bool(data.pop("ai_api_key", ""))
        return data

    @app.get("/api/settings")
    def get_settings():
        return public_settings()

    @app.put("/api/settings")
    def put_settings(patch: dict):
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
            os.startfile(path)  # noqa: S606 - fixed whitelist of app folders
        return {"path": str(path)}

    @app.get("/pro-knowledge.js")
    def pro_knowledge_script():
        path = web_dir() / "pro_knowledge.js"
        if not path.exists():
            raise HTTPException(404, "Pro Knowledge UI не найдена")
        return FileResponse(path, media_type="application/javascript")

    @app.get("/", response_class=HTMLResponse)
    def index():
        html = (web_dir() / "index.html").read_text(encoding="utf-8")
        marker = "</body>"
        script = '<script src="/pro-knowledge.js" defer></script>'
        if marker in html and script not in html:
            html = html.replace(marker, script + marker)
        return HTMLResponse(html)

    @app.get("/api/pro-knowledge")
    def pro_knowledge_status():
        return pro_knowledge.status()

    @app.post("/api/pro-knowledge/import")
    def pro_knowledge_import(req: ProImportReq):
        try:
            return pro_knowledge.start_import(req.folder)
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
        return {"version": __version__, "gpu": llm.gpu_info(), "ai_configured": bool(settings.get().get("ai_api_key")), "db": store.path,
                "home": str(dirs["home"]), "log": str(dirs["logs"] / "vodcoach.log"), "portable": is_portable(), "machine": machine_info(), "active_job": manager.active_job()}

    def submit(kind: str, spec: dict):
        try:
            return {"job_id": manager.submit(kind, spec).id}
        except JobBusy as e:
            return JSONResponse(status_code=409, content={"detail": str(e), "active_job_id": e.active_id})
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
        return j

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
        except ValueError as e:
            raise HTTPException(409, str(e))

    @app.get("/api/analyses")
    def analyses():
        return store.list_analyses()

    @app.get("/api/analyses/{match_id}/{steamid}")
    def get_analysis(match_id: str, steamid: str):
        r = store.get(match_id, steamid)
        if not r:
            raise HTTPException(404, "not found")
        return r

    @app.delete("/api/analyses/{match_id}/{steamid}")
    def del_analysis(match_id: str, steamid: str):
        store.delete(match_id, steamid)
        return {"ok": True}

    @app.get("/api/recurring/{steamid}")
    def recurring(steamid: str):
        return recurring_patterns(store, steamid)

    @app.get("/api/plan/{steamid}")
    def plan(steamid: str, role: str = "rifler"):
        return build_plan(recurring_patterns(store, steamid), role)

    @app.get("/api/ollama/models")
    def ollama_models(url: str = "http://127.0.0.1:11434"):
        return llm.list_models(url)

    @app.post("/api/explain")
    def explain(req: ExplainReq):
        try:
            cfg = settings.get()
            return llm.explain(attach_shared_examples(req.finding), url=cfg.get("ollama_url", "http://127.0.0.1:11434"), model=cfg.get("ai_model", "qwen2.5:7b-instruct"), api_key=cfg.get("ai_api_key", ""), provider=cfg.get("ai_provider", "groq"))
        except Exception as e:
            raise HTTPException(503, f"Облачный AI недоступен: {e}")

    @app.post("/api/explain-moment")
    def explain_moment(req: ExplainReq):
        try:
            cfg = settings.get()
            return llm.explain_moment(attach_shared_examples(req.finding), url=cfg.get("ollama_url", "http://127.0.0.1:11434"), model=cfg.get("ai_model", "qwen2.5:7b-instruct"), api_key=cfg.get("ai_api_key", ""), provider=cfg.get("ai_provider", "groq"))
        except Exception as e:
            raise HTTPException(503, f"Разбор лучшего момента не выполнен: {e}")

    @app.post("/api/explain-demo")
    def explain_demo(req: DemoExplainReq):
        try:
            cfg = settings.get()
            return llm.explain_demo(attach_shared_examples(req.analysis), url=cfg.get("ollama_url", "http://127.0.0.1:11434"), model=cfg.get("ai_model", "qwen2.5:7b-instruct"), api_key=cfg.get("ai_api_key", ""), provider=cfg.get("ai_provider", "groq"))
        except Exception as e:
            raise HTTPException(503, f"Полный разбор демки не выполнен: {e}")

    @app.post("/api/export")
    def export(req: PathReq):
        return {"exported": export_bundle(store, req.path)}

    @app.post("/api/import")
    def imp(req: PathReq):
        try:
            return {"imported": import_bundle(store, req.path)}
        except (ValueError, OSError) as e:
            raise HTTPException(400, str(e))

    return app
