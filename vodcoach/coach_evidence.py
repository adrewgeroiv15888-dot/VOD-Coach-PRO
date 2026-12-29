"""Coach links and factual captions come from the selected report, never model prose."""

from itertools import pairwise

CHECKS = {
    "cover": "До контакта останови запись и назови ближайшее укрытие. Проверь маршрут отхода.",
    "trade": "На кадре перед контактом проверь позиции союзников и возможность размена.",
    "utility": "Сопоставь момент контакта с событиями гранат. Проверь тайминг выхода.",
    "angle": "Сравни положение прицела до контакта и в момент выстрела.",
}


def partial(report):
    timeline = report.get("timeline") or {}
    return (
        not isinstance(timeline, dict)
        or timeline.get("status") in ("partial", "unavailable")
        or any(
            str(w).startswith("Не удалось загрузить телеметрию")
            for w in report.get("warnings") or []
        )
    )


def _verified(report):
    sid = str(report.get("steamid") or "")
    if not sid or sid == "0":
        return []
    rounds = {}
    for rd in report.get("rounds") or []:
        if not isinstance(rd, dict):
            continue
        n, start, end = (rd.get(k) for k in ("round", "start_tick", "end_tick"))
        if all(type(x) is int for x in (n, start, end)) and n > 0 and 0 <= start < end:
            rounds[n] = (start, end) if n not in rounds else None
    result = []
    for i, k in enumerate(report.get("kills") or []):
        if not isinstance(k, dict):
            continue
        n, t = k.get("round"), k.get("tick")
        if type(n) is not int or type(t) is not int or not rounds.get(n):
            continue
        start, end = rounds[n]
        attacker, victim = (str(k.get(key) or "") for key in ("attacker", "victim"))
        if not start <= t <= end or sid not in (attacker, victim) or attacker == victim:
            continue
        if not all(x.isdecimal() and x != "0" for x in (attacker, victim)):
            continue
        smoke = k.get("thrusmoke")
        flash = k.get("attackerblind") if attacker == sid else None
        result.append(
            {
                "source": "kills",
                "index": i,
                "round": n,
                "tick": t,
                "player": sid,
                "action": "kill" if attacker == sid else "death",
                "through_smoke": smoke if type(smoke) is bool else "unknown",
                "flash": flash if type(flash) is bool else "unknown",
                "visibility": "unknown",
                "geometry": "unknown",
            }
        )
    return sorted(result, key=lambda e: (e["round"], e["tick"], e["index"]))


def _spread(rows, count):
    if len(rows) <= count:
        return rows
    if count <= 1:
        return rows[-1:] if count else []
    return [rows[i * (len(rows) - 1) // (count - 1)] for i in range(count)]


def selection(report):
    """Keep the original kills index even when the source is out of order."""
    rows = _verified(report)
    latest = {e["round"]: e for e in rows}
    limit = 128
    chosen = {}
    if len(rows) > limit:
        # Keep both ends and the last example of each signal and outcome.
        for e in (rows[0], rows[-1]):
            chosen[e["index"]] = e
        for key, value in (
            ("through_smoke", True),
            ("flash", True),
            ("action", "kill"),
            ("action", "death"),
        ):
            e = next((e for e in reversed(rows) if e[key] == value), None)
            if e:
                chosen[e["index"]] = e
        covered = {e["round"] for e in chosen.values()}
        for pool in ([e for n, e in latest.items() if n not in covered], rows):
            remaining = [e for e in pool if e["index"] not in chosen]
            for e in _spread(remaining, limit - len(chosen)):
                chosen[e["index"]] = e
        sample = [e for e in rows if e["index"] in chosen]
    else:
        sample = rows
    return sample, {
        "eligible_events": len(rows),
        "sampled_events": len(sample),
        "eligible_rounds": len(latest),
        "sampled_rounds": len({e["round"] for e in sample}),
    }


def events(report):
    return selection(report)[0]


def summary(evidence, refs, checks=(), *, coverage, local=False, reason=""):
    lines = [
        "Локальная проверка по DEM. Без ответа AI."
        if local
        else "Эпизоды выбраны AI. Факты взяты из DEM, упражнения — вопросы для проверки."
    ]
    lines.append(
        f"Выборка из доступных событий игрока · {coverage['sampled_events']} из {coverage['eligible_events']}. "
        f"Раунды с такими событиями · {coverage['sampled_rounds']} из {coverage['eligible_rounds']}."
    )
    if reason:
        lines.append(reason)
    links = []
    for j, i in enumerate(refs[:3]):
        e = evidence[i]
        action = "Фраг" if e["action"] == "kill" else "Гибель"
        smoke = " · фраг через дым по DEM" if e["through_smoke"] is True else ""
        flash = " · стрелявший ослеплён по DEM" if e["flash"] is True else ""
        if local:
            code = (
                "utility"
                if smoke or flash
                else "cover"
                if e["action"] == "death"
                else "angle"
            )
        else:
            code = checks[j]
        lines.extend(
            [
                f"Раунд {e['round']} · {action}{smoke}{flash}",
                "Проверка · " + CHECKS[code],
            ]
        )
        links.append(e)
    if not links:
        lines.append("Нет выбранных эпизодов с проверенной привязкой к игроку.")
    lines.append(
        "Видимость, точная геометрия и намерения неизвестны. Без отметки DEM дым и ослепление не подтверждены."
    )
    return {
        "text": "\n\n".join(lines),
        "episodes": links,
        "references": list(refs[:3]),
        "local": local,
        "cache_hit": False,
    }


def fallback(report, reason):
    evidence, coverage = selection(report)
    if partial(report):
        reason += " Телеметрия неполная. Доступны только подтверждённые события."
    # Greedily add distinct signals and outcomes after the final contact.
    remaining = list(range(len(evidence)))
    refs = []
    seen = set()

    def features(i):
        e = evidence[i]
        return {e["action"]} | {k for k in ("through_smoke", "flash") if e[k] is True}

    series = {}
    for i, event in enumerate(evidence):
        if event["action"] == "kill":
            series.setdefault(event["round"], []).append(i)
    best = max(series.values(), key=len, default=[])


    while remaining and len(refs) < 3:
        i = (
            max(remaining, key=lambda i: (len(features(i) - seen), i))
            if refs
            else remaining[-1]
        )
        if not partial(report) and len(refs) == 1 and len(best) >= 2 and best[-1] in remaining:
            i = best[-1]
        refs.append(i)
        remaining.remove(i)
        seen.update(features(i))
    return {
        **summary(evidence, refs, coverage=coverage, local=True, reason=reason),
        "facts": duel_review(report),
        "coverage": coverage,
    }


def matches_moment(report, finding):
    metrics = finding.get("metrics")
    if not isinstance(metrics, dict):
        return False
    ep = metrics.get("episode")
    sid = str(report["steamid"])
    n, t = finding.get("round"), metrics.get("tick")
    if not isinstance(ep, dict) or type(n) is not int or type(t) is not int:
        return False
    if (ep.get("player"), ep.get("round"), ep.get("tick"), metrics.get("steamid")) != (
        sid,
        n,
        t,
        sid,
    ):
        return False
    if report.get("analysis_version") != finding.get("analysis_version"):
        return False
    if not any(
        r.get("round") == n
        and r.get("start_tick", t + 1) <= t <= r.get("end_tick", t - 1)
        for r in report.get("rounds", [])
    ):
        return False
    kills = [
        k
        for k in report.get("kills", [])
        if k.get("round") == n
        and k.get("tick") == t
        and sid in (str(k.get("attacker")), str(k.get("victim")))
    ]
    if finding.get("evidence"):
        return finding["evidence"] == [
            {**k, "source": "kills", "player": sid} for k in kills
        ]
    return bool(kills) or any(
        e.get("round") == n and e.get("tick") == t and str(e.get("player")) == sid
        for key in ("observations", "postplants", "decisions", "error_timeline")
        for e in report.get(key) or []
    )


def round_evidence(report):
    """Weapon use and positional hypotheses are independent, per live round."""
    import math

    if partial(report):
        return {}
    sid = str(report.get("steamid") or "")
    if not sid or sid == "0":
        return {}
    result = {}
    rounds = {}
    for rd in report.get("rounds") or []:
        if not isinstance(rd, dict):
            continue
        n, start, live, end = (rd.get(k) for k in ("round", "start_tick", "freeze_end_tick", "end_tick"))
        if all(type(x) is int for x in (n, start, live, end)) and n > 0 and 0 <= start <= live < end:
            rounds[n] = rd if n not in rounds else None

    def valid(event):
        if not isinstance(event, dict):
            return False
        n, t = event.get("round"), event.get("tick")
        rd = rounds.get(n) if type(n) is int else None
        return rd and type(t) is int and rd["freeze_end_tick"] <= t <= rd["end_tick"]

    rifles = {"m4a1", "m4a1_silencer", "ak47", "famas", "galilar", "aug", "sg556",
              "ak-47", "m4a4", "m4a1-s", "galil ar", "sg 553"}
    for i, shot in enumerate(report.get("shot_events") or []):
        if not valid(shot) or shot.get("event") != "weapon_fire":
            continue
        fields = shot.get("fields")
        if not isinstance(fields, dict) or str(fields.get("steamid")) != sid:
            continue
        weapon = str(fields.get("weapon")).lower().removeprefix("weapon_")
        if weapon != "awp" and weapon not in rifles:
            continue
        row = result.setdefault(str(shot["round"]), {})
        if not row.get("weapon") or (weapon == "awp" and row["weapon"]["name"] != "awp"):
            row["weapon"] = {"name": weapon, "tick": shot["tick"], "source": "shot_events", "index": i}

    # A CT moving a long distance after the plant is a candidate for review,
    # never proof of a role, destination, or intent.
    rate = report.get("tick_rate")
    if type(rate) not in (int, float) or not 1 <= rate <= 1024:
        return result
    plants = {}
    for event in report.get("bomb_events") or []:
        if valid(event) and event.get("event_type") == "planted":
            n = event["round"]
            if rounds[n].get("player_side") == "CT":
                plants[n] = min(plants.get(n, event["tick"]), event["tick"])
    if not plants:
        return result
    samples = {}
    for snap in report.get("map_snapshots") or []:
        if not isinstance(snap, dict) or str(snap.get("steamid")) != sid or not valid(snap):
            continue
        n, t = snap["round"], snap["tick"]
        if n not in plants or snap.get("side") != "CT" or snap.get("is_alive") is not True:
            continue
        if not all(type(snap.get(k)) in (int, float) and abs(snap[k]) < 100000 for k in ("x", "y")):
            continue
        for offset in (0, 8):
            target = plants[n] + offset * rate
            if target - rate / 4 <= t <= target and t > samples.get((n, offset), {}).get("tick", -1):
                samples[n, offset] = snap
    for n, plant_tick in plants.items():
        first, last = samples.get((n, 0)), samples.get((n, 8))
        if first and last:
            distance = round(math.hypot(first["x"] - last["x"], first["y"] - last["y"]))
            if distance >= 800:
                result.setdefault(str(n), {})["position"] = {
                    "hypothesis": "rotator", "source": "map_snapshots", "distance": distance,
                    "start": first["tick"], "end": last["tick"], "plant": plant_tick,
                }
    return result


def desktop_report(report):
    """View-only local plan. Never save derived links or request a provider."""
    if not isinstance(report, dict):
        return report
    review = fallback(report, "")
    steps = []
    for e in review["episodes"]:
        k = report["kills"][e["index"]]
        if k.get("is_duel") is False:
            continue
        code = ("utility" if e["through_smoke"] is True or e["flash"] is True
                else "cover" if e["action"] == "death" else "angle")
        steps.append({**e, "exercise": CHECKS[code]})
    return {**report, "local_coach": {"steps": steps, "rounds": round_evidence(report),
                                      "coverage": review["coverage"], "partial": partial(report)}}


def duel_review(report, n=None, tick=None):
    """Describe only saved live duels. A kill is not proof of first contact or visibility."""
    groups = {}
    for e in _verified(report):
        k = report["kills"][e["index"]]
        if (n is not None and e["round"] != n) or k.get("phase") not in (None, "round"):
            continue
        if k.get("is_duel") is False or k.get("teamkill"):
            continue
        groups.setdefault(e["round"], []).append(e)
    if not groups or partial(report):
        return "Недостаточно данных для вывода о серии дуэлей."
    counts = {r: sum(e["action"] == "kill" for e in rows) for r, rows in groups.items()}
    lines = []
    if n is None:
        multi = sum(k >= 2 for k in counts.values())
        lines.append(f"По событиям DEM · раундов с убийством или смертью игрока — {len(groups)}, "
                     f"с двумя и более убийствами — {multi}.")
        n = max(counts, key=counts.get)
    rows = groups[n]
    kills = [e for e in rows if e["action"] == "kill"]
    deaths = [e for e in rows if e["action"] == "death"]
    lines.append(f"Раунд {n} · убийств {len(kills)}, смертей {len(deaths)}.")
    if tick is not None:
        for i, e in enumerate(rows):
            if e["tick"] == tick:
                action = "убийство" if e["action"] == "kill" else "смерть"
                lines.append(f"Выбранное событие — {action}, № {i+1} из {len(rows)} в этой серии.")
                if e["through_smoke"] is True:
                    lines.append("DEM отмечает выстрел через дым. Видимость неизвестна.")
    rate = report.get("tick_rate")
    if len(kills) >= 2:
        lines.append("Сильная сторона этого раунда — серия результативных дуэлей.")
        if type(rate) in (float, int) and rate > 0:
            gaps = [(b["tick"] - a["tick"]) / rate for a, b in pairwise(kills)]
            i = gaps.index(min(gaps))
            if gaps[i] == 0:
                lines.append(f"Убийства № {i+1} и № {i+2} записаны в одном кадре. "
                             "По времени нельзя установить число выстрелов. Проверь взаимное положение целей.")
            else:
                lines.append(f"Самая короткая пауза между убийствами № {i+1} и № {i+2} — {gaps[i]:.2f} с. "
                             "На повторе проверь, пришлось ли переносить прицел или соперники вышли в один угол.")
        if all(str(report["kills"][e["index"]].get("weapon")).lower() == "awp" for e in kills):
            lines.append("Все убийства в этом раунде — с AWP. На повторе сравни позиции перед первым и последним фрагом.")
            lines.append("Тренировка · 10 выходов с AWP. Считай попытки, где после выстрела успел уйти за укрытие до повторного выхода.")
        else:
            lines.append("Тренировка · повтори смену двух целей 10 раз. Отметь, сколько раз остановился перед обоими выстрелами.")
    if deaths:
        if kills and deaths[0]["tick"] > kills[-1]["tick"]:
            lines.append("После последнего убийства ты погиб. Проверь, был ли путь в укрытие до следующего контакта.")
        else:
            lines.append("Перед гибелью проверь, мог ли союзник выйти на тот же угол. Если нет, найди точку для совместного выхода.")
        lines.append("Смерть сама по себе не доказывает ошибку.")
    elif len(kills) == 1:
        lines.append("После фрага проверь, какая линия открылась команде. На стоп-кадре назови безопасный отход и следующий угол.")
    return "\n".join(lines)
