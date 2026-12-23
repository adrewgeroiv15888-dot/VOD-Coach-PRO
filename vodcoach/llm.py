"""Optional cloud AI coach.
It explains structured parsed demo data on demand; deterministic analysis works without network access."""
from __future__ import annotations

import json
import shutil
import subprocess
import urllib.error
import urllib.request

from .analyzers.coaching import (
    tactical_principles_for_context,
    tactical_scenarios_for_death,
)
from .reasoning_policy import choose_effort

DISCLAIMER = "Облачный AI объясняет только переданные факты демки. Источник истины — данные и доказательства в карточке вывода."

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
        try:
            obj = json.loads(error.read().decode("utf-8")); err = obj.get("error"); detail = err.get("message") if isinstance(err,dict) else err
        except (ValueError, UnicodeDecodeError, AttributeError): detail = None
        name = {"google":"Google Gemini","ollama":"Ollama","openai":"OpenAI","deepseek":"DeepSeek"}.get(provider,provider)
        if error.code == 401: raise RuntimeError(f"{name}: API-ключ не принят. Проверьте ключ.") from error
        if error.code == 403: raise RuntimeError(f"{name}: доступ запрещён." + (f" {detail}" if detail else "")) from error
        if error.code == 429: raise RuntimeError(f"{name}: превышен лимит запросов или недоступна квота/баланс." + (f" {detail}" if detail else "")) from error
        raise RuntimeError(f"{name} API (HTTP {error.code})" + (f": {detail}" if detail else "")) from error
    except urllib.error.URLError as error:
        name = {"google":"Google Gemini","ollama":"Ollama","openai":"OpenAI","deepseek":"DeepSeek"}.get(provider,provider)
        raise RuntimeError(f"Нет соединения с {name}: {error.reason}") from error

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
    payload = {"model": model.strip(), "system": system, "prompt": prompt,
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
        "Ты аналитик и тренер Counter-Strike 2. Разбери положительный игровой эпизод с несколькими убийствами. "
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
    prompt = "Разбери этот лучший момент матча, используя только факты ниже. Не додумывай контекст.\n\n" + json.dumps(facts, ensure_ascii=False)
    payload = {"model": model.strip(), "system": system, "prompt": prompt,
               "stream": False, "reasoning_effort": choose_effort("moment", facts), "max_output_tokens": 3072, "options": {"temperature": 0.15}}
    answer = _cloud_text(payload, api_key, model, 240, provider, url)
    return {"text": answer, "model": model,
            "disclaimer": "ИИ объясняет вероятную логику по событиям и редким снимкам позиций. Намерения, видимость и коммуникация не выводятся без подтверждения."}

def explain_demo(analysis: dict, url: str = "http://127.0.0.1:11434",
                 model: str = "deepseek-flash", api_key: str = "", provider: str = "deepseek") -> dict:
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
            if event.get("traded"):
                situations.append({"type": "trade", "tick": event.get("tick"),
                                   "description": "Зафиксирован ответный фраг после смерти тиммейта."})
            if alive:
                situations.append({"type": "man_count", "tick": event.get("tick"),
                                   "alive_before": alive,
                                   "description": "Численность игроков непосредственно до убийства."})
            if event.get("involves_player"):
                situations.append({"type": "selected_player_event", "tick": event.get("tick"),
                                   "attacker": event.get("attacker"), "victim": event.get("victim"),
                                   "weapon": event.get("weapon"), "traded": event.get("traded")})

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
            "kills", "deaths", "kd", "headshots", "hs_pct", "adr", "damage_total", "adr_source",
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
            "Это реконструкция по событиям и позиционным снимкам, не просмотр видео или аудио.",
            "Позиционные кадры дискретные; между ними точный маршрут, видимость и коммуникация не подтверждены.",
            "Траектория показывает зарегистрированное движение снаряда, но сама по себе не доказывает, что игрок видел эффект или получил информацию.",
            "Текстовый чат включается только если он записан в демке; голосовые коммуникации и настоящий игровой звук не восстанавливаются.",
            "Счётчики raw game events показывают наличие типа события, но не заменяют аудио, POV или анализ того, что игрок мог услышать.",
            "Не приписывай игрокам намерения. Отделяй факт, тактическую интерпретацию и неизвестное. " +
        "Разбирай микро отдельно от макро: скорость при выстреле, торможение перед выстрелом, наблюдаемый tap/burst/spray cadence. " +
        "Не называй spray ошибкой без дистанции, оружия, состояния цели и контекста дуэли. DEM не содержит raw mouse/keyboard input; не выдумывай crosshair placement, видимость или точный counter-strafe input.",
        ],
    }
    system = (
        "Ты не генератор общих советов. Ты персональный аналитик и тренер Counter-Strike 2 высокого соревновательного уровня. "
        "Разбери матч как тренер после VOD review: сначала восстанови, что команда пыталась сделать в каждом значимом раунде, "
        "затем найди решения, которые изменили вероятность победы. Не пересказывай killfeed и не заполняй текст водой. "
        "Для каждого вывода указывай конкретные раунды, игроков, тайминг и подтверждающие события. "
        "Микро анализируй отдельно от макро: оцени скорость в момент выстрела, измеренное торможение перед выстрелом и фактическую последовательность tap/burst/spray. " +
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
    # Hierarchical review: every round is sent to a model exactly once in a bounded batch,
    # then all batch reviews are synthesized. This avoids silently dropping late rounds
    # when a full demo exceeds one model context window.
    round_batches, current, current_size = [], [], 0
    for round_data in rounds:
        encoded_size = len(json.dumps(round_data, ensure_ascii=False))
        if current and current_size + encoded_size > 36000:
            round_batches.append(current)
            current, current_size = [], 0
        current.append(round_data)
        current_size += encoded_size
    if current:
        round_batches.append(current)

    batch_reviews = []
    for index, batch in enumerate(round_batches, 1):
        batch_facts = {
            "map": facts["map"], "selected_player": facts["selected_player"],
            "role_estimate": facts["role_estimate"],
            "selected_player_stats": facts["selected_player_stats"],
            "selected_player_utility": facts["selected_player_utility"],
            "selected_player_situations": facts["selected_player_situations"],
            "shared_reference_cases": facts["shared_reference_cases"],
            "unassigned_kill_events": facts["unassigned_kill_events"] if index == 1 else [],
            "unassigned_event_rows": facts["unassigned_event_rows"] if index == 1 else [],
            "rounds": batch,
            "selected_player_micro": {
                "summary": (facts.get("selected_player_micro") or {}).get("summary", {}),
                "shots": [shot for shot in (facts.get("selected_player_micro") or {}).get("shots", [])
                          if int(shot.get("round") or 0) in {int(item.get("round") or 0) for item in batch}][:64],
                "sequences": [seq for seq in (facts.get("selected_player_micro") or {}).get("sequences", [])
                              if int(seq.get("round") or 0) in {int(item.get("round") or 0) for item in batch}][:24],
                "limitations": (facts.get("selected_player_micro") or {}).get("limitations", []),
            },
            "warnings": facts["warnings"],
            "event_counts": facts["event_counts"],
            "limitations": facts["limitations"],
        }
        batch_prompt = (
            f"Пакет {index}/{len(round_batches)}. Проанализируй КАЖДЫЙ переданный раунд, "
            "не пропускай события kill_timeline, utility_timeline и item_events. "
            "Для каждого раунда верни компактную карточку: фактическая последовательность, "
            "решения/последствия, сильные действия, возможные ошибки только при достаточных доказательствах; отдельно разберись с микро по переданным shot telemetry: движение в момент выстрела, braking-before-shot, ритм tap/burst/spray. Не объявляй выбранный режим ошибкой без контекста дуэли. "
            "неизвестные данные. Сопоставляй pro reference cases только как исторические примеры, "
            "не переноси их выводы на текущую демку без проверки. Не повторяй одинаковые советы.\n\n"
            + json.dumps(batch_facts, ensure_ascii=False)
        )
        batch_payload = {"model": model.strip(), "system": system, "prompt": batch_prompt,
                         "stream": False, "reasoning_effort": choose_effort("round_batch", batch_facts), "max_output_tokens": 8192, "options": {"temperature": 0.2, "num_ctx": 32768}}
        try:
            review_text = _cloud_text(batch_payload, api_key, model, 600, provider, url)
        except Exception as exc:
            raise RuntimeError(
                f"AI не смог обработать пакет раундов {index}/{len(round_batches)} "
                f"({batch[0].get('round')}–{batch[-1].get('round')}): {exc}"
            ) from exc
        batch_reviews.append({
            "rounds": [item.get("round") for item in batch],
            "review": review_text,
        })

    synthesis_facts = {
        "map": facts["map"], "selected_player": facts["selected_player"],
        "role_estimate": facts["role_estimate"],
        "selected_player_stats": facts["selected_player_stats"],
        "selected_player_micro": {
            "summary": (facts.get("selected_player_micro") or {}).get("summary", {}),
            "limitations": (facts.get("selected_player_micro") or {}).get("limitations", []),
        },
        "selected_player_utility": facts["selected_player_utility"],
        "selected_player_situations": facts["selected_player_situations"],
        "team_contribution_context": facts["team_contribution_context"],
        "event_counts": facts["event_counts"], "event_coverage": facts["event_coverage"],
        "utility_telemetry": facts["utility_telemetry"],
        "shared_reference_cases": facts["shared_reference_cases"],
        "unassigned_kill_events": facts["unassigned_kill_events"],
        "unassigned_event_rows": facts["unassigned_event_rows"],
        "warnings": facts["warnings"], "limitations": facts["limitations"],
        "round_coverage": [item.get("round") for item in rounds],
        "round_batch_reviews": batch_reviews,
    }
    final_system = system + (
        " Ты уже получил отдельные разборы всех раундов. Синтезируй их без потери покрытия: "
        "сверь причинно-следственные связи между раундами, не придумывай события, не объявляй "
        "паттерн повторяющимся без нескольких подтверждённых эпизодов. В итоговом отчёте явно "
        "укажи список/диапазон охваченных раундов и отдели факты от интерпретаций."
    )
    final_prompt = (
        "Собери единый персональный VOD review по всем пакетам. Каждый раунд из round_coverage "
        "должен быть учтён; не добавляй выводы, которых нет в данных или промежуточных разборах.\n\n"
        + json.dumps(synthesis_facts, ensure_ascii=False)
    )
    payload = {"model": model.strip(), "system": final_system, "prompt": final_prompt,
               "stream": False, "reasoning_effort": choose_effort("match_review", synthesis_facts), "max_output_tokens": 8192, "options": {"temperature": 0.2, "num_ctx": 32768}}
    answer = _cloud_text(payload, api_key, model, 600, provider, url)
    return {
        "text": answer, "model": model,
        "coverage": {"rounds_total": len(rounds), "rounds_reviewed": sum(len(x["rounds"]) for x in batch_reviews),
                     "batches": len(batch_reviews), "rounds": [item.get("round") for item in rounds],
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
