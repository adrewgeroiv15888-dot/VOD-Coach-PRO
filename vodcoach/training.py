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
            "drills": d["drills"], "track_metric": d["track"], "source_pattern": p["key"],
        })
    if recurring["matches_total"] >= 2:
        role_drills = (
            ["15 мин AWP: 10 повторов «пик → выстрел → отход» с фиксацией времени до укрытия.",
             "10 мин: смена угла после каждого выстрела; не повторять один и тот же пик.",
             "10 мин VOD: отметить 5 моментов, где AWP можно было сохранить."]
            if role == "awper" else
            ["12 мин aim: короткие серии по 2–3 цели, контроль первой пули и остановки перед выстрелом.",
             "10 мин movement: counter-strafe перед каждым контактом, без стрельбы в движении.",
             "10 мин VOD: пересмотреть 5 первых контактов и записать позицию прицела до появления соперника."]
        )
        items.append({
            "priority_score": 0.0, "focus": "Индивидуальная механика и разбор демки",
            "why": "Личный блок для самостоятельной работы. Приоритетные упражнения выше выбраны по повторяющимся данным твоих матчей.",
            "drills": role_drills,
            "track_metric": "точность первой пули, доля выигранных первых дуэлей и качество позиции прицела",
            "source_pattern": "individual_baseline",
        })
    items.sort(key=lambda i: -i["priority_score"])
    return {"role": role, "mode": "individual", "matches_considered": recurring["matches_total"], "items": items,
            "disclaimer": "Индивидуальная программа: упражнения выполняются самостоятельно. Приоритеты строятся по личным паттернам; базовый блок — общая механическая практика.",
            "empty_reason": None if items else "Для персонального плана проанализируйте минимум 2 матча одного игрока."}
