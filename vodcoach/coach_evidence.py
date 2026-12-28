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


def events(report):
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
    return result[:128]


def summary(evidence, refs, checks=(), *, local=False, reason=""):
    lines = [
        "Локальная проверка по DEM. Без ответа AI."
        if local
        else "Эпизоды выбраны AI. Факты взяты из DEM, упражнения — вопросы для проверки."
    ]
    if reason:
        lines.append(reason)
    links = []
    for j, i in enumerate(refs[:3]):
        e = evidence[i]
        action = "Фраг" if e["action"] == "kill" else "Гибель"
        smoke = " · фраг через дым по DEM" if e["through_smoke"] is True else ""
        flash = " · стрелявший ослеплён по DEM" if e["flash"] is True else ""
        code = (
            checks[j]
            if j < len(checks) and checks[j] in CHECKS
            else (
                "utility"
                if smoke or flash
                else "cover"
                if e["action"] == "death"
                else "angle"
            )
        )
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
    evidence = events(report)
    # Include the latest contact and a smoke event if present.
    order = sorted(
        range(len(evidence)),
        key=lambda i: (evidence[i]["through_smoke"] is True, i),
        reverse=True,
    )
    return summary(evidence, order[:3], local=True, reason=reason)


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
