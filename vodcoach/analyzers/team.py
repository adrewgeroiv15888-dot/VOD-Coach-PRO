"""Team-level analysis (switchable). Economy, trading, opening duels and man-advantage conversion of the player's team."""
from __future__ import annotations

from ..models import Evidence, Finding, Level, Match
from ..stats import pct
from .context import first_duel, fmt_time, player_side_by_round, round_timeline


def analyze_team(match: Match, sid: str, *, sides: dict[int, str] | None = None) -> list[Finding]:
    if sides is None:
        sides = player_side_by_round(match, sid)
    out: list[Finding] = []
    by_buy: dict[str, list] = {}
    anti_eco_losses, anti_eco_total = [], 0
    adv_total, adv_lost = 0, []
    opening = {"T": [0, 0], "CT": [0, 0]}
    trades = {"T": [0, 0], "CT": [0, 0]}  # [traded, tradeable deaths]
    pistol = []
    for rd in match.rounds:
        side = sides.get(rd.num)
        if side is None or rd.winner_side is None:
            continue
        enemy = "CT" if side == "T" else "T"
        won = rd.winner_side == side
        e_my, e_en = match.econ.get((rd.num, side)), match.econ.get((rd.num, enemy))
        if e_my:
            by_buy.setdefault(e_my.buy_type, []).append((rd.num, won))
            if e_my.buy_type == "pistol":
                pistol.append((rd.num, won))
        if e_my and e_en and e_my.buy_type == "full" and e_en.buy_type == "eco":
            anti_eco_total += 1
            if not won:
                anti_eco_losses.append(Evidence(rd.num, None, None,
                    f"Раунд {rd.num} проигран на full-buy ({e_my.equipment_value}$) против эко ({e_en.equipment_value}$)."))
        tl = round_timeline(match, rd.num)
        fd = first_duel(tl)
        if fd is not None:
            opening[side][1] += 1
            opening[side][0] += fd.kill.attacker_side == side
        best_adv, adv_tick = 0, None
        for c in tl:
            if c.kill.victim_side == side:
                trades[side][1] += c.tradeable
                trades[side][0] += c.tradeable and c.traded
            mine = c.t_before if side == "T" else c.ct_before
            theirs = c.ct_before if side == "T" else c.t_before
            if c.kill.victim_side == enemy:
                mine_after, theirs_after = mine, theirs - 1
                if mine_after - theirs_after > best_adv:
                    best_adv, adv_tick = mine_after - theirs_after, c
        if best_adv >= 2:
            adv_total += 1
            if not won:
                adv_lost.append(Evidence(rd.num, adv_tick.kill.tick, adv_tick.time_in_round,
                    f"Раунд {rd.num} проигран, хотя на {fmt_time(adv_tick.time_in_round)} был перевес +{best_adv}."))

    if by_buy:
        parts = []
        for bt in ("pistol", "eco", "force", "full"):
            if bt in by_buy:
                w = sum(1 for _, x in by_buy[bt] if x)
                parts.append(f"{bt}: {w}/{len(by_buy[bt])} ({pct(w, len(by_buy[bt]))})")
        out.append(Finding(key="team_buy_winrate", title="Победы команды по типам закупа", level=Level.FACT,
                           confidence=1.0, category="team", summary="; ".join(parts),
                           metrics={bt: [sum(1 for _, x in v if x), len(v)] for bt, v in by_buy.items()}))
    if anti_eco_total:
        out.append(Finding(
            key="team_anti_eco", title="Игра full-buy против эко", level=Level.FACT, confidence=1.0, category="team",
            summary=f"Проиграно {len(anti_eco_losses)} из {anti_eco_total} раундов full-buy против эко.",
            evidence=anti_eco_losses, is_issue=bool(anti_eco_losses), severity=min(0.9, 0.3 * len(anti_eco_losses)),
            alternatives=["Играть против эко компактно, без одиночных пиков за оружием.", "Не разбегаться: эко-команда выигрывает за счёт индивидуальных рискованных контактов."] if anti_eco_losses else []))
    for side in ("T", "CT"):
        w, n = opening[side]
        if n:
            out.append(Finding(key=f"team_opening:{side}", title=f"Первые убийства команды за {side}", level=Level.FACT,
                               confidence=1.0, category="team", side=side,
                               summary=f"Команда получила первое убийство в {w} из {n} раундов за {side} ({pct(w, n)}).",
                               metrics={"won": w, "total": n}))
        tr, td = trades[side]
        if td:
            out.append(Finding(key=f"team_trade:{side}", title=f"Размены команды за {side}", level=Level.FACT,
                               confidence=1.0, category="team",
                               summary=f"Из {td} смертей команды при живых тиммейтах размен состоялся в {tr} ({pct(tr, td)}).",
                               side=side, metrics={"traded": tr, "tradeable": td}))
    if adv_total:
        conv = adv_total - len(adv_lost)
        if adv_lost:
            out.append(Finding(
                key="team_man_advantage", title="Нереализованный перевес +2 и больше", level=Level.HYPOTHESIS,
                confidence=None, category="team", is_issue=True, severity=min(0.9, 0.25 * len(adv_lost)),
                summary=(f"Перевес +2 и больше был в {adv_total} раундах, выиграно {conv} ({pct(conv, adv_total)}). "
                         "Причины проигрыша (постплант, ретейк, потеря позиции) в данных этого MVP не определяются — нужна проверка в VOD."),
                evidence=adv_lost, metrics={"rounds": adv_total, "converted": conv},
                alternatives=["Замедлиться при перевесе: не форсировать контакты, играть время.",
                              "Разобрать конкретные раунды: кто пикал первым и была ли утилити."]))
        else:
            out.append(Finding(key="team_man_advantage", title="Реализация перевеса +2 и больше", level=Level.FACT,
                               confidence=1.0, category="team", summary=f"Перевес +2 и больше был в {adv_total} раундах — все выиграны."))
    return out
