"""Optional cloud AI coach.
It explains structured parsed demo data on demand; deterministic analysis works without network access."""
from __future__ import annotations

from .analyzers.coaching import tactical_principles_for_context, tactical_scenarios_for_death

import json
import shutil
import subprocess
import urllib.request
import urllib.error

DISCLAIMER = "Облачный AI объясняет только переданные факты демки. Источник истины — данные и доказательства в карточке вывода."

def _cloud_text(payload: dict, api_key: str, model: str, timeout: int, provider: str = "groq", ollama_url: str = "http://127.0.0.1:11434") -> str:
    """Call selected cloud provider; API keys stay on the local app server."""
    key = (api_key or "").strip()
    provider = (provider or "groq").strip().lower()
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
    elif provider == "groq":
        model_id = (model or "openai/gpt-oss-120b").strip()
        url = "https://api.groq.com/openai/v1/chat/completions"
        options = dict(payload.get("options") or {})
        body = {"model":model_id,"messages":[{"role":"system","content":system},{"role":"user","content":user_prompt}],"temperature":options.get("temperature",0.2),"max_tokens":8192}
        headers = {"Content-Type":"application/json","Authorization":"Bearer " + key}
    else:
        raise RuntimeError("Неизвестный AI-провайдер. Выберите GroqCloud или Google Gemini.")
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
        choices = data.get("choices") or []
        message = (choices[0].get("message") or {}) if choices else {}
        answer = message.get("content", "")
        if isinstance(answer,list): answer = "\n".join(p.get("text","") for p in answer if isinstance(p,dict))
        if not isinstance(answer,str) or not answer.strip(): raise RuntimeError("GroqCloud вернул пустой ответ.")
        return answer.strip()
    except urllib.error.HTTPError as error:
        try:
            obj = json.loads(error.read().decode("utf-8")); err = obj.get("error"); detail = err.get("message") if isinstance(err,dict) else err
        except Exception: detail = None
        name = {"google":"Google Gemini","ollama":"Ollama"}.get(provider,"GroqCloud")
        if error.code == 401: raise RuntimeError(f"{name}: API-ключ не принят. Проверьте ключ.") from error
        if error.code == 403: raise RuntimeError(f"{name}: доступ запрещён." + (f" {detail}" if detail else "")) from error
        if error.code == 429: raise RuntimeError(f"{name}: бесплатный лимит исчерпан. Подождите сброса." + (f" {detail}" if detail else "")) from error
        raise RuntimeError(f"{name} API (HTTP {error.code})" + (f": {detail}" if detail else "")) from error
    except urllib.error.URLError as error:
        name = {"google":"Google Gemini","ollama":"Ollama"}.get(provider,"GroqCloud")
        raise RuntimeError(f"Нет соединения с {name}: {error.reason}") from error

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


def explain(finding: dict, url: str = "http://127.0.0.1:11434", model: str = "openai/gpt-oss-120b", api_key: str = "", provider: str = "groq") -> dict:
    required = ("title", "level", "summary", "metrics", "alternatives")
    missing = [k for k in required if k not in finding]
    if missing:
        raise ValueError("В карточке анализа отсутствуют поля: " + ", ".join(missing))

    facts = {k: finding[k] for k in required}
    if finding.get("shared_reference_cases"):
        facts["shared_reference_cases"] = finding["shared_reference_cases"][:3]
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
               "stream": False, "options": {"temperature": 0.2}}
    text = _cloud_text(payload, api_key, model, 180, provider, url)
    return {"text": text, "model": model, "disclaimer": "Объяснение ИИ по данным демки. Если данных не хватает, это отдельно указано."}


def explain_moment(finding: dict, url: str = "http://127.0.0.1:11434",
                   model: str = "openai/gpt-oss-120b", api_key: str = "", provider: str = "groq") -> dict:
    """Explain a positive multi-kill sequence without treating outcome as proof of perfect decisions."""
    required = ("title", "level", "summary", "metrics", "alternatives", "evidence")
    missing = [k for k in required if k not in finding]
    if missing:
        raise ValueError("В карточке момента отсутствуют поля: " + ", ".join(missing))
    facts = {k: finding[k] for k in required}
    if finding.get("shared_reference_cases"):
        facts["shared_reference_cases"] = finding["shared_reference_cases"][:3]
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
               "stream": False, "options": {"temperature": 0.15}}
    answer = _cloud_text(payload, api_key, model, 240, provider, url)
    return {"text": answer, "model": model,
            "disclaimer": "ИИ объясняет вероятную логику по событиям и редким снимкам позиций. Намерения, видимость и коммуникация не выводятся без подтверждения."}

def explain_demo(analysis: dict, url: str = "http://127.0.0.1:11434",
                 model: str = "openai/gpt-oss-120b", api_key: str = "", provider: str = "groq") -> dict:
    """Analyze the whole parsed match timeline using the selected cloud provider."""
    if not isinstance(analysis, dict) or not analysis.get("rounds"):
        raise ValueError("Нет полной временной шкалы раундов для анализа.")
    sid = str(analysis.get("steamid") or "")
    snapshots = analysis.get("map_snapshots") or []
    by_round = {}
    for row in snapshots:
        if row.get("round") is not None:
            by_round.setdefault(int(row["round"]), []).append(row)
    paths = {}
    for rn, rows in by_round.items():
        player_rows = [x for x in rows if str(x.get("steamid") or "") == sid]
        ticks = sorted({int(x["tick"]) for x in player_rows if x.get("tick") is not None})
        if not ticks:
            continue
        stride = max(1, len(ticks) // 4)
        chosen = list(ticks[::stride][:4])
        if ticks[-1] not in chosen:
            chosen.append(ticks[-1])
        samples = []
        for tick in chosen:
            frame = [x for x in rows if int(x.get("tick", -1)) == tick]
            me = next((x for x in frame if str(x.get("steamid") or "") == sid), None)
            if not me:
                continue
            def dist(row):
                return ((float(row["x"])-float(me["x"]))**2 + (float(row["y"])-float(me["y"]))**2)**0.5
            side = str(me.get("side") or "").lower()
            allies = sorted((x for x in frame if x is not me and str(x.get("side") or "").lower() == side), key=dist)[:2]
            enemies = sorted((x for x in frame if x is not me and str(x.get("side") or "").lower() != side), key=dist)[:2]
            for x in [me, *allies, *enemies]:
                samples.append({"tick": tick, "player": x.get("name") or "Игрок",
                    "side": x.get("side"), "x": round(float(x["x"]), 1), "y": round(float(x["y"]), 1),
                    "yaw": x.get("yaw"), "hp": x.get("health"), "weapon": x.get("active_weapon")})
        paths[str(rn)] = samples
    def clean_improvement(value):
        if not isinstance(value, dict):
            return value
        cleaned = dict(value)
        cleaned["facts"] = [x for x in value.get("facts", [])
                            if "Ближайший союзник находился примерно" not in str(x)]
        return cleaned

    rounds = []
    for rd in analysis.get("rounds", []):
        round_no = rd.get("round")
        round_rows = by_round.get(int(round_no), []) if round_no is not None else []
        buy_tick = rd.get("freeze_end_tick")
        buy_frame = []
        if round_rows:
            available_ticks = sorted({int(x["tick"]) for x in round_rows if x.get("tick") is not None})
            if available_ticks:
                target = int(buy_tick) if buy_tick is not None else available_ticks[0]
                chosen_tick = min(available_ticks, key=lambda value: abs(value - target))
                buy_frame = [x for x in round_rows if int(x.get("tick", -1)) == chosen_tick]
        loadouts = [{
            "player": x.get("name"), "side": x.get("side"), "weapon": x.get("primary_weapon") or x.get("active_weapon"),
            "secondary_weapon": x.get("secondary_weapon"), "inventory": x.get("inventory"),
            "armor": x.get("armor"), "helmet": x.get("has_helmet"),
            "he": x.get("he_grenades"), "flash": x.get("flashbangs"), "smoke": x.get("smoke_grenades"),
            "fire": x.get("fire_grenades"), "decoy": x.get("decoy_grenades"),
        } for x in buy_frame]
        rounds.append({
            "round": round_no, "side": rd.get("player_side"), "result": rd.get("won"), "winner_side": rd.get("winner_side"),
            "team_buy": rd.get("own_buy"), "team_equipment_value": rd.get("own_equipment"),
            "opponent_buy": rd.get("enemy_buy"), "opponent_equipment_value": rd.get("enemy_equipment"),
            "buy_tick_used": buy_tick, "observed_player_loadouts_near_buy": loadouts, 
            "events": rd.get("kills", []),
            "grenade_events": [
                {"type": g.get("type"), "thrower": g.get("player"),
                 "start_tick": g.get("start_tick"), "end_tick": g.get("end_tick"),
                 "points": (g.get("points") or [])[:12]}
                for g in (analysis.get("grenade_trajectories") or [])
                if g.get("round") == rd.get("round")
            ],
            "player_relevant_flags": [x for x in rd.get("flags", []) if "игрока" in x.lower() or "смерть" in x.lower()],
            "player_path_samples": paths.get(str(rd.get("round")), []),
        })
    personal = analysis.get("personal_stats") or {}
    facts = {
        "map": analysis.get("map_name"), "player": analysis.get("player_name"),
        "role_detected_by_current_analyzer": analysis.get("role_used"),
        "match_rounds": rounds,
        "player_stats": {k: personal.get(k) for k in (
            "kills", "deaths", "kd", "headshots", "hs_pct", "opening", "by_class", "impact_score", "role_profile"
        )},
        "shared_reference_cases": analysis.get("shared_reference_cases", [])[:3],
        "death_episodes": [
            {**{k: d.get(k) for k in ("round", "time_in_round", "side", "killer", "killer_weapon",
                "opening_death", "teammates_alive", "enemies_alive", "trade_status")},
             "improvement": clean_improvement(d.get("improvement")),
             "position_before_death": ({k: d.get("position_context", {}).get(k) for k in
                ("x", "y", "yaw", "health", "active_weapon", "snapshot_age_seconds")}
                if isinstance(d.get("position_context"), dict) else None)}
            for d in personal.get("death_reviews", [])
        ],
        "limitations": [
            "Это структурированная реконструкция демки, не просмотр видео/аудио.",
            "Позиции — редкие снимки, а не каждый тик; видимость, коммуникация и точные линии огня не подтверждены.",
            "Покупки представлены стоимостью экипировки команды, не индивидуальным балансом игроков.",
            "Если гранаты, урон или ассисты не присутствуют в данных, не делай выводов о них."
        ],
    }
    system = (
        "Ты профессиональный аналитик Counter-Strike 2. Проанализируй ВЕСЬ матч, а не один эпизод. "
        "Сопоставляй раунды между собой: стартовые решения, контроль карты, тайминги, перемещения, "
        "первые дуэли, размены, закупы, гранаты и их тайминг, позиции союзников/соперников в доступных снимках, "
        "повторяющиеся смерти и вклад игрока. Для каждого раунда сформулируй вероятную задумку только как гипотезу, "
        "если она не подтверждена последовательностью событий. Сопоставляй, как utility меняет варианты контроля карты, "
        "но не утверждай, что граната была видна или слышна игроку. "
        "Не пересказывай каждый фраг и не пиши общие советы. Найди максимум 3 наиболее значимых "
        "повторяющихся паттерна и дай конкретные действия для следующих матчей. "
        "Отдельно оцени решения игрока с учётом информации, доступной ему в тот момент. "
        "Не называй смерть ошибкой автоматически. Не выдумывай гранаты, урон, ассисты, бомбу, "
        "коммуникацию, видимость или индивидуальный баланс, если этих данных нет. "
        "Снимки позиций редкие: не утверждай точный маршрут между снимками. "
        "Роль может быть определена приблизительно; если доказательств мало, скажи об этом. Исторические примеры общей базы используй только как сравнение, не как доказательство. "
        "Пиши по-русски кратко и предметно в формате: 1) Общая оценка; 2) 2-3 повторяющихся паттерна "
        "с номерами раундов; 3) лучшие решения игрока; 4) конкретные исправления; 5) чего не хватает данным."
    )
    prompt = "Полная структурированная реконструкция матча ниже. Используй только её, не додумывай факты.\n\n" + json.dumps(facts, ensure_ascii=False)
    payload = {"model": model.strip(), "system": system, "prompt": prompt,
               "stream": False, "options": {"temperature": 0.15, "num_ctx": 16384}}
    answer = _cloud_text(payload, api_key, model, 600, provider, url)
    return {"text": answer, "model": model,
            "disclaimer": "ИИ изучил полную структурированную временную шкалу и доступные снимки демки. Это не просмотр видео/голоса; выводы ограничены данными парсера."}

