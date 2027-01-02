"""Player-centric match statistics derived only from events present in the demo."""
from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict

from .coaching import build_coaching_summary, death_improvement, meta_lessons
from .context import first_duel, player_side_by_round, round_timeline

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


def _snapshot_tick(row):
    return int(row.get("tick") or 0)


def _position_context(match, sid: str, tick: int, round_num: int, killer: str | None) -> dict | None:
    """Find the player's last fresh sample and all players at that exact tick."""
    snapshots = match.map_snapshots
    index = getattr(match, "_position_context_index", None)
    if index is None or index[0] is not snapshots or index[1] != len(snapshots):
        # A report asks about a few contacts. Keep one list of references per
        # round instead of grouping every tick and sorting every player's rows.
        by_round = defaultdict(list)
        for row in snapshots:
            if row.get("steamid"):
                by_round[row.get("round")].append(row)
        for rows in by_round.values():
            rows.sort(key=_snapshot_tick)  # stable, never reorder the source
        index = match._position_context_index = (snapshots, len(snapshots), by_round)

    rows = index[2].get(round_num)
    if not rows:
        return None
    end = bisect_right(rows, tick, key=_snapshot_tick)
    oldest = tick - max(2, int(match.tick_rate * 1.25))
    # A more recent tick can lack this player. Walk only the freshness window.
    for i in range(end - 1, -1, -1):
        player = rows[i]
        snap_tick = _snapshot_tick(player)
        if snap_tick < oldest:
            return None
        if str(player["steamid"]) == str(sid):
            break
    else:
        return None
    start = bisect_left(rows, snap_tick, 0, i, key=_snapshot_tick)
    stop = bisect_right(rows, snap_tick, i, end, key=_snapshot_tick)
    frame = rows[start:stop]

    def distance(a, b):
        return round(((a["x"] - b["x"]) ** 2 + (a["y"] - b["y"]) ** 2) ** 0.5)

    side = (player.get("side") or "").lower()
    allies, enemies = [], []
    for other in frame:
        if other.get("steamid") == sid or other.get("is_alive") is False:
            continue
        item = {"name": other.get("name") or other.get("steamid"),
                "steamid": other.get("steamid"), "distance": distance(player, other)}
        other_side = (other.get("side") or "").lower()
        if side and other_side == side:
            allies.append(item)
        elif side and other_side and other_side != side:
            enemies.append(item)
    killer_row = next((row for row in frame
                        if row.get("steamid") == killer and row.get("is_alive") is not False), None)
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


def _round_death_reviews(match, sid: str, sides: dict[int, str]) -> list[dict]:
    """Explain each recorded death separately, using only kill-feed context."""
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
            mine_before = ctx.t_before if k.victim_side == "T" else ctx.ct_before
            enemy_before = ctx.ct_before if k.victim_side == "T" else ctx.t_before
            clock_before = f"{int(max(0.0, 115.0 - ctx.time_in_round)) // 60:02d}:{int(max(0.0, 115.0 - ctx.time_in_round)) % 60:02d}" if ctx.time_in_round is not None else "время неизвестно"
            advice = (
                f"{clock_before}: до контакта было {mine_before} игроков своей стороны против {enemy_before} соперников. "
                + "Это описание результата эпизода, а не готовый вердикт о качестве решения. "
                + outcome_note
                + " Самостоятельный пик может быть правильным, если он давал пространство или информацию; это нужно проверить по позиции и задаче."
            )
            awp_context = rd.num in awp_rounds
            if awp_context:
                advice += (" Раунд отмечен как AWP-раунд по выстрелам/покупке/убийствам, "
                           "но оружие именно в момент смерти демка не подтверждает.")
            round_won = bool(rd.winner_side and rd.winner_side == k.victim_side)
            earlier_kill = any(x.is_duel and x.attacker == sid and x.tick < k.tick for x in match.kills if x.round == rd.num)
            # A clean label needs several positive facts. An error label needs several independent
            # warning signals; no-trade or no-teammates alone never decides the category.
            if ctx.traded and round_won and earlier_kill:
                review_category = "Без ошибок"
                review_category_reason = "Есть ответный фраг, игрок ранее принёс убийство, команда выиграла раунд."
            elif (not is_opening and ctx.teammates_alive_before > 0 and not ctx.traded
                  and mine_before > enemy_before and not earlier_kill
                  and rd.winner_side == k.attacker_side):
                review_category = "Ошибка"
                review_category_reason = "Предварительный сигнал: смерть не в первом контакте, команда имела численный перевес, размена и личного фрага до смерти нет, раунд проигран. Проверь цель выхода, информацию, позиции, utility и бомбу."
            else:
                review_category = "Спорный момент"
                review_category_reason = "Данных недостаточно для уверенного вердикта; исход размена и число живых не оцениваются отдельно от контекста."
            clock_time = None
            if ctx.time_in_round is not None:
                remaining_seconds = max(0.0, 115.0 - ctx.time_in_round)
                clock_time = f"{int(remaining_seconds) // 60:02d}:{int(remaining_seconds) % 60:02d}"
            reviews.append({
                "review_category": review_category, "review_category_reason": review_category_reason,
                "round": rd.num, "tick": k.tick, "time_in_round": ctx.time_in_round,
                "clock_time": clock_time,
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
    team = match.players.get(sid, {}).get("match_team") or match.players.get(sid, {}).get("team")
    if team:
        teammates = [pid for pid, info in match.players.items() if (info.get("match_team") or info.get("team")) == team]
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




def _round_clutches(match, number, timeline):
    """Map each observed last player in a live 1vX to their side."""
    roster = {}
    for event in match.item_events:
        if event.get("event") == "round_buy" and event.get("round") == number:
            fields = event["fields"]
            if fields.get("steamid") and fields.get("side") in ("T", "CT"):
                roster[str(fields["steamid"])] = fields["side"]
    found = {}
    dead = set()
    for ctx in timeline:
        kill = ctx.kill
        # A duel identifies the survivor even in older demos without buy data.
        if kill.is_duel:
            for pid, side in ((kill.attacker, kill.attacker_side), (kill.victim, kill.victim_side)):
                own, enemy = (ctx.t_before, ctx.ct_before) if side == "T" else (ctx.ct_before, ctx.t_before)
                if own == 1 and enemy > 0 and pid not in dead:
                    found[pid] = side
        dead.add(kill.victim)
        roster.pop(kill.victim, None)
        for side, before, opponents in (("T", ctx.t_before, ctx.ct_before), ("CT", ctx.ct_before, ctx.t_before)):
            if kill.victim_side == side and before == 2 and opponents > 0:
                remaining = [pid for pid, team in roster.items() if team == side]
                if len(remaining) == 1:
                    found[remaining[0]] = side
    return found


def _derived_clutch_wins(match, pid: str) -> int:
    return sum(
        _round_clutches(match, rd.num, round_timeline(match, rd.num)).get(pid) == rd.winner_side
        for rd in match.rounds if rd.winner_side
    )


def _belongs_to(match, sid, steamid, name):
    explicit = str(steamid or "").strip()
    if explicit and explicit != "0":
        return explicit == str(sid)
    label = str(name or "").strip().casefold()
    return bool(label) and [str(pid) for pid, row in match.players.items()
                            if str(row.get("name") or "").strip().casefold() == label] == [str(sid)]


def _team_contribution(match, sid: str, sid_sides: dict[int, str]) -> dict:
    """Split one 100-point team pool across the selected player's demo team.
    Weights use only facts currently present in the demo; ADR/assists/utility value are not fabricated."""
    team_name = match.players.get(sid, {}).get("match_team") or match.players.get(sid, {}).get("team")
    roster = [pid for pid, info in match.players.items()
              if team_name and (info.get("match_team") or info.get("team")) == team_name]
    if not roster:
        for pid in match.players:
            other_sides = sid_sides if pid == sid else player_side_by_round(match, pid)
            common_round = next((rd.num for rd in match.rounds
                                 if sid_sides.get(rd.num) and other_sides.get(rd.num)), None)
            if common_round is not None and sid_sides[common_round] == other_sides[common_round]:
                roster.append(pid)
    if sid not in roster:
        roster.append(sid)
    stats = {}
    for pid in roster:
        pk = [k for k in match.kills if k.is_duel and k.attacker == pid]
        pd = [k for k in match.kills if k.is_duel and k.victim == pid]
        assists = sum(1 for k in match.kills if k.is_duel and k.assister == pid)
        opening_wins = opening_attempts = 0
        for rd in match.rounds:
            fd = first_duel(round_timeline(match, rd.num))
            if fd and (fd.kill.attacker == pid or fd.kill.victim == pid):
                opening_attempts += 1
                opening_wins += int(fd.kill.attacker == pid)
        official = match.display_stats(pid)
        kills = int(official.get("kills") if official.get("kills") is not None else len(pk))
        deaths = int(official.get("deaths") if official.get("deaths") is not None else len(pd))
        assists = int(official.get("assists") if official.get("assists") is not None else assists)
        opening_wins = int(official.get("opening_kills") if official.get("opening_kills") is not None else opening_wins)
        opening_deaths = int(official.get("opening_deaths") or 0)
        opening_attempts = max(opening_attempts, opening_wins + opening_deaths)
        utility_damage_known = official.get("utility_damage") is not None
        utility_damage = float(official.get("utility_damage") or 0)
        utility_damage_taken_known = official.get("utility_damage_taken") is not None
        utility_damage_taken = float(official.get("utility_damage_taken") or 0)
        player_name = match.players.get(pid, {}).get("name") or pid
        trajectory_throws = sum(
            1 for g in match.grenade_trajectories
            if _belongs_to(match, pid, g.get("thrower_steamid"), g.get("player"))
        )
        utility_throws_known = official.get("utility_throws") is not None or bool(match.capabilities.get("grenades"))
        utility_throws = int(official.get("utility_throws") or 0) if official.get("utility_throws") is not None else trajectory_throws
        enemies_flashed_known = official.get("enemies_flashed") is not None
        enemies_flashed = int(official.get("enemies_flashed") or 0)
        flash_assists_known = official.get("flash_assists") is not None
        flash_assists = int(official.get("flash_assists") or 0)
        clutches_won_known = official.get("clutches_won") is not None or bool(match.kills and any(rd.winner_side for rd in match.rounds))
        clutches_won = int(official.get("clutches_won")) if official.get("clutches_won") is not None else _derived_clutch_wins(match, pid)
        traded_deaths = int(official.get("traded_deaths") or 0)
        # One shared team pool. Include combat, openings, utility, clutch and traded-death value;
        # ordinary deaths have a small cost, never an automatic tactical verdict.
        weight = max(0.25, kills * 3.0 + assists * 1.25 + opening_wins * 1.5
                     + opening_attempts * 0.35 + utility_damage * 0.02
                     + enemies_flashed * 0.35 + clutches_won * 2.0
                     + traded_deaths * 0.75 - deaths * 0.35)
        stats[pid] = {"name": player_name, "utility_throws": utility_throws,
                      "kills": kills, "deaths": deaths, "assists": assists,
                      "opening_wins": opening_wins, "opening_attempts": opening_attempts,
                      "utility_damage": round(utility_damage, 1) if utility_damage_known else None,
                      "utility_damage_taken": round(utility_damage_taken, 1) if utility_damage_taken_known else None,
                      "enemies_flashed": enemies_flashed,
                      "flash_assists": flash_assists, "clutches_won": clutches_won, "weight": weight,
                      "utility_damage_known": utility_damage_known,
                      "utility_damage_taken_known": utility_damage_taken_known,
                      "utility_throws_known": utility_throws_known,
                      "enemies_flashed_known": enemies_flashed_known, "flash_assists_known": flash_assists_known,
                      "clutches_won_known": clutches_won_known}
    total = sum(x["weight"] for x in stats.values()) or 1.0
    ordered = sorted(stats.items(), key=lambda item: (-item[1]["weight"], item[1]["name"].lower()))
    distribution = []
    assigned = 0.0
    for index, (pid, item) in enumerate(ordered):
        points = round(100.0 * item["weight"] / total, 1) if index < len(ordered) - 1 else round(100.0 - assigned, 1)
        assigned += points
        distribution.append({"steamid": pid, "name": item["name"], "points": points,
                             "kills": item["kills"], "deaths": item["deaths"],
                             "opening_wins": item["opening_wins"],
                             "opening_attempts": item["opening_attempts"], "assists": item["assists"],
                             "utility_damage": item["utility_damage"], "utility_damage_taken": item["utility_damage_taken"],
                             "utility_throws": item["utility_throws"], "enemies_flashed": item["enemies_flashed"], "flash_assists": item["flash_assists"],
                             "utility_damage_known": item["utility_damage_known"],
                             "utility_damage_taken_known": item["utility_damage_taken_known"],
                             "utility_throws_known": item["utility_throws_known"],
                             "enemies_flashed_known": item["enemies_flashed_known"], "flash_assists_known": item["flash_assists_known"],
                             "clutches_won_known": item["clutches_won_known"],
                             "clutches_won": item["clutches_won"]})
    own = next((x for x in distribution if x["steamid"] == sid), None)
    return {"team_name": team_name, "team_pool": 100, "players": distribution,
            "player_points": own["points"] if own else None,
            "basis": "100 командных баллов распределены пропорционально фрагам, ассистам, первым дуэлям, полезности гранат, флешам и выигранным клатчам; смерти учитываются с небольшим весом. ADR как средний урон не даёт отдельный бонус, чтобы не считать один и тот же урон дважды."}


def build_personal_stats(match, sid: str, *, sides: dict[int, str] | None = None) -> dict:
    """Do not infer ADR/KAST/assists or the victim's weapon from kill events."""
    official_stats = match.display_stats(sid)
    if sides is None:
        sides = player_side_by_round(match, sid)
    kills = [k for k in match.kills if k.is_duel and k.attacker == sid]
    deaths = [k for k in match.kills if k.is_duel and k.victim == sid]
    board = official_stats.get("scoreboard") or {}
    score_kills = board.get("kills", len(kills))
    all_deaths = board.get("deaths", sum(k.victim == sid for k in match.kills))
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
    # The Go parser supplies exact per-player participation. Legacy/synthetic Match
    # objects without it fall back to the full match round count rather than guessing
    # participation from sparse kills or sampled positions.
    rounds_played_value = official_stats.get("rounds_played")
    total_damage_hint = official_stats.get("total_damage")
    try:
        total_damage_hint = float(total_damage_hint) if total_damage_hint is not None else None
        if total_damage_hint is not None and (not math.isfinite(total_damage_hint) or total_damage_hint < 0):
            total_damage_hint = None
    except (TypeError, ValueError):
        total_damage_hint = None
    try:
        played_rounds = int(rounds_played_value) if rounds_played_value is not None else total_rounds
    except (TypeError, ValueError):
        played_rounds = total_rounds
    # A zero ADR alongside positive recorded damage means the parser aggregate is incomplete.
    if played_rounds <= 0 and total_damage_hint and total_damage_hint > 0:
        played_rounds = total_rounds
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
    death_reviews = _round_death_reviews(match, sid, sides)
    for review in death_reviews:
        review["improvement"] = death_improvement(review)

    # Derive round situations from the actual kill timeline; do not infer them from generic rules.
    trade_kills = traded_deaths = untraded_deaths = 0
    clutch_rounds = set()
    clutch_wins = 0
    multikill_rounds = 0
    for rd in match.rounds:
        timeline = round_timeline(match, rd.num)
        clutch_side = _round_clutches(match, rd.num, timeline).get(sid)
        if clutch_side:
            clutch_rounds.add(rd.num)
            clutch_wins += int(rd.winner_side == clutch_side)
        my_kills = 0
        for ctx in timeline:
            kill = ctx.kill
            if kill.attacker == sid and kill.is_duel:
                my_kills += 1
                if ctx.trade_kill:
                    trade_kills += 1
            if kill.victim == sid and kill.is_duel:
                if ctx.traded:
                    traded_deaths += 1
                else:
                    untraded_deaths += 1
        if my_kills >= 2:
            multikill_rounds += 1

    official_stats = match.display_stats(sid)
    utility_rows = [
        g for g in match.grenade_trajectories
        if match.capabilities.get("grenades")
        and _belongs_to(match, sid, g.get("thrower_steamid"), g.get("player"))
    ]
    utility_throw_events = []
    for event in match.raw_events:
        if event.get("event") != "weapon_fire":
            continue
        fields = event.get("fields") or {}
        weapon = str(fields.get("weapon") or fields.get("weapon_name") or "").lower().removeprefix("weapon_")
        if not any(token in weapon for token in ("flash", "smoke", "hegrenade", "molotov", "incendiary", "decoy")):
            continue
        thrower_id = fields.get("user_steamid") or fields.get("player_steamid") or fields.get("steamid")
        thrower_name = str(fields.get("user_name") or fields.get("player_name") or fields.get("name") or "").strip().casefold()
        if _belongs_to(match, sid, thrower_id, thrower_name):
            utility_throw_events.append({"round": event.get("round"), "type": weapon})
    utility_count_rows = utility_rows if utility_rows else utility_throw_events
    utility_by_type = Counter(str(g.get("type") or "grenade").lower() for g in utility_count_rows)
    utility_rounds = len({g.get("round") for g in utility_count_rows if g.get("round") is not None})
    if official_stats.get("utility_rounds_with_throws") is not None:
        utility_rounds = int(official_stats.get("utility_rounds_with_throws") or 0)
    utility_throws_known = official_stats.get("utility_throws") is not None or bool(match.capabilities.get("grenades") or utility_throw_events)
    utility_throws = int(official_stats.get("utility_throws") or 0) if official_stats.get("utility_throws") is not None else len(utility_count_rows)
    utility_damage_known = official_stats.get("utility_damage") is not None
    utility_damage = int(official_stats.get("utility_damage") or 0)
    utility_damage_taken_known = official_stats.get("utility_damage_taken") is not None
    utility_damage_taken = int(official_stats.get("utility_damage_taken") or 0)
    enemies_flashed_known = official_stats.get("enemies_flashed") is not None
    enemies_flashed = int(official_stats.get("enemies_flashed") or 0)
    flash_assists_known = official_stats.get("flash_assists") is not None
    flash_assists = int(official_stats.get("flash_assists") or 0)
    utility_available = bool(utility_throws_known or utility_damage_known or utility_damage_taken_known or enemies_flashed_known or flash_assists_known)
    situations = {
        "opening_duels": opening["attempts"], "opening_wins": opening["wins"],
        "trade_kills": trade_kills, "traded_deaths": traded_deaths,
        "untraded_deaths": untraded_deaths, "multikill_rounds": multikill_rounds,
        "clutch_rounds": len(clutch_rounds), "clutch_wins": clutch_wins,
        "clutch_round_numbers": sorted(clutch_rounds),
    }
    utility = {
        "available": utility_available,
        "utility_damage_source": "parser_stats" if utility_damage_known else "unavailable",
        "throws": utility_throws, "rounds_with_throws": utility_rounds,
        "throws_source": "parser_stats" if official_stats.get("utility_throws") is not None else "trajectories" if utility_rows else "weapon_fire" if utility_throw_events else "unavailable",
        "utility_damage": utility_damage if utility_damage_known else None, "utility_damage_known": utility_damage_known,
        "utility_damage_taken": utility_damage_taken if utility_damage_taken_known else None, "utility_damage_taken_known": utility_damage_taken_known,
        "enemies_flashed": enemies_flashed, "enemies_flashed_known": enemies_flashed_known,
        "flash_assists": flash_assists, "flash_assists_known": flash_assists_known,
        "trajectories_available": bool(match.capabilities.get("grenades")),
        "by_type": dict(utility_by_type),
        "rounds": sorted({g.get("round") for g in utility_rows if g.get("round") is not None}),
    }

    # Prefer official parser ADR. Fall back only to explicitly attributed damage events.
    adr = None
    try:
        if official_stats.get("adr") is not None:
            value = float(official_stats["adr"])
            adr = round(value, 1) if math.isfinite(value) and value >= 0 else None
    except (TypeError, ValueError):
        adr = None
    if adr == 0 and total_damage_hint is not None and total_damage_hint > 0:
        adr = None
    adr_from_parser = adr is not None
    damage_total = 0.0
    damage_rows = 0
    first_start = min((rd.start_tick for rd in match.rounds), default=0)
    for event in match.damage_events:
        if event.get("tick") is not None and event["tick"] < first_start:
            continue
        fields = event.get("fields") or {}
        attacker = (fields.get("attacker_steamid") or fields.get("attackerSteamID")
                    or fields.get("attacker") or fields.get("attacker_id") or fields.get("attackerid"))
        attacker_name = (fields.get("attacker_name") or fields.get("attackerName")
                         or fields.get("attacker_player_name") or fields.get("player_name"))
        if not _belongs_to(match, sid, attacker, attacker_name):
            continue
        if str(fields.get("victim_steamid")) == str(sid):
            continue
        attacker_side = fields.get("attacker_side")
        victim_side = fields.get("victim_side")
        if attacker_side and victim_side and str(attacker_side).upper() == str(victim_side).upper():
            continue
        amount = (fields.get("dmg_health") if fields.get("dmg_health") is not None
                  else fields.get("dmg_health_taken") if fields.get("dmg_health_taken") is not None
                  else fields.get("damage_health") if fields.get("damage_health") is not None
                  else fields.get("health_damage") if fields.get("health_damage") is not None
                  else fields.get("damage"))
        try:
            value = float(amount)
        except (TypeError, ValueError):
            continue
        if math.isfinite(value) and value > 0:
            damage_total += value
            damage_rows += 1
    if not board and adr == 0 and damage_total > 0:
        adr = None
        adr_from_parser = False
    if adr is None and damage_rows and played_rounds > 0:
        adr = round(damage_total / played_rounds, 1)
    # Prefer individually attributed enemy player_hurt events when present: they
    # allow friendly-fire exclusion and auditable damage totals. Use the parser's
    # aggregate only when the event stream is unavailable/incomplete.
    if adr is None and not damage_rows and total_damage_hint is not None and total_damage_hint > 0 and played_rounds > 0:
        adr = round(total_damage_hint / played_rounds, 1)
        adr_from_parser = True

    audit = official_stats.get("damage_audit")
    event_total = audit["live_hp"] if audit else round(damage_total, 1) if damage_rows else None
    if audit and event_total is None and not board:
        adr = None
        adr_from_parser = False
    # A team shares one 100-point pool; the selected player's points are their share.
    team_contribution = _team_contribution(match, sid, sides)
    impact_score = team_contribution.get("player_points")
    return {
        "role_profile": _infer_role_profile(match, sid, sides, kills),
        "impact_score": impact_score,
        "adr": adr,
        "adr_status": ("not_calculated" if not played_rounds else "unavailable") if adr is None
                      else "complete" if adr_from_parser and rounds_played_value else "partial",
        # Keep the numerator and assists from the same source as the displayed ADR.
        # Combat totals can differ from CS2 scoring (including post-round hits).
        "damage_total": board["total_damage"] if board else event_total,
        "event_damage_total": event_total,
        # Preserve native in-round counters before display_stats overlays the final board.
        "event_kills": match.player_stats.get(sid, {}).get("kills"),
        "event_deaths": match.player_stats.get(sid, {}).get("deaths"),
        "event_assists": match.player_stats.get(sid, {}).get("assists"),
        "scoreboard_tick": board.get("scoreboard_tick"),
        "damage_events_used": damage_rows,
        "adr_source": ("scoreboard" if board else "parser_stats" if adr_from_parser else
                       "player_hurt" if adr is not None else "unavailable"),
        "impact_basis": team_contribution["basis"],
        "team_contribution": team_contribution,
        "utility": utility,
        "situations": situations,
        "weapon_advice": advice,
        "coaching_summary": build_coaching_summary(death_reviews),
        "meta_lessons": meta_lessons(),
        "death_reviews": death_reviews,
        "kills": score_kills, "deaths": all_deaths, "assists": official_stats.get("assists"),
        "kd": round(score_kills / all_deaths, 2) if all_deaths else None,
        "headshots": hs, "hs_pct": round(100 * hs / len(kills), 1) if kills else None,
        "rounds_total": total_rounds,
        "rounds_played": played_rounds,
        "rounds_with_kill_or_death": len({k.round for k in kills + deaths if k.round is not None}),
        "kills_per_round": round(len(kills) / total_rounds, 2) if total_rounds else None,
        "opening": opening,
        "by_class": weapon_classes,
        "by_weapon": {w: {"kills": v["kills"], "headshots": v["headshots"],
                          "hs_pct": round(100 * v["headshots"] / v["kills"], 1) if v["kills"] else None}
                      for w, v in sorted(by_weapon.items(), key=lambda x: (-x[1]["kills"], x[0]))},
        "by_side": {side: dict(v) for side, v in by_side.items()},
        "limitations": [
            "ADR табло использует Damage и число сыгранных раундов. Боевой ADR не включает урон после исхода раунда.",
            "KAST учитывает убийство, помощь, выживание или размен за 5,25 с. Ассист за ослепление не прибавляется повторно.",
            "Оружие в момент твоей смерти неизвестно; статистика оружия считает только оружие в твоих убийствах.",
            "Раунд считается активным только при зафиксированном убийстве или смерти игрока.",
            "Позиционный контекст рассчитывается по ближайшему сохранённому снапшоту; расстояние не доказывает видимость или возможность размена."
        ],
    }
