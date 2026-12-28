"""Training plan built from RECURRING patterns. Drills are a curated template library (generic CS2 practice),
not something inferred from the demo — the plan says which measured pattern each drill responds to."""
from __future__ import annotations

DRILLS = {
    "opening_duels_weak": {
        "focus": "Первые дуэли",
        "drills": ["Deathmatch 20 мин: только первый контакт на каждом респауне — считай выигранные первые дуэли.",
                   "Разбор 5 проигранных первых дуэлей из демок: что было за 3 секунды до контакта (флэш, инфо, положение прицела).",
                   "Отработка пика с поддержкой: пик после флэша тиммейта (в сервере с друзьями/ботами)."],
        "track": "доля выигранных первых дуэлей (opening_duels_stat)"},
    "untraded_deaths_high": {
        "focus": "Игра рядом с тиммейтами / размены",
        "drills": ["В 3 матчах подряд: перед входом на контакт проговаривать, кто делает второй выстрел.",
                   "Разбор 5 смертей без размена: где был ближайший тиммейт в момент смерти (в VOD)."],
        "track": "доля смертей без размена при живых тиммейтах (untraded_deaths_stat)"},
    "early_deaths": {
        "focus": "Тайминги и ранние контакты",
        "drills": ["Сменить дефолтную позицию/тайминг в 3 раундах за половину и сравнить результат.",
                   "Разбор ранних смертей: повторяется ли один и тот же пик/тайминг."],
        "track": "доля смертей в первые 20 с (early_deaths)"},
    "awp_opening_deaths": {
        "focus": "AWP: потеря оружия на первом контакте",
        "drills": ["Aim-тренажёр для AWP (например Aim Botz): 10 мин на быстрый пик-выстрел-отход.",
                   "В матче: играть AWP вторым контактом — после информации/утилити, менять позицию после выстрела.",
                   "Разбор каждой смерти первым с AWP: информация, утилити, позиция отхода."],
        "track": "первые смерти vs первые убийства с AWP (awp_summary)"},
    "awp_untraded_deaths": {
        "focus": "AWP: поддержка и позиция",
        "drills": ["Договариваться о позиции второго выстрела перед раундом.", "Выбирать AWP-позиции с отходом."],
        "track": "доля смертей AWP без размена (awp_untraded_deaths)"},
    "awp_loss_economy": {
        "focus": "AWP: сохранение экономики",
        "drills": ["Правило: при проигранном раунде по счёту живых — сейв AWP.", "Разбор раундов, где потеря AWP привела к эко/форс."],
        "track": "случаи «потеря AWP без убийства → слабый следующий раунд» (awp_loss_economy)"},
    "team_anti_eco": {
        "focus": "Игра против эко",
        "drills": ["Командный чек-лист против эко: компактная игра, без одиночных пиков.", "Разбор проигранных анти-эко раундов."],
        "track": "проигранные анти-эко раунды (team_anti_eco)"},
    "team_man_advantage": {
        "focus": "Реализация перевеса",
        "drills": ["Обсудить с командой правило игры при перевесе: время, а не контакты.", "Разобрать раунды с нереализованным перевесом."],
        "track": "доля реализованного перевеса +2 (team_man_advantage)"},
}


def build_plan(recurring: dict, role: str = "rifler") -> dict:
    items = []
    for p in recurring["patterns"]:
        base = p["key"].split(":")[0]
        # Personal plans must not turn team-level patterns into five-stack instructions.
        if base.startswith("team_"):
            continue
        d = DRILLS.get(base)
        if not d:
            continue
        items.append({
            "priority_score": round(p["share"] * (0.3 + p["mean_severity"]), 3),
            "focus": d["focus"] + (f" ({p['side']})" if p.get("side") else ""),
            "why": (f"Паттерн «{p['title']}» отмечен в {p['matches_with_issue']} из {p['matches_total']} матчей "
                    f"({p['level']}). Это основание для тренировки, а не доказанная причина."),
            "map_name": p.get("map_name"), "role": p.get("role"), "occurrences": p.get("occurrences", []),
            "drills": d["drills"], "track_metric": d["track"], "source_pattern": p["key"],
        })
    if items:
        # Keep the existing API key for clients, but base the warm-up on saved evidence.
        first = max(items, key=lambda x: x["priority_score"])
        items.append({
            "priority_score": 0.0, "focus": "Разминка по эпизодам · " + first["focus"],
            "why": first["why"], "occurrences": first["occurrences"],
            "drills": ["5 мин · открой два отмеченных матча, остановись перед событием и назови по одному варианту действия."],
            "track_metric": first["track_metric"], "source_pattern": "individual_baseline",
        })
    items.sort(key=lambda i: -i["priority_score"])
    return {"role": role, "mode": "individual", "matches_considered": recurring["matches_total"], "items": items,
            "disclaimer": "Индивидуальная программа: упражнения выполняются самостоятельно. Приоритеты строятся по личным паттернам; разминка связана с эпизодами первого приоритета.",
            "empty_reason": None if items else "Для персонального плана проанализируйте минимум 2 матча одного игрока."}
