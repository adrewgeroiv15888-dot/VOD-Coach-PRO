"""Individual analysis: opening duels, trading, early deaths. Works for any role."""
from __future__ import annotations

from ..models import Evidence, Finding, Level, Match
from ..stats import pct, prob_a_greater_b, prob_rate_below
from .context import first_duel, fmt_time, player_side_by_round, round_timeline

MIN_OPENING = 6
MIN_TRADEABLE = 8
EARLY_S = 20.0


def analyze_duels(match: Match, sid: str, *, sides: dict[int, str] | None = None) -> list[Finding]:
    if sides is None:
        sides = player_side_by_round(match, sid)
    findings: list[Finding] = []
    opening = {"T": [], "CT": []}   # (round, won, ctx)
    deaths = {"T": [], "CT": []}    # KillCtx of player's deaths
    mate_deaths = {"T": [], "CT": []}

    for rd in match.rounds:
        side = sides.get(rd.num)
        if side is None:
            continue
        tl = round_timeline(match, rd.num)
        if not tl:
            continue
        fd = first_duel(tl)  # first real player-vs-player kill; suicides / world kills do not hide it
        if fd is not None:
            if fd.kill.attacker == sid:
                opening[side].append((rd.num, True, fd))
            elif fd.kill.victim == sid:
                opening[side].append((rd.num, False, fd))
        for c in tl:
            k = c.kill
            if not c.is_duel:
                continue  # suicides, world damage and team kills are neither duels nor tradeable deaths
            if k.victim == sid:
                deaths[side].append(c)
            elif k.victim_side == side and k.victim:
                mate_deaths[side].append(c)

    for side in ("T", "CT"):
        att = opening[side]
        if not att:
            continue
        wins = sum(1 for _, w, _ in att if w)
        ev = [Evidence(r, c.kill.tick, c.time_in_round,
                       f"{'Выиграл' if w else 'Проиграл'} первый дуэль на {fmt_time(c.time_in_round)} "
                       f"({c.kill.weapon or 'оружие неизвестно'}{', хедшот' if c.kill.headshot else ''})")
              for r, w, c in att]
        findings.append(Finding(
            key=f"opening_duels_stat:{side}", title=f"Первые дуэли за {side}", level=Level.FACT, confidence=1.0,
            category="duels", side=side, evidence=ev,
            summary=f"Участвовал в {len(att)} первых убийствах раунда за {side}: выиграно {wins} ({pct(wins, len(att))}).",
            metrics={"attempts": len(att), "wins": wins}))
        if len(att) >= MIN_OPENING:
            p_low = prob_rate_below(wins, len(att), 0.5)
            if p_low >= 0.8:
                findings.append(Finding(
                    key=f"opening_duels_weak:{side}", title=f"Проигрыш первых дуэлей за {side}",
                    level=Level.CONCLUSION, confidence=round(p_low, 3), category="duels", side=side, is_issue=True,
                    severity=round(p_low * (1 - wins / len(att)), 3), evidence=ev,
                    summary=(f"{wins} из {len(att)} первых дуэлей выиграно. Вероятность того, что твой реальный показатель "
                             f"в таких дуэлях ниже 50% (байесовская оценка по этому матчу): {p_low:.0%}. "
                             "50% — это точка равновесия, т.к. в каждом первом дуэле ровно один победитель."),
                    alternatives=["Брать первый контакт только с флэш-поддержкой или вместе с тиммейтом, готовым к размену.",
                                  "Сменить роль на информационную: отдать первый контакт другому игроку.",
                                  "Проверить по VOD, был ли это широкий пик без предварительной информации/утилити (гипотеза, демка этого не доказывает)."],
                    metrics={"attempts": len(att), "wins": wins}))

        # trades: player's tradeable deaths vs teammates' tradeable deaths
    for side in ("T", "CT"):
        mine = [c for c in deaths[side] if c.tradeable]
        mates = [c for c in mate_deaths[side] if c.tradeable]
        if not mine:
            continue
        untraded = [c for c in mine if not c.traded]
        m_untr = sum(1 for c in mates if not c.traded)
        ev = [Evidence(c.kill.round, c.kill.tick, c.time_in_round,
                       f"Смерть на {fmt_time(c.time_in_round)} без размена; живых тиммейтов в момент смерти: {c.teammates_alive_before}")
              for c in untraded]
        findings.append(Finding(
            key=f"untraded_deaths_stat:{side}", title=f"Смерти без размена за {side}", level=Level.FACT, confidence=1.0,
            category="trading", side=side, evidence=ev,
            summary=(f"Из {len(mine)} смертей, когда у тебя были живые тиммейты, без размена (5.25 c) осталось {len(untraded)} "
                     f"({pct(len(untraded), len(mine))}). У тиммейтов: {m_untr} из {len(mates)} ({pct(m_untr, len(mates))})."),
            metrics={"tradeable_deaths": len(mine), "untraded": len(untraded),
                     "mates_tradeable": len(mates), "mates_untraded": m_untr}))
        if len(mine) >= MIN_TRADEABLE and len(mates) >= MIN_TRADEABLE:
            p = prob_a_greater_b(len(untraded), len(mine), m_untr, len(mates))
            if p >= 0.85:
                findings.append(Finding(
                    key=f"untraded_deaths_high:{side}", title=f"Тебя разменивают реже, чем тиммейтов ({side})",
                    level=Level.CONCLUSION, confidence=round(p, 3), category="trading", side=side, is_issue=True,
                    severity=round(p * len(untraded) / len(mine), 3), evidence=ev,
                    summary=(f"Доля твоих смертей без размена выше, чем у тиммейтов в этом же матче "
                             f"(вероятность {p:.0%}). Демка не говорит ПОЧЕМУ — см. альтернативы и гипотезу."),
                    alternatives=["Играть ближе к тиммейту на контактах, чтобы его выстрел успевал за 5 секунд.",
                                  "Синхронизировать вход: вход через флэш/смок вместе, а не одиночный пик.",
                                  "Если ты играешь изолированную позицию намеренно (лёрк, лейт-ротации), это ожидаемо — оцени, окупает ли она себя по информации."],
                    metrics={"tradeable_deaths": len(mine), "untraded": len(untraded)}))

    # early deaths (hypothesis-level; needs known in-round time)
    for side in ("T", "CT"):
        ds = deaths[side]
        timed = [c for c in ds if c.time_in_round is not None]
        if len(timed) < MIN_OPENING:
            continue
        early = [c for c in timed if c.time_in_round <= EARLY_S]
        if len(early) / len(timed) >= 0.4:
            unk = len(ds) - len(timed)
            findings.append(Finding(
                key=f"early_deaths:{side}", title=f"Много смертей в первые {int(EARLY_S)} с за {side}",
                level=Level.HYPOTHESIS, confidence=None, category="timing", side=side, is_issue=True,
                severity=round(len(early) / len(timed) * 0.5, 3),
                summary=(f"{len(early)} из {len(timed)} смертей от игроков за {side} произошли в первые {int(EARLY_S)} с после конца заморозки"
                         + (f" (ещё {unk} без известного времени не учтены)" if unk else "")
                         + ". Это факт; объяснение (агрессивный дефолт, пик по инфо, предсказуемый тайминг) — гипотеза. Порог 40% — эвристика проекта."),
                evidence=[Evidence(c.kill.round, c.kill.tick, c.time_in_round, f"Смерть на {fmt_time(c.time_in_round)}") for c in early],
                alternatives=["Сместить первый контакт позже или играть через утилити.", "Проверить по VOD, не повторяется ли один и тот же тайминг/позиция."],
                metrics={"early": len(early), "deaths_with_time": len(timed)}))
    return findings
