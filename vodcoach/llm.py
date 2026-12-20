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


def _friendly_distance(value):
    if value is None:
        return None
    # CS world coordinates are Hammer units; one unit is approximately one inch.
    return round(float(value) * 0.0254, 1)


def explain(finding: dict, url: str = "http://127.0.0.1:11434", model: str = "qwen2.5:7b-instruct") -> dict:
    required = ("title", "level", "summary", "metrics", "alternatives")
    missing = [k for k in required if k not in finding]
    if missing:
        raise ValueError("В карточке анализа отсутствуют поля: " + ", ".join(missing))

    facts = {k: finding[k] for k in required}
    facts["evidence"] = [e.get("text", "") for e in finding.get("evidence", [])[:8]]
    if finding.get("round") is not None:
        facts["round"] = finding["round"]

    pc = finding.get("position_context")
    if isinstance(pc, dict):
        facts["position"] = {
            "nearby_teammate_distance_m": _friendly_distance(pc.get("nearest_teammate_distance")),
            "nearby_opponent_distance_m": _friendly_distance(pc.get("nearest_enemy_distance")),
            "killer_distance_m": _friendly_distance(pc.get("killer_distance")),
            "health": pc.get("health"),
            "active_weapon": pc.get("active_weapon"),
            "snapshot_age_seconds": pc.get("snapshot_age_seconds"),
            "opponents_in_sample": pc.get("enemies_nearby"),
        }
        facts["position_note"] = (
            "Distances are approximate straight-line distances between recorded player positions. "
            "Они не доказывают, что игроки видели друг друга или могли стрелять друг по другу."
        )

    system = (
        "Ты спокойный персональный тренер по Counter-Strike 2. Объясняй так, чтобы понял новичок, "
        "который не знает профессиональный сленг и технические термины. Пиши по-русски, короткими "
        "абзацами и простыми словами. Не используй HU, тики, SteamID, сырые названия полей и кодовые "
        "названия оружия. Вместо этого говори «примерно 8 метров», «в этом раунде», «две Beretta» и т.п. "
        "Структура ответа: 1) Что произошло. 2) Что это значит для игрока. 3) Что конкретно попробовать "
        "в следующем раунде. Не повторяй одно и то же и не превращай каждый ответ в общую рекомендацию "
        "посмотреть VOD. Не используй фразы «проверь VOD» или «надо проверить видео» как универсальную "
        "отписку. Если данных действительно недостаточно, точно назови недостающий факт и объясни, "
        "какой вывод из-за этого нельзя сделать. Не придумывай причины, видимость, прострелы, намерения "
        "игроков или события, которых нет во входных данных. Расстояние — это только примерная дистанция "
        "между точками, а не доказательство видимости или возможности размена. Отличай измеренный факт "
        "от предположения. Не называй гипотезу доказанной ошибкой."
    )
    prompt = (
        "Объясни этот игровой эпизод простым языком. Используй ТОЛЬКО факты ниже. Дай один конкретный и выполнимый совет, "
        "если данные позволяют. Не перечисляй технические детали, которые не помогают игроку.\n\n"
        + json.dumps(facts, ensure_ascii=False)
    )
    payload = {"model": model.strip(), "system": system, "prompt": prompt,
               "stream": False, "options": {"temperature": 0.2}}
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
    return {"text": text, "model": model, "disclaimer": "Объяснение ИИ по данным демки. Если данных не хватает, это отдельно указано."}
