"""Optional local LLM explainer (Ollama, runs on NVIDIA GPU when Ollama is installed with CUDA).
It ONLY rephrases an already computed finding; it never produces findings and is off by default."""
from __future__ import annotations

import json
import shutil
import subprocess
import urllib.request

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


def ollama_available(url: str = "http://127.0.0.1:11434") -> bool:
    try:
        urllib.request.urlopen(url + "/api/tags", timeout=2)
        return True
    except Exception:
        return False


def explain(finding: dict, url: str = "http://127.0.0.1:11434", model: str = "qwen2.5:7b-instruct") -> dict:
    facts = {k: finding[k] for k in ("title", "level", "summary", "metrics", "alternatives")}
    facts["evidence"] = [e["text"] for e in finding["evidence"][:8]]
    prompt = ("Ты тренер по CS2. Перескажи вывод простым языком в 3-5 предложениях. "
              "Используй ТОЛЬКО данные ниже, не добавляй новых фактов, цифр и причин. "
              "Не называй гипотезу фактом.\n\n" + json.dumps(facts, ensure_ascii=False))
    req = urllib.request.Request(url + "/api/generate", method="POST", headers={"Content-Type": "application/json"},
                                 data=json.dumps({"model": model, "prompt": prompt, "stream": False}).encode())
    with urllib.request.urlopen(req, timeout=120) as r:
        text = json.loads(r.read())["response"]
    return {"text": text.strip(), "model": model, "disclaimer": DISCLAIMER}
