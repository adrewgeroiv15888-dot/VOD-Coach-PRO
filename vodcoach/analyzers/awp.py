"""Specialised AWP coach. Works only from what the demo proves:
- an "AWP round" = a round where the player fired/bought/killed with an AWP (shots / item_events / kills.weapon);
- the demo's kill event does NOT say which weapon the VICTIM held, so deaths are "deaths in AWP rounds", never "died with the AWP"."""
from __future__ import annotations

from ..models import Evidence, Finding, Level, Match
from ..stats import prob_rate_below
from .context import first_duel, fmt_time, player_side_by_round, round_timeline

MIN_AWP_ROUNDS = 5
MIN_OPENING_EVENTS = 6


def weapon_known(match: Match) -> bool:
    return bool(match.capabilities.get("weapon", True))


def awp_rounds_of(match: Match, sid: str) -> set:
    rounds = set(match.awp_rounds_hint.get(sid, set()))
    if weapon_known(match):
        rounds |= {k.round for k in match.kills if k.attacker == sid and "awp" in k.weapon}
    return rounds


def detect_role(match: Match, sid: str) -> str:
    n = len(awp_rounds_of(match, sid))
    total = max(1, len(match.rounds))
    return "awper" if n >= MIN_AWP_ROUNDS and n / total >= 0.25 else "rifler"


def _fact(key, title, summary, **kw):
    return Finding(key=key, title=title, level=Level.FACT, confidence=1.0, category="awp", summary=summary, **kw)


def analyze_awp(match: Match, sid: str, *, sides: dict[int, str] | None = None) -> list[Finding]:
    caps = match.capabilities
    w_known = weapon_known(match)
    sources = bool(caps.get("shots") or caps.get("item_events"))
    rounds = awp_rounds_of(match, sid)
    out: list[Finding] = []
    if not rounds:
        if sources:
            return [_fact("awp_no_data", "AWP не обнаружен",
                          f"В загруженных данных нет выстрелов/покупок AWP"
                          f"{' и убийств с AWP' if w_known else ''} у этого игрока "
                          f"(shots: {'да' if caps.get('shots') else 'нет'}, item_events: {'да' if caps.get('item_events') else 'нет'}).")]
        why = ("в kills нет колонки weapon, а shots/item_events недоступны" if not w_known
               else "убийств с AWP нет, а shots/item_events недоступны, поэтому раунды с AWP без убийств определить нельзя")
        return [_fact("awp_insufficient_data", "Недостаточно данных для AWP-анализа",
                      f"Недостаточно данных: {why}. Это не значит, что игрок не играл с AWP.")]
    if not w_known:
        out.append(_fact("awp_weapon_unknown", "Ограничение AWP-анализа: оружие убийств неизвестно",
                         "В kills нет колонки weapon: AWP-раунды определены по shots/item_events, но убийства с AWP, "
                         "нестандартные убийства и выстрелы на убийство не считаются."))
    elif not sources:
        out.append(_fact("awp_detection_limit", "Ограничение точности AWP-анализа",
                         "AWP-раунды определены только по убийствам AWP; раунды, где AWP был, но убийств не было, могут быть пропущены."))
    if sides is None:
        sides = player_side_by_round(match, sid)
    awp_kills = deaths = opening_k = opening_d = untraded = tradeable = 0
    ev_death, ev_open, rounds_info = [], [], []
    for rn in sorted(rounds):
        tl = round_timeline(match, rn)
        fd = first_duel(tl)
        round_kills = round_deaths = 0
        for c in tl:
            k = c.kill
            if w_known and k.is_duel and k.attacker == sid and "awp" in k.weapon:
                awp_kills += 1
            if k.is_duel and k.attacker == sid:
                round_kills += 1
                if c is fd:
                    opening_k += 1
                    ev_open.append(Evidence(rn, k.tick, c.time_in_round, f"Первое убийство раунда в AWP-раунде на {fmt_time(c.time_in_round)}"
                                            f" (оружие: {k.weapon or 'неизвестно'})"))
            if k.victim == sid:
                deaths += 1; round_deaths += 1
                if c is fd:
                    opening_d += 1
                    ev_open.append(Evidence(rn, k.tick, c.time_in_round, f"Первым умер в AWP-раунде на {fmt_time(c.time_in_round)} "
                                            "(оружие жертвы в демке не указано)"))
                if c.tradeable:
                    tradeable += 1
                    untraded += not c.traded
                ev_death.append(Evidence(rn, k.tick, c.time_in_round,
                                         f"Смерть в AWP-раунде на {fmt_time(c.time_in_round)}"
                                         f"{', без размена' if (c.tradeable and not c.traded) else ''}"))
        rounds_info.append((rn, round_kills, round_deaths, sides.get(rn)))
    n = len(rounds)
    kills_txt = f"Убийств с AWP: {awp_kills}. " if w_known else "Убийства с AWP не считаются (нет weapon). "
    out.append(_fact("awp_summary", "Сводка по AWP-раундам",
                     (f"AWP-раундов (AWP зафиксирован по выстрелам/покупке/убийству): {n}. {kills_txt}Смертей в этих раундах: {deaths}. "
                      f"Первых убийств раунда в AWP-раундах: {opening_k}; первым умирал в AWP-раундах: {opening_d}. "
                      "Оружие в момент смерти по данным демки не подтверждается."),
                     metrics={"awp_rounds": n, "awp_kills": awp_kills if w_known else None, "deaths_in_awp_rounds": deaths,
                              "opening_kills": opening_k, "opening_deaths": opening_d}, evidence=ev_open))

    chain = []
    for rn, rk, rd, side in rounds_info:
        if rd and not rk and side:
            nxt, cur = match.econ.get((rn + 1, side)), match.econ.get((rn, side))
            if nxt and cur and cur.buy_type == "full" and nxt.buy_type in ("eco", "force"):
                chain.append(Evidence(rn, None, None,
                    f"Раунд {rn}: смерть в AWP-раунде без убийств при full-buy; в раунде {rn+1} команда на {nxt.buy_type} "
                    f"(оборудование {nxt.equipment_value}$)."))
    if chain:
        out.append(Finding(
            key="awp_loss_economy", title="Смерть в AWP-раунде без убийств → слабый закуп следующего раунда",
            level=Level.HYPOTHESIS, confidence=None, category="awp", is_issue=True,
            severity=min(0.6, 0.15 * len(chain)),
            summary=(f"{len(chain)} раз(а) ты умер в AWP-раунде без убийств, а следующий раунд команда играла эко/форс. "
                     "Была ли потеряна именно AWP и она ли стала причиной слабого закупа — демка этого не подтверждает."),
            evidence=chain,
            alternatives=["Если AWP потеряна на проигранной позиции — отдавать угол через утилити тиммейтов вместо повторного пика.",
                          "Сейв AWP, если раунд явно проигран (по счёту живых), чтобы не ломать экономику.",
                          "Проверить по VOD: держал ли ты AWP в момент смерти и был ли это быстрый перепик или контакт без информации."]))

    n_open = opening_k + opening_d
    if opening_d > opening_k:
        ev = [e for e in ev_open if e.text.startswith("Первым умер")]
        base = (f"В AWP-раундах первым в раунде ты умирал {opening_d} раз против {opening_k} первых убийств. "
                "Оружие в момент смерти демка не подтверждает.")
        p = prob_rate_below(opening_k, n_open, 0.5) if n_open >= MIN_OPENING_EVENTS else None
        if p is not None and p >= 0.8:
            out.append(Finding(
                key="awp_opening_deaths", title="В AWP-раундах чаще умираешь первым, чем открываешь раунд",
                level=Level.CONCLUSION, confidence=round(p, 3), category="awp", is_issue=True,
                severity=round(p * (1 - opening_k / n_open), 3), evidence=ev,
                summary=base + f" Вероятность, что доля твоих первых убийств среди таких событий ниже 50%: {p:.0%} (байесовская оценка по этому матчу).",
                metrics={"opening_kills": opening_k, "opening_deaths": opening_d},
                alternatives=["Играть AWP вторым контактом: информация от тиммейта/утилити, потом пик.",
                              "Брать угол после флэша тиммейта, а не широкий самостоятельный пик.",
                              "Менять позицию после каждого выстрела/информации о тебе."]))
        elif opening_d >= 3:
            out.append(Finding(
                key="awp_opening_deaths", title="В AWP-раундах чаще умираешь первым, чем открываешь раунд",
                level=Level.HYPOTHESIS, confidence=None, category="awp", is_issue=True,
                severity=min(0.6, 0.15 * (opening_d - opening_k)), evidence=ev,
                summary=base + f" Событий ({n_open}) мало для статистического вывода (нужно ≥{MIN_OPENING_EVENTS} и вероятность ≥80%) — это гипотеза.",
                metrics={"opening_kills": opening_k, "opening_deaths": opening_d},
                alternatives=["Проверить по VOD, были ли это первые пики без информации."]))
    if tradeable >= 3 and untraded / tradeable >= 0.6:
        out.append(Finding(
            key="awp_untraded_deaths", title="Смерти в AWP-раундах чаще остаются без размена", level=Level.HYPOTHESIS,
            confidence=None, category="awp", is_issue=True, severity=round(0.5 * untraded / tradeable, 3),
            summary=(f"{untraded} из {tradeable} смертей от игроков в AWP-раундах (при живых тиммейтах) остались без размена. "
                     "AWP-позиции часто изолированы намеренно — решай по VOD, оправдана ли была изоляция."),
            evidence=[e for e in ev_death if "без размена" in e.text],
            alternatives=["Согласовать с тиммейтом позицию «второго выстрела».", "Выбирать позиции с отходом и поддержкой утилити."],
            metrics={"tradeable": tradeable, "untraded": untraded}))
    if w_known and caps.get("shots") and sid in match.awp_shots and awp_kills:
        total_shots = sum(match.awp_shots[sid].values())
        out.append(_fact("awp_shots_per_kill", "Выстрелы AWP на убийство",
                         f"Выстрелов AWP: {total_shots}, убийств: {awp_kills} ({total_shots / awp_kills:.2f} выстрела на убийство).",
                         metrics={"shots": total_shots, "kills": awp_kills}))
    special = [k for k in match.kills if w_known and k.attacker == sid and k.is_duel and "awp" in k.weapon]
    if special:
        ns = sum(k.noscope for k in special); ts = sum(k.thrusmoke for k in special); wb = sum(1 for k in special if k.penetrated)
        out.append(_fact("awp_special_kills", "Нестандартные убийства AWP",
                         f"Из {len(special)} убийств AWP: без прицела {ns}, через смок {ts}, через стену {wb}."))
    return out
