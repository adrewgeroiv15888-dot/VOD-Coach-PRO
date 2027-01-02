"""Coach links and factual captions come from the selected report, never model prose."""

from itertools import pairwise
from statistics import median

from .analyzers.context import TRADE_WINDOW_S

RIFLES = {"m4a1", "m4a1_silencer", "ak47", "famas", "galilar", "aug", "sg556",
          "ak-47", "m4a4", "m4a1-s", "galil ar", "sg 553"}

CHECKS = {
    "cover": "До контакта останови запись и назови ближайшее укрытие. Проверь маршрут отхода.",
    "trade": "На кадре перед контактом проверь позиции союзников и возможность размена.",
    "utility": "Сопоставь момент контакта с событиями гранат. Проверь тайминг выхода.",
    "angle": "Сравни положение прицела до контакта и в момент выстрела.",
}


def partial(report):
    # A normal timeline v2 has no status. Compact reports can omit the
    # entire sidecar. Neither is affirmative evidence for an individual kill.
    timeline = report.get("timeline", {})
    return (
        not isinstance(timeline, dict)
        or timeline.get("unavailable") == "telemetry_sidecar"
        or ("status" in timeline and timeline["status"] not in ("complete", "ready", "ok"))
        or any(
            str(w).startswith("Не удалось загрузить телеметрию")
            for w in report.get("warnings") or []
        )
    )


def _rounds(report):
    rounds = {}
    for rd in report.get("rounds") or []:
        if not isinstance(rd, dict):
            continue
        n, start, end = (rd.get(k) for k in ("round", "start_tick", "end_tick"))
        if type(n) is int and n > 0:
            valid = type(start) is int and type(end) is int and 0 <= start < end
            rounds[n] = rd if valid and n not in rounds else None
    return rounds


def _live(k, rd, *, contact_only=False):
    # Engine.kills normally omits phase. A known live interval suffices.
    # Older reports may instead have an explicit round event but no clock.
    live = rd.get("freeze_end_tick")
    if live is not None and (type(live) is not int or not rd["start_tick"] <= live <= k["tick"] or live >= rd["end_tick"]):
        return False
    # A saved Captain link asserts only a contact at this tick. Older
    # reports can prove opposing sides without proving the live clock.
    if not contact_only and (live is None or rd.get("time_known") is False) and k.get("phase") != "round":
        return False
    if k.get("phase", "round") != "round" or k.get("teamkill") or k.get("is_duel", True) is not True:
        return False
    if "attacker_side" not in k and "victim_side" not in k:
        # A serialized Kill.is_duel proves opposition, never a specific side.
        return k.get("is_duel") is True
    return (k.get("attacker_side"), k.get("victim_side")) in (("CT", "T"), ("T", "CT"))


def _deaths(rows):
    # Same key as go_parser. Never resolve conflicting accounts by list order.
    deaths = {}
    for i, k in enumerate(rows or []):
        if not isinstance(k, dict) or type(k.get("tick")) is not int:
            continue
        key = k["tick"], str(k.get("victim"))
        if key not in deaths:
            deaths[key] = (i, k)
        elif deaths[key] and deaths[key][1] != k:
            deaths[key] = None
    return deaths


def _duels(report, *, contact_only=False):
    rounds = _rounds(report)
    sid = str(report.get("steamid") or "")
    mirrors = _deaths(report.get("kill_events"))
    result, uncertain = {}, set()
    deaths = _deaths(report.get("kills"))
    # An omitted earlier death can turn a later event into a false opening.
    for key in mirrors.keys() - deaths.keys():
        row = mirrors[key]
        if row and row[1].get("phase") == "round" and type(row[1].get("round")) is int:
            uncertain.add(row[1]["round"])
    for i, k in enumerate(report.get("kills") or []):
        if not isinstance(k, dict):
            continue
        n, t = k.get("round"), k.get("tick")
        rd = rounds.get(n) if type(n) is int else None
        if not rd or type(t) is not int or not rd["start_tick"] <= t <= rd["end_tick"]:
            continue
        attacker, victim = (str(k.get(key) or "") for key in ("attacker", "victim"))
        key = t, victim
        death = deaths.get(key)
        if not death:
            uncertain.add(n)
            continue
        if k.get("phase") in ("post", "post_round", "unassigned", "freeze"):
            continue
        live = rd.get("freeze_end_tick")
        if type(live) is int and t < live < rd["end_tick"]:
            continue
        if death[0] != i or attacker == victim or k.get("is_duel") is False or k.get("teamkill"):
            continue
        if not all(x.isdecimal() and x != "0" for x in (attacker, victim)):
            continue
        event = k
        if mirrors:
            mirror = mirrors.get(key)
            other = mirror[1] if mirror else {}
            if (other.get("phase") != "round" or other.get("round") != n
                    or str(other.get("attacker")) != attacker
                    or any(k[f] != other[f] for f in k.keys() & other.keys())):
                uncertain.add(n)
                continue
            event = {**other, **k}
        side = rd.get("player_side")
        if (not _live(event, rd, contact_only=contact_only) or
                (side in ("CT", "T") and sid in (attacker, victim)
                 and event.get("attacker_side" if sid == attacker else "victim_side", side) != side)):
            uncertain.add(n)
            continue
        result[i] = k
    return result, uncertain


def _verified(report, duels=None, *, contact_only=False):
    sid = str(report.get("steamid") or "")
    if not sid or sid == "0":
        return []
    if duels is None:
        duels, _ = _duels(report, contact_only=contact_only)
    result = []
    for i, k in duels.items():
        n, t = k["round"], k["tick"]
        attacker, victim = str(k["attacker"]), str(k["victim"])
        if sid not in (attacker, victim):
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


def event_clocks(report, events):
    """Display only. Never substitute a default rate or move a replay anchor."""
    rounds, rate = _rounds(report), report.get("tick_rate")
    result = []
    for event in events:
        n, tick = event.get("round"), event.get("tick")
        rd = (rounds.get(n) if type(n) is int else None) or {}
        live = rd.get("freeze_end_tick")
        if (type(rate) in (int, float) and 1 <= rate <= 1024 and rd.get("time_known") is not False
                and type(live) is int and type(tick) is int and rd["start_tick"] < live < rd["end_tick"]
                and live <= tick <= rd["end_tick"]):
            seconds = int((tick - live) / rate)
            result.append(f"{seconds // 60:02}:{seconds % 60:02}")
        else:
            result.append(None)
    return result


def summary(evidence, refs, checks=(), *, coverage, local=False, reason="", clocks=None):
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
        clock = clocks[i] if clocks else None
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
                f"Раунд {e['round']} · {clock or 'время неизвестно'} · {action}{smoke}{flash}",
                "Проверка · " + CHECKS[code],
            ]
        )
        links.append(e if local else {**e, "review_topic": code})
    if not links:
        lines.append("Недостаточно данных для подтверждения эпизодов выбранного игрока.")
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


def fallback(report, reason, *, cards=None):
    if cards is None:
        cards = round_reviews(report)
    evidence, coverage = selection(report)
    if partial(report):
        reason += " Телеметрия неполная. Доступны только подтверждённые события."
    # Rank the same verified sample as structured review. Preserve its reference indices.
    refs = []
    remaining = list(range(len(evidence)))
    signals = ("through_smoke", "flash")

    # A preceding personal frag provides another exact observation in a short
    # replay. Do not use an OT boundary, the final score or distance to an end.
    rate = report.get("tick_rate")
    timed = type(rate) in (int, float) and 1 <= rate <= 1024
    rounds = _rounds(report)
    earlier, sides, elapsed, groups = set(), {}, {}, {}
    for i, event in enumerate(evidence):
        n, t = event["round"], event["tick"]
        rd = rounds[n]
        sides[i] = rd.get("player_side")
        live = rd.get("freeze_end_tick")
        if not (timed and type(live) is int and rd["start_tick"] < live <= t and rd.get("time_known") is not False):
            continue
        if cards and any(
            other["round"] == n and other["action"] == "kill"
            and rate <= t - other["tick"] <= 5 * rate
            for other in evidence
        ):
            earlier.add(i)
        if sides[i] in ("CT", "T"):
            elapsed[i] = t - live
            groups.setdefault((sides[i], event["action"]), []).append(i)

    # For otherwise equivalent episodes, prefer a typical live timing for
    # this player/side/action over a systematic first- or last-round choice.
    typical = {}
    for indices in groups.values():
        # Several targets on one tick are separate links but one timing sample.
        times = {(evidence[i]["round"], evidence[i]["tick"]): elapsed[i] for i in indices}
        center = median(times.values())
        for i in indices:
            typical[i] = -abs(elapsed[i] - center)

    def priority(i):
        event = evidence[i]
        chosen = [evidence[j] for j in refs]
        return (
            all(e["round"] != event["round"] for e in chosen),
            all(e["action"] != event["action"] for e in chosen),
            sum(event[k] is True and not any(e[k] is True for e in chosen) for k in signals),
            all(e["tick"] != event["tick"] for e in chosen),
            i in earlier and earlier.isdisjoint(refs),
            sides[i] in ("CT", "T") and all(sides[j] != sides[i] for j in refs),
            typical.get(i, -float("inf")),
            -i,  # Stable source sample order only. No ordering within a tick.
        )

    while remaining and len(refs) < 3:
        i = max(remaining, key=priority)
        refs.append(i)
        remaining.remove(i)
    return {
        **summary(evidence, refs, coverage=coverage, local=True, reason=reason, clocks=event_clocks(report, evidence)),
        "facts": duel_review(report, cards=cards),
        "round_reviews": cards,
        "coverage": coverage,
    }


def matches_moment(report, finding):
    metrics = finding.get("metrics")
    if not isinstance(metrics, dict):
        return False
    ep = metrics.get("episode")
    sid = str(report["steamid"])
    n, t = finding.get("round"), metrics.get("tick")
    if (not isinstance(ep, dict) or type(n) is not int or type(t) is not int
            or type(ep.get("round")) is not int or type(ep.get("tick")) is not int):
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
    rd = _rounds(report).get(n)
    if not rd or not rd["start_tick"] <= t <= rd["end_tick"] or finding.get("steamid", sid) != sid:
        return False
    kills = [
        report["kills"][event["index"]] for event in _verified(report)
        if event["round"] == n and event["tick"] == t
    ]
    if finding.get("evidence"):
        return finding["evidence"] == [
            {**k, "source": "kills", "player": sid} for k in kills
        ]
    return bool(kills) or any(
        isinstance(e, dict) and e.get("round") == n and e.get("tick") == t and str(e.get("player")) == sid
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
    rounds = _rounds(report)

    def valid(event):
        if not isinstance(event, dict):
            return False
        n, t = event.get("round"), event.get("tick")
        rd = rounds.get(n) if type(n) is int else None
        return (rd and type(t) is int and type(rd.get("freeze_end_tick")) is int
                and rd.get("time_known") is not False
                and rd["start_tick"] <= rd["freeze_end_tick"] < rd["end_tick"]
                and rd["freeze_end_tick"] <= t <= rd["end_tick"])

    for i, shot in enumerate(report.get("shot_events") or []):
        if not valid(shot) or shot.get("event") != "weapon_fire":
            continue
        fields = shot.get("fields")
        if not isinstance(fields, dict) or str(fields.get("steamid")) != sid:
            continue
        weapon = str(fields.get("weapon")).lower().removeprefix("weapon_")
        if weapon != "awp" and weapon not in RIFLES:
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
    checked = _duels(report)
    cards = round_reviews(report, checked=checked)
    review = fallback(report, "", cards=cards)
    rate = report.get("tick_rate")
    trade_window = int(rate * TRADE_WINDOW_S) if type(rate) in (int, float) and 1 <= rate <= 1024 else None
    steps = []
    for e in review["episodes"]:
        code = ("utility" if e["through_smoke"] is True or e["flash"] is True
                else "cover" if e["action"] == "death" else "angle")
        steps.append({**e, "exercise": CHECKS[code]})
    return {**report, "local_coach": {"steps": steps, "reviews": cards, "rounds": round_evidence(report),
                                      "trade_window_ticks": trade_window,
                                      "coverage": review["coverage"], "partial": partial(report),
                                      "duel_indices": list(checked[0]), "uncertain_rounds": sorted(checked[1])}}


def _weapon_drill(kills, clock):
    """Anchor practice to a recorded personal frag, never a role or the killer's gun."""
    if not kills:
        return ""
    event = kills[-1][0]
    weapons = {str(k.get("weapon") or "").lower().removeprefix("weapon_")
               for e, k in kills if e["tick"] == event["tick"]}
    if len(weapons) != 1:
        return ""
    weapon = weapons.pop()
    if weapon == "awp":
        exercise = ("10 выходов с AWP. До выхода выбери укрытие. После выстрела уйди за него "
                    "и смени угол. Посчитай, сколько раз удалось скрыться до следующего контакта.")
    elif weapon in RIFLES:
        exercise = ("10 выходов с винтовкой против двух целей. Открой первую из-за укрытия, "
                    "затем смести угол на вторую. Посчитай попытки, где удалось поразить первую "
                    "цель до открытия второй линии.")
    else:
        return ""
    return f"{clock(event['tick'])} · {weapon.upper()}. {exercise}"


def round_reviews(report, *, checked=None):
    """All valid rounds, independently of the bounded model reference sample."""
    if partial(report):
        return []
    rounds = _rounds(report)
    duels, uncertain = checked if checked is not None else _duels(report)
    rate = report.get("tick_rate")
    if type(rate) not in (int, float) or not 1 <= rate <= 1024:
        rate = None
    groups = {}
    for e in _verified(report, duels):
        groups.setdefault(e["round"], []).append((e, report["kills"][e["index"]]))
    # Bind fatal damage to a single victim, even for simultaneous kills.
    fatal = {}
    sid = str(report.get("steamid") or "")
    for damage in report.get("damage_events") or []:
        if not isinstance(damage, dict) or damage.get("event") != "player_hurt":
            continue
        f = damage.get("fields")
        if not isinstance(f, dict):
            continue
        n, t = damage.get("round"), damage.get("tick")
        if type(n) is not int or type(t) is not int or n not in groups:
            continue
        a, v = str(f.get("attacker_steamid")), str(f.get("victim_steamid"))
        if sid not in (a, v) or type(f.get("health_after")) is not int or f["health_after"] != 0:
            continue
        key = (n, t, a, v)
        hp = f.get("health_before")
        fatal[key] = hp if key not in fatal and type(hp) is int and 0 < hp <= 100 else None

    previous, assists, opening_ticks = {}, {}, {}
    for k in duels.values():
        n, t = k["round"], k["tick"]
        attacker, victim = str(k["attacker"]), str(k["victim"])
        previous.setdefault((n, attacker), []).append(k)
        opening_ticks[n] = min(opening_ticks.get(n, t), t)
        if sid.isdecimal() and sid != "0" and sid not in (attacker, victim) and str(k.get("assister")) == sid:
            assists.setdefault(n, []).append(t)

    result = []
    for n, rd in sorted(rounds.items()):
        if not rd:
            continue
        rows = groups.get(n, [])
        live = rd.get("freeze_end_tick")
        timed = rate and type(live) is int and rd["start_tick"] < live < rd["end_tick"] and rd.get("time_known") is not False

        def clock(t, timed=timed, live=live):
            if not timed or t < live:
                return "время неизвестно"
            seconds = int((t - live) / rate)
            return f"+{seconds // 60}:{seconds % 60:02}"

        kills = [(e, k) for e, k in rows if e["action"] == "kill"]
        deaths = [e for e, _ in rows if e["action"] == "death"]
        timeline, replies = [], []
        for e, k in rows:
            action = "Фраг" if e["action"] == "kill" else "Гибель"
            weapon = str(k.get("weapon") or "").removeprefix("weapon_")[:32]
            parts = [clock(e["tick"]), action]
            if weapon and all(c.isalnum() or c in " -_" for c in weapon):
                parts.append(weapon.upper())
            hp = fatal.get((n, e["tick"], str(k["attacker"]), str(k["victim"])))
            if hp:
                subject = "у цели" if e["action"] == "kill" else "у тебя"
                parts.append(f"{subject} {hp} HP до попадания")
            if k.get("headshot") is True:
                parts.append("в голову")
            if type(k.get("penetrated")) is int and k["penetrated"] > 0:
                parts.append("с пробитием")
            if e["through_smoke"] is True:
                parts.append("через дым")
            if e["flash"] is True:
                parts.append("в ослеплении")
            timeline.append(" · ".join(parts))
            if rate and e["action"] == "kill" and k.get("is_duel") is True:
                prior = [p for p in previous.get((n, str(k["victim"])), [])
                         if 0 < e["tick"] - p["tick"] <= 5 * rate
                         and p.get("victim_side") == k.get("attacker_side") in ("CT", "T")
                         and str(p.get("victim") or "").isdecimal()
                         and str(p["victim"]) not in ("0", e["player"])]
                if prior:
                    previous_tick = max(p["tick"] for p in prior)
                    delay = (e["tick"] - previous_tick) / rate
                    replies.append(f"Гибель союзника ({clock(previous_tick)}) → твой ответный фраг "
                                   f"по тому же сопернику ({clock(e['tick'])}). Интервал {delay:.2f} с.")
        assists_in_round = sorted(assists.get(n, []))
        quick = awp = False
        if n in uncertain:
            result.append({
                "round": n, "quick": False, "awp": False,
                "reason": "Недостаточно данных для вывода о серии и первом фраге. Показаны только подтверждённые события.",
                "alternative": "", "drill": "", "replies": replies, "timeline": timeline, "uncertain": True,
                "events": [e for e, _ in rows],
            })
            continue
        if not rows:
            reason = "Нет подтверждённых фрагов или смертей. Вклад гранатами и информацией по этому признаку неизвестен."
            alternative = ""
        elif len(kills) >= 2:
            first, last = kills[0][0]["tick"], kills[-1][0]["tick"]
            span = f" за {(last-first)/rate:.2f} с" if rate and first < last else ""
            reason = f"{clock(first)} → {clock(last)} · фрагов {len(kills)}{span}."
            if rate and last > first:
                gaps = [b[0]["tick"] - a[0]["tick"] for a, b in pairwise(kills)]
                if max(gaps) > 5 * rate:
                    j = gaps.index(max(gaps))
                    reason += f" Между № {j+1} и № {j+2} прошло {gaps[j]/rate:.2f} с. Серия растянулась во времени."
            if all(str(k.get("weapon")).lower() in ("awp", "weapon_awp") for _, k in kills):
                awp = True
                reason += " Все твои подтверждённые фраги в раунде — с AWP."
                alternative = ("Если соперник уже знает линию AWP, после выстрела смести угол под прикрытием. "
                               "Если союзник держит ближний выход, можно сохранить дальнюю линию.")
            else:
                alternative = "Если второй выход открыт, после первого фрага разорви линию огня и смени угол. При поддержке можно удержать проход вдвоём."
        elif deaths and not kills:
            reason = timeline[0] + ". До гибели у тебя нет зарегистрированного фрага. Это не доказывает ошибку."
            alternative = "Если проход приходится открывать одному, дождись флешки или второго игрока для размена. При нехватке времени ожидание может стоить раунда."
        else:
            reason = timeline[0] + "."
            alternative = "Если позиция раскрыта, смени линию после фрага. При контроле соседнего угла союзником можно остаться."
        for i, (left, right) in enumerate(pairwise(kills), 1):
            if left[0]["tick"] == right[0]["tick"]:
                reason += (f" Убийства № {i} и № {i+1} записаны в одном кадре. "
                           "Число выстрелов по времени неизвестно.")
        if len(kills) >= 2 and kills[0][0]["tick"] == kills[-1][0]["tick"]:
            alternative = ("Между этими фрагами нельзя оценить смену позиции. Если после контакта "
                           "остаётся открытая линия, уйди за укрытие, чтобы сократить время под ответным огнём.")
        if kills and deaths and rate and deaths[0]["tick"] > kills[-1][0]["tick"]:
            delay = (deaths[0]["tick"] - kills[-1][0]["tick"]) / rate
            reason += f" После последнего фрага до твоей гибели прошло {delay:.2f} с."
            quick = delay <= 3
            if quick:
                alternative = "Если есть укрытие, уйди за него после фрага, чтобы сократить время под ответным огнём. Сам интервал не доказывает ошибку."
        if kills and rate and len(kills) >= 3:
            delta = (kills[2][0]["tick"] - kills[0][0]["tick"]) / rate
            if 0 < delta <= 5:
                reason += f" Первые три фрага разделяют {delta:.2f} с."
        if rows and rows[0][1].get("is_duel") is True and rows[0][0]["tick"] == opening_ticks.get(n):
            reason += (" Ты забрал соперника в момент первого фрага раунда."
                       if rows[0][0]["action"] == "kill" else " Твоя гибель пришлась на первый фраг раунда.")
        if assists_in_round:
            reason += " В DEM ты указан помощником · " + ", ".join(map(clock, assists_in_round)) + "."
        if not quick and any(e["through_smoke"] is True for e, _ in kills):
            alternative = ("DEM отмечает выстрел через дым. Если дым закрывает обзор, смести линию после выстрела, "
                           "чтобы снизить риск ответного огня по той же точке. Видимость неизвестна.")
        result.append({
            "round": n, "quick": quick, "awp": awp, "reason": reason, "alternative": alternative,
            "drill": _weapon_drill(kills, clock),
            "replies": replies, "timeline": timeline, "events": [e for e, _ in rows],
        })
    return result


def duel_review(report, n=None, tick=None, *, cards=None):
    if cards is None:
        cards = round_reviews(report)
    active = [c for c in cards if c["events"] and (n is None or c["round"] == n)]
    if not active:
        if n is not None:
            for c in cards:
                if c["round"] == n:
                    return f"Раунд {n} · " + c["reason"]
        if cards and n is None:
            return f"Учтено раундов {len(cards)}. Недостаточно данных для подтверждения фрагов или смертей игрока."
        return "Недостаточно данных для вывода о серии дуэлей."

    def frag_count(c):
        return sum(e["action"] == "kill" for e in c["events"])

    card = max(active, key=frag_count)
    rows = card["events"]
    lines = []
    if n is None:
        multi = sum(frag_count(c) >= 2 for c in active)
        lines.append(f"По событиям DEM · учтено раундов {len(cards)}. С фрагом или гибелью — {len(active)}, с двумя и более фрагами — {multi}.")
        trades = [str(c["round"]) for c in active if c["replies"]]
        if trades:
            lines.append("Ответные фраги за 5 с после гибели союзника · раунды " + ", ".join(trades) +
                         ". В этих обменах ты устранил стрелявшего соперника. Сохраняй дистанцию, с которой можешь поддержать выход.")
        fast = [str(c["round"]) for c in active if c["quick"]]
        if fast:
            lines.append("Гибель в течение 3 с после фрага · раунды " + ", ".join(fast) +
                         ". Если есть возможность, заранее оставь путь отхода. Сама гибель не доказывает ошибку.")
    count = frag_count(card)
    lines += [f"Раунд {card['round']} · подтверждено убийств {count}, смертей {len(rows)-count}.", card["reason"]]
    shared = sum(e["tick"] == tick for e in rows) > 1
    for i, (e, label) in enumerate(zip(rows, card["timeline"])):
        mark = f"Выбранное событие № {i+1} из {len(rows)} · " if tick == e["tick"] else ""
        if mark and shared:
            mark = f"Выбранный кадр · событие № {i+1} из {len(rows)} · "
        lines.append(mark + label)
    lines.extend(card["replies"])
    rate = report.get("tick_rate")
    kills = [e for e in rows if e["action"] == "kill"]
    if count > 1 and not card.get("uncertain") and type(rate) in (float, int) and 1 <= rate <= 1024:
        gaps = [(b["tick"] - a["tick"]) / rate for a, b in pairwise(kills)]
        i = gaps.index(min(gaps))
        if gaps[i] > 0:
            lines.append(f"Самая короткая пауза между убийствами № {i+1} и № {i+2} — {gaps[i]:.2f} с.")
    if card["replies"] and card["awp"]:
        lines.append("Сильная сторона — быстрый ответ после потери напарника. Поддержка с AWP сработала в обмене, но заранее согласованный выход из этого не следует.")
    if card["alternative"]:
        lines.append("Вариант решения · " + card["alternative"])
    lines.append("Время указано от конца заморозки, если он известен. Видимость, связь и намерения игроков неизвестны.")
    if card["drill"]:
        lines.append("Упражнение по DEM · " + card["drill"])
    return "\n".join(lines)
