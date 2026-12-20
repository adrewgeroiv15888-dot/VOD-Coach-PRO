"""Player-centric match statistics derived only from events present in the demo."""
from __future__ import annotations

from collections import Counter, defaultdict

from .context import first_duel, player_side_by_round, round_timeline
from .coaching import death_improvement, build_coaching_summary, meta_lessons


RIFLES = {"ak47", "m4a1", "m4a1_silencer", "galilar", "famas", "aug", "sg556"}
PISTOLS = {"glock", "hkp2000", "usp_silencer", "p250", "tec9", "fiveseven",
           "cz75a", "deagle", "revolver", "elite"}
SMGS = {"mac10", "mp9", "mp7", "mp5sd", "ump45", "p90", "bizon"}
HEAVY = {"nova", "xm1014", "mag7", "sawedoff", "m249", "negev"}


def weapon_class(weapon: str) -> str:
    w = (weapon or "").lower().removeprefix("weapon_")
    if "awp" in w or "ssg08" in w:
        return "sniper"
    if w in RIFLES:
        return "rifle"
    if w in PISTOLS:
        return "pistol"
    if w in SMGS:
        return "smg"
    if w in HEAVY:
        return "heavy"
    if w in {"knife", "taser"}:
        return "melee"
    return "other"


WEAPON_LABELS = {
    "elite": "Dual Berettas", "weapon_elite": "Dual Berettas",
    "hkp2000": "P2000", "weapon_hkp2000": "P2000",
    "usp_silencer": "USP-S", "weapon_usp_silencer": "USP-S",
    "m4a1_silencer": "M4A1-S", "weapon_m4a1_silencer": "M4A1-S",
    "ssg08": "SSG 08", "weapon_ssg08": "SSG 08",
    "scar20": "SCAR-20", "g3sg1": "G3SG1",
    "cz75a": "CZ75-Auto", "fiveseven": "Five-SeveN",
    "mac10": "MAC-10", "mp5sd": "MP5-SD", "ump45": "UMP-45",
    "xm1014": "XM1014", "sawedoff": "Sawed-Off", "mag7": "MAG-7",
}


def weapon_label(weapon: str | None) -> str:
    raw = (weapon or "").strip()
    if not raw:
        return "неизвестно"
    clean = raw.lower().removeprefix("weapon_")
    if clean in WEAPON_LABELS:
        return WEAPON_LABELS[clean]
    return clean.upper() if clean in {"awp", "ak47", "deagle", "p250", "glock", "tec9", "nova", "negev"} else raw


def _position_context(match, sid: str, tick: int, round_num: int, killer: str | None) -> dict | None:
    """Describe measured nearby positions at the closest snapshot before a death."""
    rows = [r for r in match.map_snapshots if r.get("round") == round_num]
    if not rows:
        return None
    player_ticks = [r["tick"] for r in rows if r.get("steamid") == sid and r["tick"] <= tick]
    if not player_ticks:
        return None
    snap_tick = max(player_ticks)
    if abs(tick - snap_tick) > max(2, int(match.tick_rate * 1.25)):
        return None
    frame = [r for r in rows if r["tick"] == snap_tick]
    player = next((r for r in frame if r.get("steamid") == sid), None)
    if not player:
        return None

    def distance(a, b):
        return round(((a["x"] - b["x"]) ** 2 + (a["y"] - b["y"]) ** 2) ** 0.5)

    side = (player.get("side") or "").lower()
    allies, enemies = [], []
    for other in frame:
        if other.get("steamid") == sid:
            continue
        item = {"name": other.get("name") or other.get("steamid"),
                "steamid": other.get("steamid"), "distance": distance(player, other)}
        other_side = (other.get("side") or "").lower()
        if side and other_side == side:
            allies.append(item)
        elif side and other_side and other_side != side:
            enemies.append(item)
    killer_row = next((r for r in frame if r.get("steamid") == killer), None)
    return {
        "snapshot_tick": snap_tick,
        "snapshot_age_seconds": round((tick - snap_tick) / (match.tick_rate or 64), 2),
        "x": round(player["x"], 1), "y": round(player["y"], 1),
        "yaw": player.get("yaw"), "health": player.get("health"),
        "active_weapon": weapon_label(player.get("active_weapon")) if player.get("active_weapon") else None,
        "teammates_nearby": sorted(allies, key=lambda x: x["distance"])[:3],
        "nearest_teammate_distance": min((x["distance"] for x in allies), default=None),
        "enemies_nearby": len(enemies),
        "nearest_enemy_distance": min((x["distance"] for x in enemies), default=None),
        "killer_distance": distance(player, killer_row) if killer_row else None,
        "killer_position_sampled": bool(killer_row),
    }


def _round_death_reviews(match, sid: str) -> list[dict]:
    """Explain each recorded death separately, using only kill-feed context."""
    sides = player_side_by_round(match, sid)
    awp_rounds = set(match.awp_rounds_hint.get(sid, set()))
    if match.capabilities.get("weapon", True):
        awp_rounds |= {k.round for k in match.kills if k.attacker == sid and "awp" in (k.weapon or "").lower()}
    reviews = []
    for rd in match.rounds:
        timeline = round_timeline(match, rd.num)
        for ctx in timeline:
            k = ctx.kill
            if not (k.is_duel and k.victim == sid):
                continue
            is_opening = ctx is first_duel(timeline)
            if ctx.traded:
                trade_status = "traded"
                outcome_note = "После твоей смерти зафиксирован ответный фраг."
            elif ctx.teammates_alive_before > 0:
                trade_status = "untraded"
                outcome_note = "После твоей смерти быстрый ответный фраг не зафиксирован."
            else:
                trade_status = "no_teammates_alive"
                outcome_note = "К моменту твоей смерти живых союзников уже не осталось."
            advice = (
                outcome_note + " Это описание результата, а не оценка качества твоего решения. "
                "Самостоятельный пик может быть правильным, если он решает задачу по контролю карты, "
                "информации или таймингу. Нужен разбор цели и контекста до контакта."
            )
            awp_context = rd.num in awp_rounds
            if awp_context:
                advice += (" Раунд отмечен как AWP-раунд по выстрелам/покупке/убийствам, "
                           "но оружие именно в момент смерти демка не подтверждает.")
            reviews.append({
                "round": rd.num, "tick": k.tick, "time_in_round": ctx.time_in_round,
                "map_name": match.map_name,
                "enemies_alive": ctx.ct_before if k.victim_side == "T" else ctx.t_before,
                "side": sides.get(rd.num), "killer": match.players.get(k.attacker, {}).get("name", "Неизвестный игрок"), "killer_weapon": weapon_label(k.weapon),
                "opening_death": is_opening, "teammates_alive": ctx.teammates_alive_before,
                "trade_status": trade_status, "awp_round": awp_context,
                "victim_weapon_known": False,
                "position_context": _position_context(match, sid, k.tick, rd.num, k.attacker),
                "outcome_note": outcome_note,
                "advice": advice,
            })
    return sorted(reviews, key=lambda x: (x["round"], x["tick"]))


def _infer_role_profile(match, sid: str, sides: dict, kills: list) -> dict:
    """Conservative role hints; site-side anchor labels require zone metadata we do not yet have."""
    labels = []
    confidence = "низкая"
    team = match.players.get(sid, {}).get("team")
    if team:
        teammates = [pid for pid, info in match.players.items() if info.get("team") == team]
        counts = Counter(k.attacker for k in match.kills if k.is_duel and k.attacker in teammates)
        ranked = sorted(teammates, key=lambda pid: (-counts.get(pid, 0), pid))
        if len(ranked) >= 3 and counts.get(sid, 0) >= 2:
            rank = ranked.index(sid) + 1
            if rank == 1:
                labels.append("Star")
                confidence = "средняя"
            elif rank == 2:
                labels.append("Second star")
                confidence = "средняя"

    t_kills, isolated = 0, 0
    for kill in kills:
        if sides.get(kill.round) != "T" or kill.attacker != sid:
            continue
        rd = match.round_by_num(kill.round) if kill.round is not None else None
        if not rd or rd.freeze_end_tick is None:
            continue
        elapsed = (kill.tick - rd.freeze_end_tick) / (match.tick_rate or 64)
        if elapsed < 35:
            continue
        t_kills += 1
        ctx = _position_context(match, sid, kill.tick, kill.round, None)
        if ctx and (ctx.get("nearest_teammate_distance") or 0) >= 650:
            isolated += 1
    if t_kills >= 3 and isolated / max(1, t_kills) >= 0.6:
        labels.insert(0, "Lurker")
        confidence = "средняя" if t_kills >= 5 else "низкая"

    ct_rows = [x for x in match.map_snapshots if x.get("steamid") == sid
               and sides.get(x.get("round")) == "CT"]
    ct_rounds = {x.get("round") for x in ct_rows}
    if len(ct_rounds) >= 3 and len(ct_rows) >= 12:
        xs = sorted(float(x["x"]) for x in ct_rows)
        ys = sorted(float(x["y"]) for x in ct_rows)
        mx, my = xs[len(xs)//2], ys[len(ys)//2]
        radius = sorted(((float(x["x"])-mx)**2 + (float(x["y"])-my)**2)**0.5 for x in ct_rows)
        compact_share = sum(v <= 450 for v in radius) / len(radius)
        if compact_share >= 0.7:
            labels.append("Опорник CT")
            confidence = "средняя" if len(ct_rounds) >= 5 else "низкая"

    if not labels:
        awp_rounds = set(match.awp_rounds_hint.get(sid, set()))
        awp_rounds.update(k.round for k in match.kills
                          if k.attacker == sid and k.round is not None and "awp" in (k.weapon or "").lower())
        labels.append("AWPer" if len(awp_rounds) >= 3 else "Rifler / универсал")
    caveat = "Автооценка по статистике и позиционным снимкам. Открытый/закрытый плент пока не различается: у анализатора нет надёжной разметки зон карты."
    return {"label": " · ".join(labels), "roles": labels, "confidence": confidence, "limitations": caveat}


def build_personal_stats(match, sid: str) -> dict:
    """Do not infer ADR/KAST/assists or the victim's weapon from kill events."""
    sides = player_side_by_round(match, sid)
    kills = [k for k in match.kills if k.is_duel and k.attacker == sid]
    deaths = [k for k in match.kills if k.is_duel and k.victim == sid]
    hs = sum(bool(k.headshot) for k in kills)

    by_weapon = defaultdict(lambda: {"kills": 0, "headshots": 0})
    by_class = defaultdict(lambda: {"kills": 0, "headshots": 0, "weapons": Counter()})
    by_side = defaultdict(lambda: {"kills": 0, "deaths": 0, "headshots": 0})
    for k in kills:
        w = k.weapon or "unknown"
        cls = weapon_class(w)
        by_weapon[w]["kills"] += 1
        by_weapon[w]["headshots"] += bool(k.headshot)
        by_class[cls]["kills"] += 1
        by_class[cls]["headshots"] += bool(k.headshot)
        by_class[cls]["weapons"][w] += 1
        side = sides.get(k.round)
        if side:
            by_side[side]["kills"] += 1
            by_side[side]["headshots"] += bool(k.headshot)
    for k in deaths:
        side = sides.get(k.round)
        if side:
            by_side[side]["deaths"] += 1

    opening = {"attempts": 0, "wins": 0}
    opening_by_class = defaultdict(lambda: {"attempts": 0, "wins": 0})
    for rd in match.rounds:
        tl = round_timeline(match, rd.num)
        fd = first_duel(tl)
        if fd and (fd.kill.attacker == sid or fd.kill.victim == sid):
            opening["attempts"] += 1
            won = fd.kill.attacker == sid
            opening["wins"] += int(won)
            if won:
                cls = weapon_class(fd.kill.weapon)
                opening_by_class[cls]["attempts"] += 1
                opening_by_class[cls]["wins"] += 1

    total_rounds = len(match.rounds)
    weapon_classes = {}
    for cls, v in sorted(by_class.items()):
        weapon_classes[cls] = {
            "kills": v["kills"], "headshots": v["headshots"],
            "hs_pct": round(100 * v["headshots"] / v["kills"], 1) if v["kills"] else None,
            "weapons": dict(v["weapons"].most_common()),
        }
    advice = []
    advice_text = {
        "sniper": "AWP/SSG: после выстрела заранее планируй отход или смену угла; первые контакты проверяй с поддержкой. По одним убийствам нельзя оценить точность прицеливания и промахи.",
        "rifle": "Винтовки: сравнивай свои первые контакты и размены с общей статистикой раундов; не оценивай качество стрельбы только по проценту попаданий в голову; обращай внимание на дистанцию и поддержку.",
        "pistol": "Пистолеты: отдельно разбирай раунды с пистолетным закупом; не переноси процент HS на винтовочные раунды. Для тренировки отрабатывай первые попадания на разных дистанциях.",
        "smg": "ПП: оценивай, в каких раундах и на каких дистанциях получались убийства; не делай вывод о правильности закупа только по числу фрагов.",
        "heavy": "Дробовики/пулемёты: выбирай позиции, где соперник вынужден подходить близко; число убийств само по себе не доказывает эффективность выбора оружия."
    }
    for cls, v in sorted(by_class.items(), key=lambda x: -x[1]["kills"]):
        if cls in advice_text:
            advice.append({"weapon_class": cls, "kills": v["kills"], "advice": advice_text[cls],
                           "evidence_rounds": sorted({k.round for k in kills if weapon_class(k.weapon) == cls and k.round is not None})})
    death_reviews = _round_death_reviews(match, sid)
    for review in death_reviews:
        review["improvement"] = death_improvement(review)

    # A deliberately limited impact estimate: only kill-feed and round-outcome data.
    # It is not ADR/KAST and must never be presented as a complete player rating.
    kd_component = min(1.0, (len(kills) / max(1, len(deaths))) / 1.5)
    opening_component = opening["wins"] / opening["attempts"] if opening["attempts"] else 0.5
    involvement_component = len({k.round for k in kills + deaths if k.round is not None}) / max(1, total_rounds)
    impact_score = round(100 * (0.50 * kd_component + 0.30 * opening_component + 0.20 * involvement_component))
    return {
        "role_profile": _infer_role_profile(match, sid, sides, kills),
        "impact_score": impact_score,
        "impact_basis": "Оценка только по K/D, первым дуэлям и участию в раундах; урон, ассисты, флеш-ассисты и полезность гранат не входят.",
        "weapon_advice": advice,
        "coaching_summary": build_coaching_summary(death_reviews),
        "meta_lessons": meta_lessons(),
        "death_reviews": death_reviews,
        "kills": len(kills), "deaths": len(deaths),
        "kd": round(len(kills) / len(deaths), 2) if deaths else None,
        "headshots": hs, "hs_pct": round(100 * hs / len(kills), 1) if kills else None,
        "rounds_total": total_rounds,
        "rounds_with_kill_or_death": len({k.round for k in kills + deaths if k.round is not None}),
        "kills_per_round": round(len(kills) / total_rounds, 2) if total_rounds else None,
        "opening": opening,
        "by_class": weapon_classes,
        "by_weapon": {w: {"kills": v["kills"], "headshots": v["headshots"],
                          "hs_pct": round(100 * v["headshots"] / v["kills"], 1) if v["kills"] else None}
                      for w, v in sorted(by_weapon.items(), key=lambda x: (-x[1]["kills"], x[0]))},
        "by_side": {side: dict(v) for side, v in by_side.items()},
        "limitations": [
            "ADR и точный нанесённый урон недоступны: в этой версии не загружается полный damage-датасет.",
            "KAST и ассисты не рассчитываются: kill-события не содержат полной информации об ассистах и выживании.",
            "Оружие в момент твоей смерти неизвестно; статистика оружия считает только оружие в твоих убийствах.",
            "Раунд считается активным только при зафиксированном убийстве или смерти игрока.",
            "Позиционный контекст рассчитывается по ближайшему сохранённому снапшоту; расстояние не доказывает видимость или возможность размена."
        ],
    }
