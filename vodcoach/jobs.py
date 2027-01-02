"""Job manager: one analysis at a time, run in a SEPARATE PROCESS so the UI never freezes, a running parse can be
cancelled for real (process terminated), a native crash cannot take the app down, and memory is returned to the OS.
The database is written only by the parent process after a job finished, so a cancelled/crashed job cannot corrupt it.

mode="thread" exists for tests / injected loaders only; it cannot interrupt a running parse (cancel is applied afterwards)."""
from __future__ import annotations

import atexit
import errno
import hashlib
import importlib
import inspect
import logging
import multiprocessing
import os
import queue
import re
import shutil
import subprocess
import threading
import time
import traceback
import uuid
from pathlib import Path

import psutil

from . import cache as match_cache
from .demo_files import (
    DemoSizeLimitError,
    check_input,
    check_json,
    read_job_json,
    require_disk,
    source_stamp,
    write_job_json,
)
from .engine import ANALYSIS_VERSION, analyze
from .models import Role
from .perf import PeakMemory
from .store import _valid_field

log = logging.getLogger("vodcoach.jobs")
STAGE_TOTAL = 4
DEFAULT_MAX_SECONDS = 1800
HISTORY = 20


class JobBusy(Exception):
    def __init__(self, active_id: str):
        super().__init__(f"Уже выполняется другая обработка (job {active_id})")
        self.active_id = active_id


def resolve(spec: str):
    module, func = spec.split(":")
    return getattr(importlib.import_module(module), func)


def describe_error(e: BaseException) -> str:
    if isinstance(e, OSError) and e.errno == errno.ENOSPC:
        return "Недостаточно места на диске. Освободите место и повторите."
    if isinstance(e, MemoryError):
        return "Недостаточно памяти для обработки этой демки. Закройте другие программы и повторите."
    if isinstance(e, FileNotFoundError):
        return f"Файл не найден: {e}"
    if isinstance(e, ValueError):
        return str(e)
    return str(e) if type(e).__name__ == "DemoParseError" else f"{type(e).__name__}: {e}"


def _call_loader(loader, path, workdir, progress):
    params = inspect.signature(loader).parameters
    kw = {}
    if "workdir" in params:
        kw["workdir"] = workdir
    if "progress" in params:
        kw["progress"] = progress
    return loader(path, **kw)


def run_job_payload(kind: str, spec: dict, loader, cache_dir, workdir, progress, *, origin=None):
    """Shared by the worker process and thread mode. progress(stage_text, stage_index)."""
    t0 = time.perf_counter()
    perf: dict = {}
    progress("Проверка кэша разобранных демок", 1)
    match, hit = None, False
    if cache_dir is not None:
        match = match_cache.load(cache_dir, spec["path"], origin=origin)
        hit = match is not None
    if match is None:
        progress("Парсинг демки", 2)
        match = _call_loader(loader, spec["path"], workdir, lambda s: progress(s, 2))
        if origin is not None:
            origin["source"] = getattr(match, "_analysis_source", None)
        if cache_dir is not None:
            try:
                progress("Сохранение кэша разбора", 2)
                match_cache.save(cache_dir, spec["path"], match, workdir=workdir, origin=origin)
            except DemoSizeLimitError:
                raise
            except (ValueError, TypeError) as e:  # optional cache encoding
                log.warning("Не удалось сохранить кэш: %s", e)
    if origin is not None:
        origin["mid"] = match.match_id
    if hit:   # the stored timings belong to the ORIGINAL parse, not to this run: keep them separate
        perf["parse_perf_from_cache"] = match.perf or {}
        perf["rows"], perf["file_mb"] = (match.perf or {}).get("rows"), (match.perf or {}).get("file_mb")
    else:
        perf.update(match.perf or {})
    perf["cache_hit"] = hit
    if kind == "scan":
        progress("Список игроков", 3)
        result = {"match_id": match.match_id, "map": match.map_name, "rounds": len(match.rounds),
                  "warnings": match.warnings, "kills_raw": match.raw_kill_count,
                  "players": [{"steamid": k, "name": v["name"], "team": v["team"]} for k, v in match.players.items()]}
    else:
        require_disk(workdir)
        progress("Анализ", 3)
        t = time.perf_counter()
        result = analyze(match, spec["steamid"], Role(spec.get("role", "auto")), bool(spec.get("team"))).to_dict()
        perf["analyze_s"] = round(time.perf_counter() - t, 3)
    progress("Подготовка результата", 4)
    perf["worker_s"] = round(time.perf_counter() - t0, 3)
    return result, perf


def _stop_if_orphaned(parent):
    parent.join()
    # The dispatcher died. A spawned worker cannot commit a report on its own.
    try:
        from .go_parser import shutdown_parser_processes
        shutdown_parser_processes()
    finally:
        os._exit(1)


def worker_main(q, kind, spec, loader_spec, workdir, cache_dir):
    """Entry point of the worker process (module-level so it can be spawned on Windows)."""
    try:
        parent = multiprocessing.parent_process()
        if parent is not None:
            threading.Thread(target=_stop_if_orphaned, args=(parent,), daemon=True).start()
        loader = resolve(loader_spec)
        # Private process message only. Never place provenance in result/perf.
        origin = {"stamp": source_stamp(spec["path"])} if loader_spec == "vodcoach.parser:load_demo" else None
        result, perf = run_job_payload(kind, spec, loader, Path(cache_dir) if cache_dir else None, Path(workdir),
                                       lambda name, idx: q.put(("stage", name, idx)), origin=origin)
        if kind == "analyze":
            # On a cache hit these are already JSON-native values. Validate
            # the current job's frames before forwarding their encoding.
            frames = result.get("map_snapshots")
            track = bool(perf["cache_hit"] and frames and _valid_field("map_snapshots", frames))
            result_path = Path(workdir) / "analysis-result.json"
            digest = hashlib.sha256() if origin is not None else None
            span = write_job_json(result_path, result, track_snapshots=track, digest=digest)
            if origin is not None and span is None:
                origin["ipc"] = digest.digest()
            q.put(("done_file", span, perf, origin))
        else:
            q.put(("done", result, perf, origin))
    except BaseException as e:  # noqa: BLE001 - everything must be reported to the parent
        q.put(("error", describe_error(e), traceback.format_exc()))


class Job:
    def __init__(self, kind: str, spec: dict):
        self.id = spec.pop("_reserved_id", None) or uuid.uuid4().hex
        if not re.fullmatch(r"[a-f0-9]{32}", self.id):
            raise ValueError("Invalid job ID")
        self.kind, self.spec = kind, spec
        self.status = "running"          # running | cancelling | done | error | cancelled
        self.stage, self.stage_idx = "Запуск", 0
        self.t0, self.t_end = time.monotonic(), None
        self.error = None
        self.result = None
        self.report_revision = None
        self.perf: dict = {}
        self.cancel_requested = False
        self.finishing = False

    def public(self) -> dict:
        elapsed = (self.t_end or time.monotonic()) - self.t0
        return {"job_id": self.id, "kind": self.kind, "status": self.status, "stage": self.stage,
                "stage_index": self.stage_idx, "stage_total": STAGE_TOTAL, "elapsed_s": round(elapsed, 1),
                "error": self.error, "result": self.result if self.status == "done" else None, "perf": self.perf,
                "can_cancel": self.status == "running" and not self.finishing, "can_retry": self.status in ("error", "cancelled"),
                "path": self.spec.get("path")}


class JobManager:
    def __init__(self, store, dirs: dict, *, mode: str = "process", loader=None,
                 loader_spec: str = "vodcoach.parser:load_demo", max_seconds: float = DEFAULT_MAX_SECONDS,
                 use_cache: bool = True, on_analysis_saved=None, on_finished=None):
        self.store, self.dirs, self.mode = store, dirs, mode
        self.loader, self.loader_spec, self.max_seconds = loader, loader_spec, max_seconds
        self.on_analysis_saved = on_analysis_saved
        self.on_finished = on_finished
        self.cache_dir = (Path(dirs["data"]) / "cache") if use_cache else None
        self.jobs: dict[str, Job] = {}
        self.active: str | None = None
        self._lock = threading.Lock()
        self._ctx = multiprocessing.get_context("spawn")
        self.tmp_root = Path(dirs["home"]) / "tmp"       # per-job work dirs live in the app's own folder
        self.tmp_root.mkdir(parents=True, exist_ok=True)
        self.purge_stale_workdirs()
        atexit.register(self.shutdown)

    def purge_stale_workdirs(self) -> int:
        """Remove work dirs left by a process that died (crash, kill, power loss). Dirs of live processes are kept."""
        n = 0
        for d in self.tmp_root.glob("job_*"):
            m = re.fullmatch(r"job_(\d{1,9})_[0-9a-f]{8}", d.name)
            if m and not d.is_symlink() and not psutil.pid_exists(int(m.group(1))):
                shutil.rmtree(d, ignore_errors=True); n += 1
        if n:
            log.warning("Удалено %d осиротевших рабочих папок задач", n)
        return n

    def shutdown(self, timeout: float = 10.0) -> None:
        """Stop the active job (terminates its worker process) and clean up. Idempotent; called on exit."""
        j = self.jobs.get(self.active) if self.active else None
        if j and j.status == "running":
            self.cancel(j.id)
        t = time.time()
        while j and j.status in ("running", "cancelling") and time.time() - t < timeout:
            time.sleep(0.1)

    # ---- public API
    def submit(self, kind: str, spec: dict) -> Job:
        if kind not in ("scan", "analyze"):
            raise ValueError(f"Неизвестный тип задачи: {kind}")
        if not spec.get("path"):
            raise ValueError("Не указан путь к демке")
        if kind == "analyze" and not spec.get("steamid"):
            raise ValueError("Не выбран игрок (steamid)")
        with self._lock:
            if self.active and self.jobs[self.active].status in ("running", "cancelling"):
                raise JobBusy(self.active)
            job = Job(kind, dict(spec))
            self.jobs[job.id] = job
            self.active = job.id
            for old in [j for j in self.jobs if j != job.id and self.jobs[j].status not in ("running", "cancelling")][:-HISTORY]:
                self.jobs.pop(old, None)
        log.info("Задача %s (%s) запущена: %s [режим %s]", job.id[:8], kind, spec.get("path"), self.mode)
        try:
            threading.Thread(target=self._execute, args=(job,), daemon=True, name=f"job-{job.id[:8]}").start()
        except (RuntimeError, OSError):
            with self._lock:
                self.jobs.pop(job.id, None)
                if self.active == job.id:
                    self.active = None
            raise
        return job

    def get(self, job_id: str) -> dict | None:
        j = self.jobs.get(job_id)
        return j.public() if j else None

    def report_revision(self, job_id: str) -> str | None:
        job = self.jobs.get(job_id)
        return job.report_revision if job and job.status == "done" else None

    def active_job(self) -> dict | None:
        j = self.jobs.get(self.active) if self.active else None
        return j.public() if j and j.status in ("running", "cancelling") else None

    def cancel(self, job_id: str) -> bool:
        with self._lock:
            j = self.jobs.get(job_id)
            if not j or j.status != "running" or j.finishing:
                return False
            j.cancel_requested = True
            j.status = "cancelling"
            j.stage = "Отмена…"
        log.info("Задача %s: запрошена отмена", job_id[:8])
        return True

    def retry(self, job_id: str) -> Job:
        j = self.jobs.get(job_id)
        if not j:
            raise KeyError(job_id)
        if j.status not in ("error", "cancelled"):
            raise ValueError("Повторить можно только неудачную или отменённую задачу")
        return self.submit(j.kind, j.spec)

    # ---- execution
    def _execute(self, job: Job) -> None:
        try:
            self._run(job)
        except Exception as exc:  # noqa: BLE001 - including setup and cleanup failures
            self._finish(job, ("error", describe_error(exc), traceback.format_exc()), None)

    def _run(self, job: Job) -> None:
        if job.cancel_requested:
            self._finish(job, ("cancelled",), None)
            return
        source = Path(job.spec["path"]).expanduser()
        # Injected desktop test loaders may supply an in-memory demo.
        size = 0
        if self.mode == "process" or source.exists():
            if not source.is_file():
                raise FileNotFoundError(str(source))
            size = check_input(source)
        require_disk(self.tmp_root, size)
        require_disk(Path(self.dirs["data"]))

        if job.kind == "analyze":
            require_disk(self.store.telemetry_dir)
        workdir = self.tmp_root / f"job_{os.getpid()}_{job.id[:8]}"
        sampler = PeakMemory(os.getpid() if self.mode == "thread" else None)
        workdir.mkdir(mode=0o700)
        terminal = ("error", "Внутренняя ошибка менеджера задач", "")
        proc = q = None
        try:
            if self.mode == "thread":
                sampler.start()
                terminal = self._run_thread(job, workdir)
            else:
                q = self._ctx.Queue()
                proc = self._ctx.Process(target=worker_main, name="vodcoach-worker", daemon=True,
                                         args=(q, job.kind, job.spec, self.loader_spec, str(workdir),
                                               str(self.cache_dir) if self.cache_dir else None))
                proc.start()
                sampler = PeakMemory(proc.pid).start()
                terminal = self._supervise(job, proc, q, workdir)
                if terminal[0] == "done_file":
                    proc.join(timeout=5)  # release the worker's result object before parent deserialization
                    path = workdir / "analysis-result.json"
                    span = terminal[1]
                    origin = terminal[3]
                    if origin is not None and span is None:
                        digest = hashlib.sha256()
                        result = read_job_json(path, digest=digest)
                        if digest.digest() != origin["ipc"]:
                            raise ValueError("Повреждён временный результат анализа.")
                    else:
                        result = read_job_json(path, snapshots=span) if span else read_job_json(path)
                    if result["steamid"] != job.spec["steamid"] or result["analysis_version"] != ANALYSIS_VERSION:
                        raise ValueError("Результат не соответствует игроку или версии анализа.")
                    terminal = ("done", result, terminal[2], origin)
        except BaseException as e:  # noqa: BLE001
            terminal = ("error", describe_error(e), traceback.format_exc())
        finally:
            if proc is not None and proc.pid is not None:
                try:
                    self._kill(proc)
                except (OSError, psutil.Error):
                    log.exception("Ошибка завершения дочернего процесса")
                    terminal = ("error", "Проверьте, завершился ли процесс обработки, перед повтором.", "")
            if q is not None:
                try:
                    q.close(); q.join_thread()
                except (OSError, ValueError) as exc:
                    log.debug("Не удалось закрыть очередь фонового процесса: %s", exc)
            peak = sampler.stop() if sampler._thread.is_alive() or sampler.peak_bytes else None
            shutil.rmtree(workdir, ignore_errors=True)
        self._finish(job, terminal, peak)

    def _run_thread(self, job: Job, workdir: Path):
        def progress(name, idx):
            job.stage, job.stage_idx = name, idx
        try:
            result, perf = run_job_payload(job.kind, job.spec, self.loader, self.cache_dir, workdir, progress)
        except Exception as e:  # noqa: BLE001
            return ("error", describe_error(e), traceback.format_exc())
        return ("cancelled",) if job.cancel_requested else ("done", result, perf)

    def _supervise(self, job: Job, proc, q, workdir):
        deadline = job.t0 + self.max_seconds

        def handle(msg):
            if msg[0] == "stage":
                if job.status == "running":
                    job.stage, job.stage_idx = msg[1], msg[2]
                return None
            return msg

        while True:
            if job.cancel_requested:
                return ("cancelled",)
            require_disk(workdir)
            replay = workdir / "replay.json"
            if replay.exists():
                check_json(replay)
            if time.monotonic() > deadline:
                return ("timeout",)
            try:
                msg = q.get(timeout=0.2)
            except queue.Empty:
                msg = None
            if msg is not None:
                terminal = handle(msg)
                if terminal is not None:
                    return ("cancelled",) if job.cancel_requested else terminal
                continue
            if not proc.is_alive():
                try:  # the worker may have exited right after queueing its last message
                    while True:
                        terminal = handle(q.get(timeout=0.5))
                        if terminal is not None:
                            return terminal
                except queue.Empty:
                    return ("crashed", proc.exitcode)

    @staticmethod
    def _kill(proc) -> None:
        if proc.is_alive():
            # The worker may have spawned demoparser/ffmpeg/other native tools.
            # Terminating only the Python worker can orphan those child processes.
            if os.name == "nt":
                try:
                    subprocess.run(
                        ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                        capture_output=True, text=True, timeout=5, check=False,
                    )
                except (OSError, subprocess.TimeoutExpired):
                    pass
            else:
                try:
                    parent = psutil.Process(proc.pid)
                    children = parent.children(recursive=True)
                    for child in children:
                        try:
                            child.terminate()
                        except psutil.Error:
                            pass
                    _gone, alive = psutil.wait_procs(children, timeout=3)
                    for child in alive:
                        try:
                            child.kill()
                        except psutil.Error:
                            pass
                except (ImportError, OSError, psutil.Error):
                    pass
            if proc.is_alive():
                proc.terminate()
            proc.join(5)
            if proc.is_alive():
                proc.kill()
                proc.join(5)
        else:
            proc.join(1)

    def _finish(self, job: Job, terminal, peak) -> None:
        # Cancellation and the irreversible save have one linearization point.
        with self._lock:
            if job.finishing:
                return
            job.finishing = True
            if job.cancel_requested:
                terminal = ("cancelled",)
        kind = terminal[0]
        worker_perf = terminal[2] if kind == "done" else {}
        job.perf = {**worker_perf, "total_s": round(time.monotonic() - job.t0, 2), "peak_rss_mb": peak}
        status, error = "error", None
        if kind == "done":
            result = terminal[1]
            origin = terminal[3] if len(terminal) > 3 else None
            try:
                if origin and origin["mid"] != result["match_id"]:
                    raise ValueError("Результат не соответствует матчу.")
                if origin and job.kind == "scan":
                    self.store.record_scan(origin, job.spec["path"])
                if job.kind == "analyze":
                    result["perf"] = job.perf
                    job.stage, job.stage_idx = "Сохранение результата", 4
                    save_started = time.monotonic()
                    require_disk(self.store.telemetry_dir)
                    if origin:
                        job.report_revision = self.store.save_analysis(result, job.spec["path"], origin)
                    else:
                        job.report_revision = self.store.save(result, job.spec["path"])
                    job.perf["store_save_s"] = round(time.monotonic() - save_started, 3)
                    # The compressed telemetry sidecar is authoritative. Do not retain
                    # hundreds of thousands of map snapshots in each completed Job.
                    job.result = {"match_id": result["match_id"], "steamid": result["steamid"], "stored": True}
                    if self.on_analysis_saved:
                        def learn_in_background(path=job.spec["path"]):
                            try:
                                cached_match = match_cache.load(self.cache_dir, path) if self.cache_dir is not None else None
                                learned = self.on_analysis_saved(path, match=cached_match)
                                log.info("Pro Knowledge auto-learning: %s", learned)
                            except Exception:
                                log.exception("Pro Knowledge не смог обучиться на демке %s", path)
                        try:
                            threading.Thread(target=learn_in_background, daemon=True,
                                             name=f"pro-knowledge-learn-{job.id[:8]}").start()
                        except (RuntimeError, OSError):
                            log.exception("Отчёт сохранён, но фоновое обучение не запущено")
                if job.kind != "analyze":
                    job.result = result
                status = "done"
            except Exception as e:
                log.exception("Задача %s: не удалось сохранить результат", job.id[:8])
                error = f"Анализ выполнен, но результат не сохранён в базу: {e}"
        elif kind == "cancelled":
            status = "cancelled"
        elif kind == "timeout":
            error = f"Обработка превысила лимит {int(self.max_seconds)} с и была остановлена"
        elif kind == "crashed":
            error = (f"Процесс разбора аварийно завершился (код {terminal[1]}). Возможные причины: повреждённая демка "
                     "или нехватка памяти.")
        else:
            error = terminal[1]
            if terminal[2]:
                log.error("Задача %s: %s\n%s", job.id[:8], error, terminal[2])
        job.error = error
        job.stage = {"done": "Готово", "cancelled": "Отменено"}.get(status, "Ошибка")
        job.t_end = time.monotonic()
        if self.on_finished:
            try:
                # The worker may finish without a client ever polling it.
                state = job.public()
                state.update(status=status, can_cancel=False, can_retry=status in ("error", "cancelled"),
                             result=job.result if status == "done" else None)
                self.on_finished(state)
            except Exception:
                log.exception("Failed to persist terminal state of job %s", job.id[:8])
        job.status = status  # published last: a "done" job is already saved
        log.info("Задача %s завершена: %s, %s", job.id[:8], status, job.perf)
