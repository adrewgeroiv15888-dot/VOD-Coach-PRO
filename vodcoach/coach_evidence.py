"""Coach links and factual captions come from the selected report, never model prose."""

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
                f"R{e['round']} · кадр {e['tick']} · kills[{e['index']}] · {action}{smoke}{flash}",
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

    while remaining and len(refs) < 3:
        i = (
            max(remaining, key=lambda i: (len(features(i) - seen), i))
            if refs
            else remaining[-1]
        )
        refs.append(i)
        remaining.remove(i)
        seen.update(features(i))
    return {
        **summary(evidence, refs, coverage=coverage, local=True, reason=reason),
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
