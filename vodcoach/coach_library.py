"""Coach media knowledge pipeline.

Ingests authorized YouTube URLs and local MP4 files, extracts audio/transcripts
using optional local tools, stores timestamped knowledge chunks, and retrieves
grounded references for the AI coach. It does not fine-tune any model.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
import sqlite3
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

log = logging.getLogger("vodcoach.coach_library")
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "www.youtube-nocookie.com"}
VIDEO_SUFFIXES = {".mp4", ".m4v", ".mov", ".mkv", ".webm"}
MAX_MEDIA_BYTES = 8 * 1024**3
MAX_TRANSCRIPT_CHARS = 2_000_000
MAX_ACTIVE_INGEST_JOBS = 1
MAX_RETAINED_INGEST_JOBS = 100


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str, separators=(",", ":"))


def _clean_text(value: str) -> str:
    value = re.sub(r"\s+", " ", str(value or "")).strip()
    return value[:MAX_TRANSCRIPT_CHARS]


def validate_youtube_url(url: str) -> str:
    parsed = urlparse((url or "").strip())
    if parsed.scheme != "https" or (parsed.hostname or "").lower() not in YOUTUBE_HOSTS:
        raise ValueError("Разрешены только HTTPS-ссылки youtube.com и youtu.be.")
    if parsed.username or parsed.password or not parsed.path:
        raise ValueError("Некорректная ссылка YouTube.")
    return parsed.geturl()


def chunk_transcript(text: str, *, source_id: str, title: str, source_url: str,
                     transcript: list[dict] | None = None, chunk_chars: int = 1800) -> list[dict]:
    """Split transcript on sentence boundaries while preserving source time ranges."""
    text = _clean_text(text)
    if not text:
        return []
    segments = transcript or [{"start": 0.0, "end": 0.0, "text": text}]
    chunks: list[dict] = []
    current: list[dict] = []
    size = 0
    def flush():
        if not current:
            return
        body = " ".join(x["text"] for x in current).strip()
        if body:
            chunks.append({
                "chunk_id": hashlib.sha256((source_id + str(len(chunks)) + body).encode()).hexdigest()[:24],
                "source_id": source_id, "title": title, "source_url": source_url,
                "start_seconds": round(float(current[0].get("start", 0)), 2),
                "end_seconds": round(float(current[-1].get("end", current[-1].get("start", 0))), 2),
                "text": body,
            })
        current.clear()
    for segment in segments:
        body = _clean_text(segment.get("text", ""))
        if not body:
            continue
        if current and size + len(body) > chunk_chars:
            flush()
            size = 0
        current.append({"start": segment.get("start", 0), "end": segment.get("end", segment.get("start", 0)), "text": body})
        size += len(body)
    flush()
    return chunks


class CoachLibrary:
    def __init__(self, database: Path, media_dir: Path):
        self.database, self.media_dir = Path(database), Path(media_dir)
        self.media_dir.mkdir(parents=True, exist_ok=True)
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._jobs: dict[str, dict] = {}
        self._shutdown_event = threading.Event()
        self._workers: set[threading.Thread] = set()
        self._processes: set[subprocess.Popen] = set()
        self._init_db()

    def _worker_entry(self, target, args):
        try:
            target(*args)
        finally:
            with self._lock:
                self._workers.discard(threading.current_thread())

    def _start_worker(self, target, args, name: str) -> None:
        if self._shutdown_event.is_set():
            raise RuntimeError("Библиотека завершается; новые задания не принимаются")
        worker = threading.Thread(target=self._worker_entry, args=(target, args), daemon=True, name=name)
        with self._lock:
            if self._shutdown_event.is_set():
                raise RuntimeError("Библиотека завершается; новые задания не принимаются")
            self._workers.add(worker)
        try:
            worker.start()
        except RuntimeError:
            with self._lock:
                self._workers.discard(worker)
            raise

    def _run_process(self, args: list[str], *, timeout: int) -> subprocess.CompletedProcess:
        if self._shutdown_event.is_set():
            raise RuntimeError("Приложение завершает работу; внешний процесс отменён")
        process = subprocess.Popen(
            args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        with self._lock:
            if self._shutdown_event.is_set():
                process.terminate()
            else:
                self._processes.add(process)
        try:
            stdout, stderr = process.communicate(timeout=timeout)
            return subprocess.CompletedProcess(args, process.returncode, stdout, stderr)
        except subprocess.TimeoutExpired as exc:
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
            with self._lock:
                self._processes.discard(process)

    def shutdown(self) -> None:
        self._shutdown_event.set()
        with self._lock:
            processes = list(self._processes)
            workers = list(self._workers)
        for process in processes:
            if process.poll() is None:
                try:
                    process.terminate()
                except OSError:
                    pass
        for process in processes:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            except OSError:
                pass
        for worker in workers:
            if worker is not threading.current_thread():
                worker.join(timeout=5)

    def _connect(self):
        db = sqlite3.connect(self.database, timeout=30)
        db.row_factory = sqlite3.Row
        return db

    def _init_db(self):
        with self._connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS sources(
                source_id TEXT PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL,
                source_url TEXT NOT NULL, local_path TEXT, status TEXT NOT NULL,
                created_at REAL NOT NULL, updated_at REAL NOT NULL,
                transcript_chars INTEGER NOT NULL DEFAULT 0, chunks INTEGER NOT NULL DEFAULT 0,
                error TEXT NOT NULL DEFAULT '')""")
            db.execute("""CREATE TABLE IF NOT EXISTS chunks(
                chunk_id TEXT PRIMARY KEY, source_id TEXT NOT NULL, title TEXT NOT NULL,
                source_url TEXT NOT NULL, start_seconds REAL NOT NULL, end_seconds REAL NOT NULL,
                text TEXT NOT NULL, tags TEXT NOT NULL DEFAULT '[]',
                FOREIGN KEY(source_id) REFERENCES sources(source_id) ON DELETE CASCADE)""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_coach_chunks_source ON chunks(source_id)")
            db.execute("CREATE INDEX IF NOT EXISTS idx_coach_chunks_time ON chunks(start_seconds)")

    def status(self):
        with self._connect() as db:
            sources = [dict(x) for x in db.execute(
                "SELECT source_id,kind,title,source_url,status,created_at,updated_at,transcript_chars,chunks,error FROM sources ORDER BY created_at DESC LIMIT 100")]
            count = db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        with self._lock:
            jobs = [dict(x) for x in self._jobs.values()]
        return {"sources": sources, "source_count": len(sources), "chunks": count, "jobs": jobs,
                "media_dir": str(self.media_dir), "transcription_available": self._transcriber_available()}

    @staticmethod
    def _transcriber_available():
        return bool(shutil.which("ffmpeg")) and __import__("importlib.util").util.find_spec("faster_whisper") is not None

    def add_transcript(self, *, title: str, text: str, source_url: str = "", segments=None, tags=None):
        title = str(title or "Без названия").strip()[:240]
        text = _clean_text(text)
        if len(text) < 30:
            raise ValueError("Транскрипт слишком короткий: добавьте не менее 30 символов.")
        if source_url:
            parsed = urlparse(source_url)
            if parsed.scheme not in ("https", "http"):
                raise ValueError("Источник должен быть HTTP(S)-ссылкой.")
        source_id = hashlib.sha256(text.encode("utf-8")).hexdigest()
        chunks = chunk_transcript(text, source_id=source_id, title=title,
                                  source_url=source_url, transcript=segments)
        now = time.time()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT source_id,status,chunks,transcript_chars FROM sources WHERE source_id=?",
                                  (source_id,)).fetchone()
            if existing:
                return {**dict(existing), "duplicate": True}
            db.execute("INSERT INTO sources(source_id,kind,title,source_url,status,created_at,updated_at,transcript_chars,chunks) VALUES(?,?,?,?,?,?,?,?,?)",
                       (source_id, "transcript", title, source_url, "ready", now, now, len(text), len(chunks)))
            db.executemany("INSERT INTO chunks(chunk_id,source_id,title,source_url,start_seconds,end_seconds,text,tags) VALUES(?,?,?,?,?,?,?,?)",
                           [(c["chunk_id"], source_id, title, source_url, c["start_seconds"], c["end_seconds"], c["text"], _dump(tags or [])) for c in chunks])
        return {"source_id": source_id, "status": "ready", "chunks": len(chunks), "transcript_chars": len(text)}

    def _reserve_job(self, job: dict):
        with self._lock:
            active = sum(item.get("status") in {"queued", "running"} for item in self._jobs.values())
            if active >= MAX_ACTIVE_INGEST_JOBS:
                raise ValueError("Библиотека уже обрабатывает один источник. Дождитесь завершения текущей задачи.")
            self._jobs[job["job_id"]] = job
            overflow = len(self._jobs) - MAX_RETAINED_INGEST_JOBS
            if overflow > 0:
                completed = [key for key, item in self._jobs.items()
                             if item.get("status") not in {"queued", "running"}]
                for key in completed[:overflow]:
                    self._jobs.pop(key, None)

    def add_youtube(self, url: str):
        safe_url = validate_youtube_url(url)
        job_id = uuid.uuid4().hex[:12]
        job = {"job_id": job_id, "kind": "youtube", "status": "queued", "source_url": safe_url,
               "created_at": time.time(), "message": "Ожидает обработки"}
        self._reserve_job(job)
        try:
            self._start_worker(self._process_youtube, (job_id, safe_url), f"coach-youtube-{job_id}")
        except RuntimeError as exc:
            self._set_job(job_id, status="failed", error=str(exc), message="Не удалось запустить обработку")
            raise ValueError("Не удалось запустить обработку YouTube-источника.") from exc
        return dict(job)

    def add_mp4(self, path: str):
        source = Path(path).expanduser().resolve()
        if not source.is_file() or source.suffix.lower() not in VIDEO_SUFFIXES:
            raise ValueError("Укажите существующий видеофайл MP4/MOV/MKV/WebM.")
        if source.stat().st_size > MAX_MEDIA_BYTES:
            raise ValueError("Видео превышает лимит 8 GiB.")
        # Reserve the single heavy ingest slot and copy large files in the worker,
        # so the HTTP request returns immediately instead of blocking on disk I/O.
        target = self.media_dir / (hashlib.sha256(str(source).encode()).hexdigest()[:16] + source.suffix.lower())
        job_id = uuid.uuid4().hex[:12]
        job = {"job_id": job_id, "kind": "video", "status": "queued", "source_path": str(target),
               "created_at": time.time(), "message": "Ожидает обработки"}
        self._reserve_job(job)
        try:
            self._start_worker(self._process_video, (job_id, source, target), f"coach-video-{job_id}")
        except RuntimeError as exc:
            self._set_job(job_id, status="failed", error=str(exc), message="Не удалось запустить обработку")
            raise ValueError("Не удалось запустить обработку видео.") from exc
        return dict(job)

    def _set_job(self, job_id, **patch):
        with self._lock:
            if job_id in self._jobs:
                self._jobs[job_id].update(patch)

    def _process_youtube(self, job_id, url):
        self._set_job(job_id, status="running", message="Получение аудио YouTube")
        try:
            if not shutil.which("yt-dlp"):
                raise RuntimeError("Не найден yt-dlp. Установите: pip install yt-dlp")
            if not shutil.which("ffmpeg"):
                raise RuntimeError("Для аудио YouTube необходим FFmpeg в PATH.")
            output = self.media_dir / (job_id + ".%(ext)s")
            cmd = ["yt-dlp", "--no-playlist", "--max-filesize", str(MAX_MEDIA_BYTES),
                   "--extract-audio", "--audio-format", "wav", "--audio-quality", "5",
                   "--no-warnings", "-o", str(output), url]
            proc = self._run_process(cmd, timeout=3600)
            if proc.returncode:
                raise RuntimeError((proc.stderr or proc.stdout or "yt-dlp failed")[-1200:])
            audio = self.media_dir / (job_id + ".wav")
            self._transcribe_audio(job_id, audio, "YouTube video", url, "youtube")
        except Exception as exc:
            self._set_job(job_id, status="cancelled" if self._shutdown_event.is_set() else "failed", error=str(exc)[:1200], message="Обработка отменена" if self._shutdown_event.is_set() else "Ошибка обработки")
            log.exception("YouTube ingest failed")
        finally:
            for p in self.media_dir.glob(job_id + ".*"):
                try: p.unlink()
                except OSError: pass

    def _process_video(self, job_id, source, video):
        owns_video_copy = source.resolve() != video.resolve()
        try:
            self._set_job(job_id, status="running", message="Копирование видео в локальную библиотеку")
            if owns_video_copy:
                shutil.copy2(source, video)
            self._set_job(job_id, message="Извлечение аудио из видео")
            if not shutil.which("ffmpeg"):
                raise RuntimeError("Для извлечения аудио установите FFmpeg и добавьте его в PATH.")
            audio = self.media_dir / (job_id + ".wav")
            proc = self._run_process(["ffmpeg", "-nostdin", "-y", "-i", str(video), "-vn", "-ac", "1",
                                      "-ar", "16000", "-t", "14400", str(audio)], timeout=3600)
            if proc.returncode:
                raise RuntimeError((proc.stderr or "ffmpeg failed")[-1200:])
            self._transcribe_audio(job_id, audio, source.name, "", "video")
        except Exception as exc:
            self._set_job(job_id, status="failed", error=str(exc)[:1200], message="Ошибка обработки")
            log.exception("Video ingest failed")
        finally:
            if owns_video_copy:
                try: video.unlink()
                except OSError: pass
            try: (self.media_dir / (job_id + ".wav")).unlink()
            except OSError: pass

    def _transcribe_audio(self, job_id, audio, title, url, kind):
        if not audio.is_file():
            raise RuntimeError("Аудиофайл не создан.")
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise RuntimeError("Не установлен faster-whisper. Выполните pip install faster-whisper; модель Whisper загрузится при первом запуске.") from exc
        self._set_job(job_id, message="Распознавание речи (Whisper)")
        model = WhisperModel("small", device="cpu", compute_type="int8")
        segments_iter, info = model.transcribe(str(audio), vad_filter=True, beam_size=3)
        segments = [{"start": s.start, "end": s.end, "text": s.text} for s in segments_iter]
        text = " ".join(s["text"] for s in segments)
        result = self.add_transcript(title=title, text=text, source_url=url, segments=segments,
                                     tags=["captain_method", "cs2", kind])
        with self._connect() as db:
            db.execute("UPDATE sources SET kind=?,local_path=?,updated_at=? WHERE source_id=?",
                       (kind, str(audio), time.time(), result["source_id"]))
        self._set_job(job_id, status="completed", message="Готово", result=result,
                      language=getattr(info, "language", None))

    def search(self, query: str, *, limit: int = 8, map_name: str = "", category: str = ""):
        terms = [x.lower() for x in re.findall(r"[\w-]{3,}", query or "")[:12]]
        limit = max(1, min(int(limit), 20))
        with self._connect() as db:
            rows = [dict(x) for x in db.execute("SELECT c.*,s.created_at,s.updated_at,s.status FROM chunks c JOIN sources s ON s.source_id=c.source_id ORDER BY c.rowid DESC")]
        scored = []
        for row in rows:
            text = row["text"].lower()
            score = sum(1 for term in terms if term in text)
            if map_name and map_name.lower() in text: score += 2
            if category and category.lower() in text: score += 2
            if score:
                row["score"] = score
                row["timestamp"] = row["start_seconds"]
                scored.append(row)
        scored.sort(key=lambda x: (x["score"], x.get("updated_at", 0)), reverse=True)
        return scored[:limit]

    def context_for_analysis(self, analysis: dict, limit: int = 6):
        map_name = str(analysis.get("map_name") or analysis.get("map") or "")
        query_parts = [map_name, " ".join(str(x.get("title", "")) + " " + str(x.get("summary", ""))
                     for x in (analysis.get("findings") or [])[:8])]
        query_parts.extend(["позиционирование", "контроль карты", "тайминг", "utility", "командная игра"])
        found = self.search(" ".join(query_parts), limit=limit, map_name=map_name)
        return [{"source_title": x["title"], "source_url": x["source_url"],
                 "timestamp_seconds": x["timestamp"], "end_seconds": x["end_seconds"],
                 "text": x["text"], "relevance": x["score"],
                 "note": "Методический источник; применимость проверяй по фактам текущей DEM."} for x in found]

    def delete_source(self, source_id: str):
        with self._connect() as db:
            row = db.execute("SELECT local_path FROM sources WHERE source_id=?", (source_id,)).fetchone()
            if not row: return False
            db.execute("DELETE FROM chunks WHERE source_id=?", (source_id,))
            db.execute("DELETE FROM sources WHERE source_id=?", (source_id,))
        if row["local_path"]:
            try: Path(row["local_path"]).unlink()
            except OSError: pass
        return True
