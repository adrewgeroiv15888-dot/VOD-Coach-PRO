"""Optional local LLM explainer (Ollama, runs on NVIDIA GPU when Ollama is installed with CUDA).
It ONLY rephrases an already computed finding; it never produces findings and is off by default."""
from __future__ import annotations

import json
import shutil
import subprocess
import urllib.request
import urllib.error

DISCLAIMER = "Пересказ локальной языковой модели. Источник истины — факты и доказательства в карточке вывода."


def gpu_info() -> dict:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return {"nvidia_gpu": False, "detail": "nvidia-smi не найден"}
    try:
        out = subprocess.run([exe, "--query-gpu=name,memory.total", "--format=csv,noheader"],
                             capture_output=True, text=True, timeout=5).stdout.strip()
        return {"nvidia_gpu": bool(out), "detail": out}
    except Exception as e:
        return {"nvidia_gpu": False, "detail": str(e)}


def _base_url(url: str) -> str:
    return url.strip().rstrip("/")


def _ollama_error(error: Exception) -> str:
    if isinstance(error, urllib.error.HTTPError):
        try:
            detail = json.loads(error.read().decode("utf-8")).get("error")
        except Exception:
            detail = None
        return f"Ollama вернул HTTP {error.code}" + (f": {detail}" if detail else "")
    if isinstance(error, urllib.error.URLError):
        return f"Не удалось подключиться к Ollama ({error.reason}). Проверьте, что Ollama запущен и URL верный."
    if isinstance(error, TimeoutError):
        return "Ollama не ответил вовремя. Проверьте, загружена ли модель и хватает ли памяти."
    return f"{type(error).__name__}: {error}"


def list_models(url: str = "http://127.0.0.1:11434") -> dict:
    """Return installed Ollama model tags, with actionable connection errors."""
    req = urllib.request.Request(_base_url(url) + "/api/tags")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            data = json.loads(r.read().decode("utf-8"))
        models = data.get("models", [])
        names = [m.get("name") or m.get("model") for m in models if m.get("name") or m.get("model")]
        return {"available": True, "models": names, "error": None}
    except Exception as e:
        return {"available": False, "models": [], "error": _ollama_error(e)}


def ollama_available(url: str = "http://127.0.0.1:11434") -> bool:
    return list_models(url)["available"]


def explain(finding: dict, url: str = "http://127.0.0.1:11434", model: str = "qwen2.5:7b-instruct") -> dict:
    required = ("title", "level", "summary", "metrics", "alternatives")
    missing = [k for k in required if k not in finding]
    if missing:
        raise ValueError("В карточке анализа отсутствуют поля: " + ", ".join(missing))
    facts = {k: finding[k] for k in required}
    facts["evidence"] = [e.get("text", "") for e in finding.get("evidence", [])[:8]]
    for key in ("round", "tick", "position_context"):
        if key in finding:
            facts[key] = finding[key]
    prompt = ("Ты тренер по CS2. Перескажи вывод простым языком в 3-5 предложениях. "
              "Используй ТОЛЬКО данные ниже, не добавляй новых фактов, цифр и причин. "
              "Не называй гипотезу фактом. Позиции и расстояния описывают только геометрию снапшота, "
              "они не доказывают видимость, прострел или возможность размена. "
              "Если снапшот отсутствует или данных мало, прямо скажи, что причину смерти установить нельзя.\\n\\n" +
              json.dumps(facts, ensure_ascii=False))
    payload = {"model": model.strip(), "prompt": prompt, "stream": False}
    req = urllib.request.Request(_base_url(url) + "/api/generate", method="POST",
                                 headers={"Content-Type": "application/json"},
                                 data=json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            data = json.loads(r.read().decode("utf-8"))
        text = (data.get("response") or "").strip()
        if not text:
            raise RuntimeError("Ollama ответил пустым текстом. Проверьте модель и повторите запрос.")
    except Exception as e:
        raise RuntimeError(_ollama_error(e)) from e
    return {"text": text, "model": model, "disclaimer": DISCLAIMER}
