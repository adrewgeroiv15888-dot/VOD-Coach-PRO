"""Optional local LLM explainer (Ollama, runs on NVIDIA GPU when Ollama is installed with CUDA).
It ONLY rephrases an already computed finding; it never produces findings and is off by default."""
from __future__ import annotations

from .analyzers.coaching import tactical_principles_for_context, tactical_scenarios_for_death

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
    tactical_context = tactical_principles_for_context(
        map_name=finding.get("map_name"),
        side=finding.get("side"),
        time_in_round=finding.get("time_in_round"),
        teammates_alive=finding.get("teammates_alive"),
        enemies_alive=finding.get("enemies_alive"),
    )
    if tactical_context:
        facts["conditional_cs2_tactical_principles"] = tactical_context
    tactical_scenarios = tactical_scenarios_for_death(finding)
    if tactical_scenarios:
        facts["situation_specific_tactical_scenarios"] = tactical_scenarios

    pc = finding.get("position_context")
    if isinstance(pc, dict):
        facts["position"] = {
            "nearby_teammate_distance_m": _friendly_distance(pc.get("nearest_teammate_distance")),
            "nearby_opponent_distance_m": _friendly_distance(pc.get("nearest_enemy_distance")),
            "killer_distance_m": _friendly_distance(pc.get("killer_distance")),
            "nearby_teammates": [
                {"name": p.get("name"), "distance_m": _friendly_distance(p.get("distance"))}
                for p in pc.get("teammates_nearby", [])[:3]
            ],
            "health": pc.get("health"),
            "active_weapon": pc.get("active_weapon"),
            "snapshot_age_seconds": pc.get("snapshot_age_seconds"),
            "opponents_in_sample": pc.get("enemies_nearby"),
            "killer_position_sampled": pc.get("killer_position_sampled"),
        }
        facts["position_note"] = (
            "Расстояния примерные, по прямой между записанными позициями. "
            "Они не доказывают, что игроки видели друг друга или могли стрелять друг по другу."
        )

    coaching = finding.get("coaching_context")
    if isinstance(coaching, dict):
        facts["death_review"] = coaching
    system = (
        "Ты аналитик и тренер по Counter-Strike 2. Твоя задача — разобрать КАЧЕСТВО РЕШЕНИЯ до смерти, "
        "а не объяснить смерть задним числом. Пиши по-русски, коротко, понятно и предметно. "
        "Никогда не считай самостоятельный пик ошибкой сам по себе. Соло-пик может быть правильным, "
        "если он нужен для раннего контроля участка, получения информации, проверки тайминга, ловли ротации, "
        "создания давления или использования преимущества по гранатам/позиции. Также не считай отсутствие "
        "размена доказательством плохого решения. Размен — только один из факторов и упоминается лишь если "
        "факты действительно показывают, что союзник мог поддержать этот конкретный контакт. "
        "Не советуй автоматически «держаться ближе», «ждать тиммейта», «не пикать» или «сменить угол». "
        "Сначала выясни вероятную задачу эпизода и оцени альтернативы: продолжить пик, занять/удержать зону, "
        "отойти, сменить тайминг, использовать гранату, сыграть вместе или сознательно принять риск. "
        "Не выдумывай цель игрока: если она не видна из данных, назови несколько правдоподобных вариантов "
        "и скажи, чего не хватает для вердикта. "
        "Структура ответа: 1) Контекст и подтверждённые факты. 2) Оценка решения: оправдано, спорно или "
        "недостаточно данных — объясни почему. 3) Что можно было сделать иначе именно здесь (не обязательно "
        "изменять исходный план). 4) Один конкретный вывод на похожую ситуацию. "
        "Если пик был тактически оправдан, прямо скажи это, даже если игрок умер; не выдумывай ошибку ради совета. "
        "Учитывай, что зритель демки видит больше, чем игрок в момент раунда. Не придумывай видимость, прострелы, "
        "намерения, гранаты, бомбу, экономику или коммуникацию, если этих данных нет. "
        "Расстояния по прямой не доказывают линию видимости или возможность размена. Статус размена — только "
        "результат после смерти, не оценка решения до неё. Отличай факты от гипотез и не называй гипотезу ошибкой. "
        "Используй условные тактические принципы из контекста как идеи для проверки, а не как доказательство, "
        "что ситуация точно произошла. Для CT учитывай перераспределение контроля после пустой проверки зоны, "
        "ценность блокирующих дымов/молотовых при малом времени и сохранение маршрутов ротации. Для T в равных "
        "ситуациях оцени синхронный контакт на одной стороне и не трать utility автоматически до выхода: "
        "сначала проверь, нужна ли граната для безопасного входа. Учитывай исключения, позиции, C4, экономику, "
        "количество игроков и оставшиеся гранаты. На Anubis не путай Water, B Main, Mid и подходы к сайтам; "
        "если координаты/названия зон не определены парсером, не утверждай, что игрок контролировал конкретную зону. "
        "Не используй технические поля, HU, тики, SteamID и сырые названия оружия."
    )
    prompt = (
        "Разбери один эпизод смерти. Не подгоняй его под универсальный совет. "
        "Смотри на цель действия, тайминг, контроль карты, информацию, позицию, оружие, возможную поддержку "
        "и пользу для команды. Если доступных фактов недостаточно, честно оставь вердикт неопределённым. "
        "Используй только входные данные ниже.\n\n"
        + " Используй ТОЛЬКО входные данные из этой карточки и не додумывай отсутствующие факты.\n\n"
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
