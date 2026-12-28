"""Optional cloud AI coach.
It explains structured parsed demo data on demand; deterministic analysis works without network access."""
from __future__ import annotations

import json
import shutil
import subprocess
import urllib.error
import urllib.request
from contextvars import ContextVar

from .analyzers.coaching import (
    tactical_principles_for_context,
    tactical_scenarios_for_death,
)
from .coach_evidence import CHECKS, selection, summary
from .reasoning_policy import choose_effort

GEOMETRY_GUIDANCE = (
    " through_smoke или thrusmoke=true — отметка DEM о фраге через дым. "
    "Форма, плотность и видимость в дыму неизвестны. Отсутствие облака в модели не опровергает событие. "
    "При неполной реконструкции не утверждай видимость или ошибку. Для факта укажи источник, "
    "раунд, тик Replay и участника по имени или роли. Не путай тик снимка с тиком фрага."
    " Луч между глазами игроков на снимке не описывает траекторию пули. "
    "Пересечение со статической поверхностью не доказывает невозможность попадания, "
    "а отсутствие пересечения не доказывает видимость. Не называй отсутствие размена ошибкой "
    "по одному снимку. Без точной координаты попадания указывай только известную область тела."
)
DISCLAIMER = "Облачный AI объясняет только переданные факты демки. Источник истины — данные и доказательства в карточке вывода."

usage_data = ContextVar("usage_data")


def _cloud_text(payload: dict, api_key: str, model: str, timeout: int, provider: str = "openai", ollama_url: str = "http://127.0.0.1:11434") -> str:
    """Call selected cloud provider; API keys stay on the local app server."""
    key = (api_key or "").strip()
    provider = (provider or "openai").strip().lower()
    if provider != "ollama" and not key:
        raise RuntimeError("Добавьте API-ключ выбранного AI-провайдера в Настройки.")
    system, user_prompt = payload.get("system", ""), payload.get("prompt", "")
    if provider == "ollama":
        model_id = (model or "qwen2.5:7b-instruct").strip()
        url = _base_url(ollama_url) + "/api/chat"
        body = {"model": model_id, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user_prompt}], "stream": False, "options": dict(payload.get("options") or {})}
        headers = {"Content-Type": "application/json"}
    elif provider == "google":
        model_id = (model or "gemini-3.8-flash").strip()
        if not model_id.startswith("models/"): model_id = "models/" + model_id
        url = "https://generativelanguage.googleapis.com/v1beta/" + model_id + ":generateContent"
        generation = dict(payload.get("generationConfig") or {})
        generation.setdefault("temperature", 0.2)
        body = {"systemInstruction":{"parts":[{"text":system}]},"contents":[{"role":"user","parts":[{"text":user_prompt}]}],"generationConfig":generation}
        headers = {"Content-Type":"application/json","x-goog-api-key":key}
    elif provider == "deepseek":
        model_id = (model or "deepseek-flash").strip()
        url = "https://api.deepseek.com/chat/completions"
        body = {"model": model_id, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user_prompt}], "temperature": float((payload.get("options") or {}).get("temperature", 0.2)), "max_tokens": int(payload.get("max_output_tokens", 3072)), "reasoning_effort": payload.get("reasoning_effort", "low"), "stream": False}
        if provider == "deepseek":
            body["thinking"] = payload.get("thinking", {"type": "disabled"})
        headers = {"Content-Type": "application/json", "Authorization": "Bearer " + key}
    elif provider == "openai":
        # Use the current Responses API and keep the coaching rubric separate
        # from the user-provided evidence.
        model_id = (model or "gpt-6.2-sol").strip()
        url = "https://api.openai.com/v1/responses"
        body = {"model": model_id, "instructions": system, "input": user_prompt,
                "reasoning": {"effort": payload.get("reasoning_effort", "low")}, "max_output_tokens": int(payload.get("max_output_tokens", 3072))}
        headers = {"Content-Type": "application/json", "Authorization": "Bearer " + key}
    else:
        raise RuntimeError("Неизвестный AI-провайдер. Выберите DeepSeek, OpenAI или Ollama.")
    req = urllib.request.Request(url, method="POST", headers=headers, data=json.dumps(body,ensure_ascii=False).encode("utf-8"))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response: data = json.loads(response.read().decode("utf-8"))
        usage_data.set(data.get("usage") or {})
        if provider == "ollama":
            answer = ((data.get("message") or {}).get("content") or "").strip()
            if not answer: raise RuntimeError("Ollama вернул пустой ответ. Проверьте модель и её загрузку.")
            return answer
        if provider == "google":
            candidates = data.get("candidates") or []
            parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
            answer = "\n".join(p.get("text","") for p in parts if isinstance(p.get("text"),str)).strip()
            if not answer: raise RuntimeError("Google Gemini не вернул текст ответа.")
            return answer
        if provider == "deepseek":
            choices = data.get("choices") or []
            choice = choices[0] if choices and isinstance(choices[0], dict) else {}
            message = choice.get("message") if isinstance(choice.get("message"), dict) else {}
            answer = message.get("content", "")
            if isinstance(answer, list):
                answer = " ".join(
                    str(part.get("text") or "") for part in answer
                    if isinstance(part, dict) and isinstance(part.get("text"), str)
                )
            if isinstance(answer, str) and answer.strip():
                return answer.strip()
            finish = str(choice.get("finish_reason") or "unknown")
            refusal = str(message.get("refusal") or "").strip()
            usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
            completion_tokens = usage.get("completion_tokens")
            prompt_tokens = usage.get("prompt_tokens")
            if finish == "length":
                detail = f"DeepSeek исчерпал max_tokens={body.get('max_tokens')} до выдачи итогового текста"
            elif finish == "content_filter":
                detail = "DeepSeek отфильтровал ответ (finish_reason=content_filter)"
            elif finish == "insufficient_system_resource":
                detail = "DeepSeek прервал генерацию из-за нехватки ресурсов на стороне сервиса"
            elif finish == "aborted":
                detail = "DeepSeek прервал генерацию"
            elif finish == "tool_calls":
                detail = "DeepSeek вернул вызов инструмента вместо текста"
            else:
                detail = f"DeepSeek вернул пустой content (finish_reason={finish})"
            if refusal:
                detail += f"; refusal: {refusal[:240]}"
            if prompt_tokens is not None or completion_tokens is not None:
                detail += f"; tokens: prompt={prompt_tokens}, completion={completion_tokens}"
            raise RuntimeError(detail)
        answer = data.get("output_text", "")
        if not answer:
            chunks = []
            for item in data.get("output") or []:
                if item.get("type") != "message":
                    continue
                for part in item.get("content") or []:
                    if part.get("type") == "output_text" and isinstance(part.get("text"), str):
                        chunks.append(part["text"])
            answer = "\n".join(chunks)
        if not isinstance(answer, str) or not answer.strip():
            raise RuntimeError("OpenAI не вернул текст ответа.")
        return answer.strip()
    except urllib.error.HTTPError as error:
        # Provider bodies can echo request data. Only expose the status.
        name = {"google":"Google Gemini","ollama":"Ollama","openai":"OpenAI","deepseek":"DeepSeek"}.get(provider,provider)
        if error.code == 401: raise RuntimeError(f"{name}: API-ключ не принят. Проверьте ключ.") from error
        if error.code == 403: raise RuntimeError(f"{name}: доступ запрещён.") from None
        if error.code == 429: raise RuntimeError(f"{name}: превышен лимит запросов или недоступна квота/баланс.") from None
        raise RuntimeError(f"{name} API (HTTP {error.code})") from None
    except urllib.error.URLError:
        name = {"google":"Google Gemini","ollama":"Ollama","openai":"OpenAI","deepseek":"DeepSeek"}.get(provider,provider)
        raise RuntimeError(f"Нет соединения с {name}") from None

def gpu_info() -> dict:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return {"nvidia_gpu": False, "detail": "nvidia-smi не найден"}
    try:
        out = subprocess.run([exe, "--query-gpu=name,memory.total", "--format=csv,noheader"],
                             capture_output=True, text=True, timeout=5, check=False).stdout.strip()
        return {"nvidia_gpu": bool(out), "detail": out}
    except (OSError, subprocess.SubprocessError) as e:
        return {"nvidia_gpu": False, "detail": str(e)}


def _base_url(url: str) -> str:
    return url.strip().rstrip("/")


def _ollama_error(error: Exception) -> str:
    if isinstance(error, urllib.error.HTTPError):
        try:
            detail = json.loads(error.read().decode("utf-8")).get("error")
        except (ValueError, UnicodeDecodeError, AttributeError):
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
    except (OSError, ValueError, TypeError, TimeoutError) as e:
        return {"available": False, "models": [], "error": _ollama_error(e)}


def ollama_available(url: str = "http://127.0.0.1:11434") -> bool:
    return list_models(url)["available"]


def _friendly_distance(value):
    if value is None:
        return None
    # CS world coordinates are Hammer units; one unit is approximately one inch.
    return round(float(value) * 0.0254, 1)


def explain(finding: dict, url: str = "http://127.0.0.1:11434", model: str = "deepseek-flash", api_key: str = "", provider: str = "deepseek") -> dict:
    required = ("title", "level", "summary", "metrics", "alternatives")
    missing = [k for k in required if k not in finding]
    if missing:
        raise ValueError("В карточке анализа отсутствуют поля: " + ", ".join(missing))

    facts = {k: finding[k] for k in required}
    if finding.get("shared_reference_cases"):
        facts["shared_reference_cases"] = finding["shared_reference_cases"][:3]
    if finding.get("coach_method_references"):
        facts["coach_method_references"] = finding["coach_method_references"][:4]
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
            "killer_distance_m": _friendly_distance(pc.get("killer_distance")),
            "health": pc.get("health"),
            "active_weapon": pc.get("active_weapon"),
            "snapshot_age_seconds": pc.get("snapshot_age_seconds"),
            "opponents_in_sample": pc.get("enemies_nearby"),
            "killer_position_sampled": pc.get("killer_position_sampled"),
        }

    coaching = finding.get("coaching_context")
    if isinstance(coaching, dict):
        clean_coaching = dict(coaching)
        clean_coaching["facts"] = [
            x for x in coaching.get("facts", [])
            if "Ближайший союзник находился примерно" not in str(x)
        ]
        facts["death_review"] = clean_coaching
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
        "Примеры из общей базы — только исторические ориентиры, не доказательство того, что текущая ситуация идентична. Не копируй решения без проверки контекста. "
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
    payload = {"model": model.strip(), "system": system + GEOMETRY_GUIDANCE, "prompt": prompt,
               "stream": False, "reasoning_effort": choose_effort("death", facts), "max_output_tokens": 4096, "options": {"temperature": 0.2}}
    text = _cloud_text(payload, api_key, model, 180, provider, url)
    return {"text": text, "model": model, "disclaimer": "Объяснение ИИ по данным демки. Если данных не хватает, это отдельно указано."}


def explain_moment(finding: dict, url: str = "http://127.0.0.1:11434",
                   model: str = "deepseek-flash", api_key: str = "", provider: str = "deepseek") -> dict:
    """Explain a positive multi-kill sequence without treating outcome as proof of perfect decisions."""
    required = ("title", "level", "summary", "metrics", "alternatives", "evidence")
    missing = [k for k in required if k not in finding]
    if missing:
        raise ValueError("В карточке момента отсутствуют поля: " + ", ".join(missing))
    facts = {k: finding[k] for k in required}
    if finding.get("shared_reference_cases"):
        facts["shared_reference_cases"] = finding["shared_reference_cases"][:3]
    if finding.get("coach_method_references"):
        facts["coach_method_references"] = finding["coach_method_references"][:4]
    for key in ("round", "time_in_round", "side", "map_name", "position_context", "position_samples",
                "grenade_events", "round_kills"):
        if finding.get(key) is not None:
            facts[key] = finding[key]
    system = (
        "Ты аналитик и тренер Counter-Strike 2. Разбери выбранный эпизод. Если это положительный игровой эпизод, объясни, что стоит повторить. Раздели факт, вывод и гипотезу. Дай альтернативу и упражнение. Учитывай роль, численность, экономику, утилиту, возможность размена. События после tick не были известны игроку. Опиши задачу игрока как гипотезу, сильные решения, ошибки и тренировку навыка. Для AWPer разбери позицию, первый контакт, путь отхода, смену позиции после выстрела, гранаты и поддержку. Позиции врагов в DEM не означают, что игрок их знал. Не приписывай выстрел без события. "
        "Объясни не только результат, но и вероятную логику решений: тайминг, использование первого контакта, "
        "смена или удержание позиции, изоляция дуэлей, направление внимания, оружие и доступная поддержка. "
        "Не приписывай игроку намерения, которых нет в данных. Не утверждай, что он видел соперника или слышал "
        "информацию, если это не подтверждено. Позиционные снимки редкие: они показывают только отдельные точки, "
        "не точный маршрут между ними. Серия убийств сама по себе не доказывает оптимальность каждого решения и не означает, что каждое решение было идеальным. "
        "Отделяй подтверждённые факты от вероятной тактической интерпретации. Исторические примеры из общей базы не являются фактами этого раунда. Если данных мало, укажи это. "
        "Структура: 1) Что точно произошло; 2) Какие решения могли создать преимущество и почему; "
        "3) Что можно повторить в похожей ситуации; 4) Какие детали нельзя подтвердить по демке. "
        "Пиши по-русски кратко, предметно, без общих фраз и без SteamID. Исторические примеры общей базы — только ориентир, не доказательство для этого момента."
    )
    prompt = "Разбери этот момент матча, используя только факты ниже. Не додумывай контекст.\n\n" + json.dumps(facts, ensure_ascii=False)
    payload = {"model": model.strip(), "system": system + GEOMETRY_GUIDANCE, "prompt": prompt,
               "stream": False, "reasoning_effort": choose_effort("moment", facts), "max_output_tokens": 3072, "options": {"temperature": 0.15}}
    if finding.get("match_id"):
        payload["system"] = (
            "По проверяемому эпизоду Counter-Strike выбери одно упражнение для игрока. "
            "Верни только код cover (отход), trade (размен), utility (гранаты) или angle (прицел). "
            "Упражнение не означает, что игрок ошибся. " + GEOMETRY_GUIDANCE
        )
        payload["prompt"] = json.dumps(facts, ensure_ascii=False)
        payload["max_output_tokens"] = 128
    answer = _cloud_text(payload, api_key, model, 240, provider, url)
    if finding.get("match_id"):
        if answer.strip() not in CHECKS:
            raise ValueError("Неизвестный код упражнения")
        answer = CHECKS[answer.strip()] + " Видимость и намерения неизвестны."
    return {"text": answer, "model": model,
            "disclaimer": "ИИ объясняет вероятную логику по событиям и редким снимкам позиций. Намерения, видимость и коммуникация не выводятся без подтверждения."}

def explain_demo(analysis: dict, url: str = "http://127.0.0.1:11434",
                 model: str = "deepseek-flash", api_key: str = "", provider: str = "deepseek") -> dict:
    prepared = prepare_demo(analysis, model)
    return run_demo(prepared, url, model, api_key, provider)


def prepare_demo(analysis: dict, model: str):
    """Coach the full match from round timelines, player frames, utility and player-specific patterns."""
    if not isinstance(analysis, dict) or not analysis.get("rounds"):
        raise ValueError("Нет полной временной шкалы раундов для анализа.")

    sid = str(analysis.get("steamid") or "")
    roster = analysis.get("players") or {}
    snapshots = analysis.get("map_snapshots") or []
    by_round = {}
    for row in snapshots:
        if row.get("round") is not None:
            by_round.setdefault(int(row["round"]), []).append(row)

    trajectories = analysis.get("grenade_trajectories") or []
    grenades_by_round = {}
    for grenade in trajectories:
        grenades_by_round.setdefault(int(grenade.get("round") or 0), []).append(grenade)
    items_by_round = {}
    for item in analysis.get("item_events") or []:
        items_by_round.setdefault(int(item.get("round") or 0), []).append(item)
    def group_round_events(name):
        grouped = {}
        for event in analysis.get(name) or []:
            grouped.setdefault(int(event.get("round") or 0), []).append(event)
        return grouped
    shots_by_round = group_round_events("shot_events")
    damages_by_round = group_round_events("damage_events")
    bombs_by_round = group_round_events("bomb_events")
    blinds_by_round = group_round_events("blind_events")
    chat_by_round = group_round_events("chat_events")
    raw_events_by_round = group_round_events("raw_events")
    unassigned_event_rows = [
        {"dataset": dataset, **event}
        for dataset in ("shot_events", "damage_events", "bomb_events", "blind_events", "chat_events", "raw_events")
        for event in (analysis.get(dataset) or [])
        if event.get("round") is None
    ]

    personal = analysis.get("personal_stats") or {}
    def clean_death_review(value):
        if not isinstance(value, dict):
            return value
        cleaned = dict(value)
        improvement = cleaned.get("improvement")
        if isinstance(improvement, dict):
            improvement = dict(improvement)
            improvement["facts"] = [
                fact for fact in improvement.get("facts", [])
                if "Ближайший союзник находился примерно" not in str(fact)
            ]
            cleaned["improvement"] = improvement
        return cleaned

    death_reviews = [clean_death_review(d) for d in (personal.get("death_reviews") or [])]
    findings_by_round = {}
    for finding in analysis.get("findings") or []:
        for evidence in finding.get("evidence") or []:
            if evidence.get("round") is not None:
                findings_by_round.setdefault(int(evidence["round"]), []).append({
                    "title": finding.get("title"), "level": finding.get("level"),
                    "summary": finding.get("summary"), "evidence": evidence.get("text"),
                })

    replay_moments_by_round = {}
    for moment in analysis.get("error_timeline") or []:
        if moment.get("round") is None or moment.get("tick") is None:
            continue
        compact_moment = {key: moment.get(key) for key in (
            "id", "source", "kind", "tick", "title", "summary", "level",
            "confidence", "severity", "is_error", "position", "replay",
        )}
        replay_moments_by_round.setdefault(int(moment["round"]), []).append(compact_moment)

    def compact_player(row):
        return {
            "player": row.get("name") or "Игрок",
            "side": row.get("side"), "x": round(float(row["x"]), 1),
            "y": round(float(row["y"]), 1), "yaw": row.get("yaw"),
            "hp": row.get("health"), "weapon": row.get("active_weapon"),
            "armor": row.get("armor"), "helmet": row.get("has_helmet"),
            "inventory": row.get("inventory"),
            "grenades": {k: row.get(k) for k in (
                "he_grenades", "flashbangs", "smoke_grenades", "fire_grenades", "decoy_grenades"
            ) if row.get(k) is not None},
        }

    rounds = []
    for rd in analysis.get("rounds", []):
        rn = int(rd.get("round") or 0)
        rows = by_round.get(rn, [])
        # Prioritize event-adjacent ticks for spatial context; complete event timelines remain below.
        event_ticks = {int(x["tick"]) for x in (rd.get("kills") or [])
                       if x.get("tick") is not None}
        event_ticks.update(int(g["start_tick"]) for g in grenades_by_round.get(rn, [])
                           if g.get("start_tick") is not None)
        event_ticks.update(int(x["tick"]) for x in items_by_round.get(rn, [])
                           if x.get("tick") is not None)
        available_ticks = sorted({int(x["tick"]) for x in rows if x.get("tick") is not None})
        if len(available_ticks) > 10:
            indexes = sorted({round(i * (len(available_ticks) - 1) / 9) for i in range(10)})
            event_ticks.update(available_ticks[i] for i in indexes)
        else:
            event_ticks.update(available_ticks)
        if available_ticks and event_ticks:
            # Demo events often fall between periodic position samples. Attach the nearest
            # observed frame so every event gets its closest available spatial context.
            event_ticks.update(min(available_ticks, key=lambda tick: abs(tick - event_tick))
                               for event_tick in tuple(event_ticks))
        chosen_ticks = sorted(event_ticks)
        if len(chosen_ticks) > 12:
            priority_ticks = sorted({
                int(event["tick"]) for event in (rd.get("kills") or [])
                if event.get("tick") is not None and event.get("involves_player")
            })
            selected_ticks = priority_ticks[:8]
            remaining_ticks = [tick for tick in chosen_ticks if tick not in set(selected_ticks)]
            slots = max(0, 12 - len(selected_ticks))
            if slots and remaining_ticks:
                indexes = sorted({round(i * (len(remaining_ticks) - 1) / max(1, slots - 1))
                                  for i in range(slots)})
                selected_ticks.extend(remaining_ticks[index] for index in indexes)
            chosen_ticks = sorted(set(selected_ticks[:12]))
        frames = []
        for tick in chosen_ticks:
            frame = [x for x in rows if int(x.get("tick", -1)) == tick]
            focus = next((x for x in frame if str(x.get("steamid") or "") == sid), None)
            if focus:
                def distance(row, focus=focus):
                    return ((float(row["x"]) - float(focus["x"])) ** 2
                            + (float(row["y"]) - float(focus["y"])) ** 2) ** 0.5
                focus_side = str(focus.get("side") or "").lower()
                allies = sorted((x for x in frame if x is not focus
                                 and str(x.get("side") or "").lower() == focus_side), key=distance)[:2]
                enemies = sorted((x for x in frame if x is not focus
                                  and str(x.get("side") or "").lower() != focus_side), key=distance)[:2]
                selected = [focus, *allies, *enemies]
            else:
                selected = frame[:5]
            frames.append({"tick": tick, "players": [compact_player(x) for x in selected
                if x.get("x") is not None and x.get("y") is not None]})

        nades = []
        for grenade in grenades_by_round.get(rn, []):
            points = grenade.get("points") or []
            nades.append({
                "type": grenade.get("type"), "thrower": grenade.get("player"),
                "thrower_steamid": grenade.get("thrower_steamid"),
                "side": grenade.get("side"), "start_tick": grenade.get("start_tick"),
                "end_tick": grenade.get("end_tick"),
                "path_samples": points[:64],
            })

        kills = rd.get("kills") or []
        situations = []
        for index, event in enumerate(kills):
            alive = str(event.get("alive_before") or "")
            if index == 0:
                situations.append({"type": "opening_duel", "tick": event.get("tick"),
                                   "description": "Первое зарегистрированное убийство раунда."})
            if event.get("trade_kill"):
                situations.append({"type": "trade", "tick": event.get("tick"),
                                   "description": "Зафиксирован ответный фраг после смерти тиммейта."})
            if alive:
                situations.append({"type": "man_count", "tick": event.get("tick"),
                                   "alive_before": alive,
                                   "description": "Численность игроков непосредственно до убийства."})
            if event.get("involves_player"):
                situations.append({"type": "selected_player_event", "tick": event.get("tick"),
                                   "attacker": event.get("attacker"), "victim": event.get("victim"),
                                   "weapon": event.get("weapon"), "trade_kill": event.get("trade_kill"), "death_avenged": event.get("traded")})

        # Keep all event-adjacent ticks plus up to 24 evenly spaced background ticks.
        # Event-focused frames above retain the selected player and nearby opponents;
        # this compact roster trace avoids resending hundreds of near-identical frames.
        important_ticks = set(chosen_ticks)
        background_ticks = [tick for tick in available_ticks if tick not in important_ticks]
        if len(background_ticks) > 8:
            indexes = sorted({round(i * (len(background_ticks) - 1) / 7) for i in range(8)})
            background_ticks = [background_ticks[i] for i in indexes]
        position_samples = []
        sample_ticks = sorted(important_ticks | set(background_ticks))
        for tick in sample_ticks:
            tick_rows = [row for row in rows if int(row.get("tick", -1)) == tick
                         and row.get("x") is not None and row.get("y") is not None]
            focus = next((row for row in tick_rows if str(row.get("steamid") or "") == sid), None)
            if focus:
                def sample_distance(row, focus=focus):
                    return ((float(row["x"]) - float(focus["x"])) ** 2
                            + (float(row["y"]) - float(focus["y"])) ** 2) ** 0.5
                focus_side = str(focus.get("side") or "").lower()
                allies = sorted((row for row in tick_rows if row is not focus
                                 and str(row.get("side") or "").lower() == focus_side),
                                key=sample_distance)[:2]
                enemies = sorted((row for row in tick_rows if row is not focus
                                  and str(row.get("side") or "").lower() != focus_side),
                                 key=sample_distance)[:2]
                selected_rows = [focus, *allies, *enemies]
            else:
                selected_rows = tick_rows[:5]
            for row in selected_rows[:5]:
                position_samples.append([
                    tick, (roster.get(str(row.get("steamid") or ""), {}) or {}).get("name")
                    or row.get("name") or "Игрок", round(float(row["x"]), 1),
                    round(float(row["y"]), 1), row.get("yaw"), row.get("side"),
                    row.get("health"), row.get("active_weapon"), row.get("armor")
                ])
        position_samples_total = len(rows)
        rounds.append({
            "round": rn, "side": rd.get("player_side"), "result": rd.get("won"),
            "position_samples": position_samples,
            "position_samples_total": position_samples_total,
            "winner_side": rd.get("winner_side"),
            "economy": {"own_buy": rd.get("own_buy"), "own_equipment": rd.get("own_equipment"),
                        "enemy_buy": rd.get("enemy_buy"), "enemy_equipment": rd.get("enemy_equipment")},
            "kill_timeline": kills,
            "smoke_kills": [
                {"source": "kills", "round": rn, "tick": k["tick"], "through_smoke": True,
                 "player": "attacker" if str(k.get("attacker")) == sid else "victim",
                 "visibility": "unknown"}
                for k in analysis.get("kills") or []
                if k.get("round") == rn and k.get("thrusmoke") is True
                and type(k.get("tick")) is int and rd.get("start_tick", k["tick"]) <= k["tick"] <= rd.get("end_tick", k["tick"])
                and sid and sid in (str(k.get("attacker")), str(k.get("victim")))
            ],
            "utility_timeline": nades,
            "item_events": items_by_round.get(rn, [])[:48],
            "shot_timeline": shots_by_round.get(rn, [])[:64],
            "damage_timeline": damages_by_round.get(rn, [])[:48],
            "bomb_timeline": bombs_by_round.get(rn, [])[:24],
            "blind_timeline": blinds_by_round.get(rn, [])[:24],
            "chat_timeline": chat_by_round.get(rn, [])[:16],
            "additional_event_timeline": raw_events_by_round.get(rn, [])[:24],
            "observed_player_frames": frames,
            "situations": situations,
            "selected_player_death_review": [
                {k: d.get(k) for k in ("time_in_round", "side", "killer", "killer_weapon",
                    "opening_death", "teammates_alive", "enemies_alive", "trade_status",
                    "review_category", "review_category_reason", "improvement", "position_context")}
                for d in death_reviews if int(d.get("round") or 0) == rn
            ],
            "analysis_evidence": findings_by_round.get(rn, [])[:12],
            "replay_linked_moments": replay_moments_by_round.get(rn, [])[:24],
            "post_round_kills": rd.get("post_round_kills") or [],
            "flags": rd.get("flags") or [],
        })

    utility = personal.get("team_contribution", {}).get("players", [])
    selected_utility = next((p for p in utility if str(p.get("steamid")) == sid), {})
    facts = {
        "map": analysis.get("map_name"), "selected_player": analysis.get("player_name"),
        "role_estimate": personal.get("role_profile") or analysis.get("role_used"),
        "match_rounds": rounds,
        "selected_player_stats": {k: personal.get(k) for k in (
            "kills", "deaths", "kd", "headshots", "hs_pct", "adr", "damage_total", "adr_source", "adr_status",
            "rounds_total", "opening", "by_class", "impact_score", "role_profile"
        )},
        "selected_player_micro": analysis.get("micro_analysis") or {},
        "death_reviews": death_reviews,
        "selected_player_utility": personal.get("utility") or selected_utility,
        "selected_player_situations": personal.get("situations") or {},
        "team_contribution_context": selected_utility,
        "event_counts": analysis.get("event_counts") or {},
        "event_coverage": {key: len(analysis.get(key) or []) for key in (
            "shot_events", "damage_events", "bomb_events", "blind_events", "chat_events", "raw_events",
            "item_events", "grenade_trajectories")},
        "utility_telemetry": {
            "available": (analysis.get("capabilities") or {}).get("grenades"),
            "trajectory_count": len(trajectories),
            "trajectory_throwers": sorted({str(g.get("player") or "") for g in trajectories}),
        },
        "warnings": analysis.get("warnings") or [],
        "unassigned_kill_events": [event for event in (analysis.get("kill_events") or [])
                                   if event.get("phase") == "unassigned"],
        "unassigned_event_rows": unassigned_event_rows,
        "shared_reference_cases": analysis.get("shared_reference_cases") or [],
        "coach_method_references": analysis.get("coach_method_references") or [],
        "limitations": [
            "Метрики null и *_known=false недоступны. ADR partial — неполная оценка. Не делай выводов по отсутствующим значениям.",
            "Это реконструкция по событиям и позиционным снимкам, не просмотр видео или аудио.",
            "Позиционные кадры дискретные; между ними точный маршрут, видимость и коммуникация не подтверждены.",
            "Траектория показывает зарегистрированное движение снаряда, но сама по себе не доказывает, что игрок видел эффект или получил информацию.",
            "Текстовый чат включается только если он записан в демке; голосовые коммуникации и настоящий игровой звук не восстанавливаются.",
            "Счётчики raw game events показывают наличие типа события, но не заменяют аудио, POV или анализ того, что игрок мог услышать.",
            "Не приписывай игрокам намерения. Отделяй факт, тактическую интерпретацию и неизвестное. " +
        "Микро-анализ ограничен интервалами между событиями WeaponFire. Не оценивай скорость движения, counter-strafe, tap/burst/spray, crosshair placement или качество наведения: DEM не содержит достаточных данных. " +
        "Не называй spray ошибкой без дистанции, оружия, состояния цели и контекста дуэли. DEM не содержит raw mouse/keyboard input; не выдумывай crosshair placement, видимость или точный counter-strafe input.",
        ],
    }
    system = (
        "Ты не генератор общих советов. Ты персональный аналитик и тренер Counter-Strike 2 высокого соревновательного уровня. "
        "Разбери матч как тренер после VOD review: сначала восстанови, что команда пыталась сделать в каждом значимом раунде, "
        "затем найди решения, которые изменили вероятность победы. Не пересказывай killfeed и не заполняй текст водой. "
        "Для каждого вывода указывай конкретные раунды, игроков, тайминг и подтверждающие события. "
        "Микро-анализируй только фактический ритм событий WeaponFire. Не классифицируй tap/burst/spray и не оценивай counter-strafe или скорость движения по дискретным кадрам DEM. " +
        "Не называй spray ошибкой и не советуй tap вместо burst без дистанции, оружия, состояния цели и контекста конкретной дуэли. " +
        "Не утверждай плохой crosshair placement, реакцию, mouse control или точный counter-strafe input по DEM: этих исходных данных в нём нет. " +
        "Сопоставляй стартовые закупы, первые дуэли, численность, размены, utility, позиции, перемещения между наблюдаемыми кадрами, "
        "Не своди разбор к смертям, K/D или одному аспекту: отдельно проверь механику по доступным shot/hit facts, opening, трейды, выживаемость, позиционирование, " 
        "utility по типам и последствиям, экономику и закупы, работу с C4, клатчи, командную поддержку, темп и повторяемость решений. " 
        "В итоговом отчёте дай краткую матрицу этих направлений: что подтверждено, что смешанное, что нельзя оценить по демке. "
        "сохранение/потерю пространства, клатчи и повторяющиеся решения. "
        "Не делай вывод о контроле конкретной зоны карты без надёжной разметки координат. "
        "Используй coach_method_references как методические источники капитана: цитируй только релевантные фрагменты, указывай название и таймкод, но проверяй применимость к фактам текущей демки. Не выдавай мнение из видео за факт матча и не копируй тактику без учёта стороны, экономики, состава и информации. "
        "Не объявляй решение ошибкой только по смерти или проигрышу раунда; оценивай доступную игроку информацию до контакта. " +
        "Используй replay_linked_moments как точные адреса эпизодов: называй раунд и tick, учитывай координаты только если они переданы. " +
        "is_error=false означает измеренный сигнал или нейтральный эпизод, а не доказанную ошибку; не повышай его статус без независимых фактов. "
        "Не выдумывай видимость, звук, коммуникацию, цель выхода, plant/defuse, урон гранат или экономику игрока. "
        "Если данные позволяют только гипотезу, так и маркируй её и объясни, какие данные отсутствуют. "
        "Damage, flash/blind, bomb plant/defuse/drop, chat и raw game events разбирай по точному tick, участникам и последствиям; пустые датасеты не трактуй как ноль, если capability отсутствует. "
        "Utility анализируй по типу, моменту, траектории, доступным позициям и дальнейшим событиям: какую линию/маршрут она могла закрыть, "
        "какое пространство могла дать, кого могла изолировать и что команда сделала после. Не называй гранату полезной или бесполезной только по урону. "
        "Сравнивай раунды между собой и выдели максимум 3 повторяющихся паттерна с точными номерами раундов. "
        "Обязательно назови 2-3 сильных решения игрока, если они подтверждаются. "
        "Для каждого приоритетного улучшения дай конкретный вариант поведения, триггер для его применения и тренировочное упражнение. "
        "Не используй универсальные фразы вроде «играй аккуратнее», «держись ближе», «лучше коммуницируй» без доказанного конкретного повода. "
        "Ответ по-русски, с короткими заголовками: 1) Диагноз матча; 2) Разбор ключевых раундов; "
        "3) Повторяющиеся паттерны; 4) Что игрок делает хорошо; 5) Три приоритетные корректировки и упражнения; "
        "6) Что нельзя достоверно установить по этой демке."
    )
    # One bounded request for the complete match. The previous hierarchical
    # strategy sent one paid request per batch plus a synthesis request; a 41-round
    # match could therefore issue many slow calls without producing a user-visible
    # result. Keep every round, but cap repetitive telemetry before serialization.
    def bounded_rows(rows, limit, *, preserve_selected=False):
        rows = list(rows or [])
        if len(rows) <= limit:
            return rows
        if not preserve_selected:
            return rows[:limit]
        selected = [row for row in rows if row.get("involves_player")]
        chosen = []
        for row in [*selected[: max(1, limit // 2)], *rows[:1], *rows[-1:]]:
            if row not in chosen:
                chosen.append(row)
        remaining = [row for row in rows if row not in chosen]
        slots = max(0, limit - len(chosen))
        if slots and remaining:
            indexes = sorted({round(i * (len(remaining) - 1) / max(1, slots - 1))
                              for i in range(slots)})
            chosen.extend(remaining[index] for index in indexes)
        return chosen[:limit]

    compact_rounds = []
    for round_data in rounds:
        compact = {
            key: round_data.get(key)
            for key in ("round", "side", "result", "winner_side", "economy", "flags")
            if key in round_data
        }
        compact["kill_timeline"] = bounded_rows(round_data.get("kill_timeline"), 10, preserve_selected=True)
        compact["utility_timeline"] = [
            {**nade, "path_samples": bounded_rows(nade.get("path_samples"), 12)}
            for nade in bounded_rows(round_data.get("utility_timeline"), 6)
        ]
        for key, limit in (
            ("smoke_kills", 10), ("item_events", 8), ("shot_timeline", 8), ("damage_timeline", 8),
            ("bomb_timeline", 4), ("blind_timeline", 4), ("chat_timeline", 3),
            ("additional_event_timeline", 6), ("analysis_evidence", 4),
            ("replay_linked_moments", 5), ("post_round_kills", 4),
            ("selected_player_death_review", 3),
        ):
            compact[key] = bounded_rows(round_data.get(key), limit)
        compact["observed_player_frames"] = bounded_rows(round_data.get("observed_player_frames"), 3)
        compact["position_samples"] = bounded_rows(round_data.get("position_samples"), 8)
        compact_rounds.append(compact)

    micro = facts.get("selected_player_micro") or {}
    review_facts = {
        "map": facts["map"],
        "selected_player": facts["selected_player"],
        "role_estimate": facts["role_estimate"],
        "selected_player_stats": facts["selected_player_stats"],
        "selected_player_micro": {
            "summary": micro.get("summary", {}),
            "sequences": bounded_rows(micro.get("sequences"), 32),
            "limitations": micro.get("limitations", []),
        },
        "selected_player_utility": facts["selected_player_utility"],
        "selected_player_situations": facts["selected_player_situations"],
        "team_contribution_context": facts["team_contribution_context"],
        "shared_reference_cases": bounded_rows(facts["shared_reference_cases"], 8),
        "round_coverage": [item.get("round") for item in compact_rounds],
        "rounds": compact_rounds,
        "event_counts": facts["event_counts"],
        "event_coverage": facts["event_coverage"],
        "utility_telemetry": facts["utility_telemetry"],
        "warnings": facts["warnings"],
        "limitations": facts["limitations"],
    }
    prompt = (
        "Выполни полный персональный VOD review ВСЕХ раундов одним ответом. "
        "Не пропускай номера раундов из round_coverage. Для каждого значимого раунда "
        "укажи факты, решение, последствия и сильные действия; ошибкой называй только "
        "то, что подтверждается несколькими независимыми фактами. Сопоставь повторяющиеся "
        "паттерны, но не выдумывай видимость, коммуникацию, мышь или намерения. "
        "Не делай вывод о tap/burst/spray как об ошибке без дистанции, оружия и контекста дуэли. "
        "В конце дай 3 приоритета с конкретным триггером и упражнением, а также ограничения DEM. "
        "Ответ по-русски, предметно, без пересказа всего killfeed. "
        "Оформление: короткие заголовки строкой без символов Markdown: Итог, Сильные стороны, Ошибки, "
        "Разбор раундов, Приоритеты, Ограничения. Между разделами пустая строка. "
        "Под заголовками короткие пункты с дефисом, один тезис на пункт, максимум 2-3 предложения. "
        "Для раунда начинай пункт с 'Раунд N —'. Не используй таблицы, звёздочки, декоративные разделители, "
        "слеши для перечислений и длинные сплошные абзацы. Не повторяй один вывод в разных разделах. "
        "Укажи, какие раунды реально охвачены.\n\n"
        + json.dumps(review_facts, ensure_ascii=False, separators=(",", ":"))
    )
    payload = {
        "model": model.strip(), "system": system + GEOMETRY_GUIDANCE, "prompt": prompt,
        "stream": False, "reasoning_effort": "low",
        "max_output_tokens": 8192, "options": {"temperature": 0.15},
    }
    structured = analysis.get("structured_review") is True
    evidence, sample = selection(analysis) if structured else ([], {})
    if structured:
        payload["prompt"] = json.dumps(review_facts, ensure_ascii=False, separators=(",", ":"))
        payload["system"] += (
            " "
            "Верни только JSON объект. text — строка выбора 'review'. Не пиши свободный текст. "
            "По вопросу пользователя выбери от одного до трёх разных эпизодов из выборки evidence, если она не пуста. Для каждого выбери упражнение. "
            "priorities — ровно один код на каждую ссылку в том же порядке: cover (отход), trade (размен), utility (гранаты), angle (прицел). "
            "references — список целых индексов "
            "разобранных эпизодов из evidence с нуля, пустой при их отсутствии. Используй выбранную роль. "
            "Отделяй факты от гипотез. Не выдумывай видимость, намерения, связь или движение мыши."
        )
        if analysis.get("weapon_roles") or analysis.get("round_observations"):
            payload["system"] += (
                " weapon_roles — ручная оружейная роль, независимая от позиции. "
                "round_observations — оружие выстрела и гипотезы перемещения. "
                "Не считай перемещение доказательством назначения или намерения."
            )
            payload["prompt"] += "\n" + json.dumps({
                "weapon_roles": analysis.get("weapon_roles", {}),
                "round_observations": analysis.get("round_observations", {}),
            }, ensure_ascii=False)
        if analysis.get("round_roles"):
            payload["system"] += (
                " В round_roles указаны заданные пользователем роли по номерам раундов. "
                "При разборе этих раундов они приоритетнее общей роли. Это контекст задачи, "
                "а не доказательство конкретных намерений или действий."
            )
        if analysis.get("postplants"):
            payload["system"] += (" postplants — установки бомбы. ct и t — живые на ближайшем снимке, "
                "first_damage_s — секунды до нанесённого или полученного урона противника. "
                "Не приравнивай урон к первому визуальному контакту. Не оценивай ретейк погибшего до установки игрока.")
            payload["prompt"] += "\n" + json.dumps({"postplants": analysis["postplants"][:64]}, ensure_ascii=False)
        payload["prompt"] += "\n" + json.dumps({"round_roles": analysis.get("round_roles") or {}, "evidence": evidence, "role": analysis.get("role_used"),
                                                   "question": str(analysis.get("question", ""))[:400]}, ensure_ascii=False)
    meta = {
        "coverage": {"rounds_total": len(rounds), "rounds_reviewed": len(compact_rounds),
                     "batches": 1, "rounds": [item.get("round") for item in rounds],
                     "kill_events": len(analysis.get("kill_events") or analysis.get("kills") or []),
                     "unassigned_kill_events": len(facts["unassigned_kill_events"]),
                     "utility_trajectories": len(trajectories),
                     "item_events": len(analysis.get("item_events") or []),
                     "shot_events": len(analysis.get("shot_events") or []),
                     "damage_events": len(analysis.get("damage_events") or []),
                     "bomb_events": len(analysis.get("bomb_events") or []),
                     "blind_events": len(analysis.get("blind_events") or []),
                     "chat_events": len(analysis.get("chat_events") or []),
                     "raw_events": len(analysis.get("raw_events") or []),
                     "position_samples": sum(int(item.get("position_samples_total", len(item.get("position_samples") or []))) for item in rounds),
                      "position_samples_sent": sum(len(item.get("position_samples") or []) for item in rounds)},
        "disclaimer": "Разбор основан на всех переданных событиях раундов, зарегистрированных utility/item events и доступных позиционных кадрах. Это не реконструкция видео, звука или коммуникации; промежутки между снимками остаются неизвестными.",
    }

    if structured:
        meta["coverage"]["rounds_in_context"] = meta["coverage"].pop("rounds_reviewed")
        meta["coverage"].update(sample)
        meta["disclaimer"] = "Выборка подтверждённых эпизодов. Охват контекста не означает просмотр каждого раунда."
    return payload, meta, evidence if structured else None


def run_demo(prepared, url, model, api_key, provider):
    payload, meta, evidence = prepared
    answer = _cloud_text(payload, api_key, model, 240, provider, url)
    references = []
    if evidence is not None:
        _, checks, references = _review_parts(answer, len(evidence))
        # Model text is not a trusted source of names, numbers, or links.
        return {**meta, "model": model, **summary(evidence, references, checks, coverage=meta["coverage"])}
    return {**meta, "text": answer, "model": model, "references": references}


class InvalidReview(ValueError):
    """Unusable selection. Never cache or display model prose."""


def _review_parts(answer, count):
    try:
        data = json.loads(answer.strip().removeprefix("```json").removesuffix("```"))
        text, tasks, refs = data["text"], data["priorities"], data["references"]
        if not isinstance(text, str) or not text.strip() or not isinstance(tasks, list) or len(tasks) > 3:
            raise ValueError
        if not all(isinstance(t, str) and t in CHECKS for t in tasks):
            raise ValueError
        if not isinstance(refs, list) or len(refs) > 3 or not all(type(i) is int and 0 <= i < count for i in refs):
            raise ValueError
        if len(tasks) != len(refs) or len(set(refs)) != len(refs) or (count and not refs):
            raise ValueError
        return text, tasks, refs
    except (ValueError, KeyError, TypeError) as exc:
        raise InvalidReview("AI не дал уникальные ссылки с одним допустимым упражнением на каждую.") from exc


def validated_review(answer, count):
    text, tasks, refs = _review_parts(answer, count)
    return text + ("\nПриоритеты\n- " + "\n- ".join(tasks) if tasks else ""), refs
