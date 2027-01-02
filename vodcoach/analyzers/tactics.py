"""Player-centred tactical evidence. Positions are retrospective, spotting is not LOS."""

from bisect import bisect_right
from collections import defaultdict
from math import atan2, degrees, dist, isfinite

from .context import TRADE_WINDOW_S
from .observations import GRENADES
from .trade_line import assess, trade_line


def xyz(p):
    coords = tuple(p.get(k) for k in ("x", "y", "z"))
    if all(isinstance(v, (int, float)) and isfinite(v) for v in coords):
        return coords


def angle(a, b, target):
    def bearing(p):
        return degrees(atan2(p["y"] - target["y"], p["x"] - target["x"]))

    return round(abs((bearing(a) - bearing(b) + 180) % 360 - 180))


def tactical_episodes(report):
    sid, rate = report.get("steamid"), report.get("tick_rate")
    if not sid or not isinstance(rate, (int, float)) or not isfinite(rate) or rate <= 0:
        return []
    frames = defaultdict(lambda: defaultdict(dict))
    for p in report.get("map_snapshots") or []:
        if isinstance(p.get("tick"), int) and p.get("steamid"):
            frames[p.get("round")][p["tick"]][p["steamid"]] = p
    result = []
    for rd in report.get("rounds") or []:
        n = rd.get("round")
        if (n in frames or report.get("blind_events")) and rd.get("player_side") in (
            "CT",
            "T",
        ):
            result.extend(_round(report, rd, frames[n], sid, rate))
    assess(report, result)
    return sorted(result, key=lambda e: (e["round"], e["tick"], e["kind"]))


def _round(report, rd, frames, sid, rate):
    n, side = rd["round"], rd["player_side"]
    start, end = rd.get("freeze_end_tick") or rd["start_tick"], rd["end_tick"]
    times = sorted(t for t in frames if start <= t <= end)
    episodes = []

    def events(key):
        return sorted(
            (
                e
                for e in report.get(key) or []
                if e.get("round") == n
                and isinstance(e.get("tick"), int)
                and start <= e["tick"] <= end
                and e.get("phase", "round") == "round"
            ),
            key=lambda e: e["tick"],
        )

    flashes = events("blind_events")
    kills = events("kills")
    deaths = {}
    for k in kills:
        if k.get("victim"):
            deaths.setdefault(k["victim"], k["tick"])

    def living(t, at):
        return {
            s: p
            for s, p in frames[t].items()
            if p.get("is_alive") is True
            and p.get("side") in ("T", "CT")
            and deaths.get(s, end + 1) >= at
            and xyz(p)
        }

    def emit(
        kind,
        title,
        tick,
        sample,
        people,
        facts,
        conclusion,
        review,
        *,
        first=None,
        last=None,
    ):
        me = frames.get(sample, {}).get(sid, {})
        if kind == "flash" and (
            me.get("is_alive") is not True
            or me.get("side") != side
            or deaths.get(sid, end + 1) <= tick
        ):
            me = {}
        episodes.append(
            {
                "kind": kind,
                "title": title,
                "round": n,
                "tick": tick,
                "player": sid,
                "side": side,
                "start": max(
                    start, (first if first is not None else tick) - round(4 * rate)
                ),
                "end": min(end, (last if last is not None else tick) + round(4 * rate)),
                "participants": list(dict.fromkeys([sid, *people])),
                "evidence": {"sample_tick": sample, **facts},
                "context": {
                    "weapon": me.get("active_weapon"),
                    "flash_active": me.get("flash_active"),
                    "money": me.get("money"),
                    "own_buy": rd.get("own_buy"),
                    "enemy_buy": rd.get("enemy_buy"),
                    "role": report.get("role_used"),
                },
                "conclusion": conclusion,
                "hypothesis": review,
                "confidence": "high" if sample == tick else "medium",
            }
        )

    duels = [
        k
        for k in kills
        if k.get("is_duel") is not False
        and {k.get("attacker_side"), k.get("victim_side")} == {"CT", "T"}
    ]
    for i, k in enumerate(duels):
        t = k["tick"]
        idx = bisect_right(times, t - 1) - 1
        if idx < 0 or t - times[idx] > rate / 4:
            continue
        sample = times[idx]
        live = living(sample, t)
        me = live.get(sid)
        if not me or me["side"] != side:
            continue
        allies = [s for s, p in live.items() if p["side"] == side and s != sid]
        enemies = [s for s, p in live.items() if p["side"] != side]
        a, v = k.get("attacker"), k.get("victim")
        if (
            a not in live
            or v not in live
            or live[a]["side"] != k["attacker_side"]
            or live[v]["side"] != k["victim_side"]
        ):
            continue
        own, opp = len(allies) + 1, len(enemies)
        complete = (
            len(frames[sample]) == 10
            and all(
                sum(p.get("side") == team for p in frames[sample].values()) == 5
                for team in ("T", "CT")
            )
            and all(
                isinstance(p.get("is_alive"), bool) and (not p["is_alive"] or xyz(p))
                for p in frames[sample].values()
            )
        )
        counts = {"own_alive": own, "enemy_alive": opp} if complete else {}
        if (
            complete
            and v in allies
            and not any(o["tick"] == t and o is not k for o in kills)
            and own == 2
            and opp >= 1
            and deaths.get(sid, end + 1) > t
        ):
            emit(
                "clutch",
                "Остался один",
                t,
                sample,
                [v, a],
                {"versus": opp},
                f"После потери напарника — 1 против {opp}.",
                "Хватало ли времени на отдельные дуэли или имело смысл сохранить оружие?",
            )
        if (
            complete
            and v in allies + [sid]
            and own == opp + 1
            and not any(o["tick"] == t and o is not k for o in kills)
        ):
            emit(
                "parity",
                "Потеря численного перевеса",
                t,
                sample,
                [v, a],
                counts,
                f"До контакта {own} против {opp}, после — равенство.",
                "Можно ли было удержать преимущество совместной позицией?",
            )
        if sid not in (a, v):
            continue
        enemy = v if sid == a else a
        target = live[enemy]
        nearest = min(allies, key=lambda s: dist(xyz(me), xyz(live[s])), default=None)
        people = [enemy]
        facts = {
            **counts,
            "enemy": enemy,
            "killer": a,
            "victim": v,
            "source": "kills",
            "through_smoke": k.get("thrusmoke"),
            "visibility": "unknown",
            "penetrated": k.get("penetrated"),
            "spotted": None
            if target.get("spotted_by") is None
            else sid in target["spotted_by"],
        }
        if nearest:
            people.append(nearest)
            facts.update(
                nearest=nearest, distance=round(dist(xyz(me), xyz(live[nearest])))
            )
        if sid == v:
            # Keep the original nearest-player field for saved reports and clients.
            # Select allies before looking at who actually traded the kill.
            for ally in allies:
                if deaths.get(ally, end + 1) <= t:
                    continue
                line = trade_line(live[ally], target, report.get("smoke_effects"), n, sample)
                line["ally"] = ally
                for event in reversed(flashes):
                    fields = event.get("fields") or {}
                    if fields.get("victim_steamid") != ally or event["tick"] > t:
                        continue
                    duration = fields.get("duration")
                    flash_end = event.get("end_tick")
                    if flash_end is None and type(duration) in (int, float) and isfinite(duration):
                        flash_end = event["tick"] + round(rate * duration)
                    if type(flash_end) is int and t < flash_end:
                        line["blind_tick"] = event["tick"]
                    break
                if ally == nearest:
                    facts["trade_line"] = line
                else:
                    facts.setdefault("other_trade_lines", []).append(line)
            response = next(
                (
                    o
                    for o in duels[i + 1 :]
                    if o["victim"] == enemy
                    and o.get("attacker_side") == side
                    and o.get("attacker") not in (None, "", "0", sid, enemy)
                    and 0 < o["tick"] - t <= rate * TRADE_WINDOW_S
                ),
                None,
            )
            if response:
                people.append(response["attacker"])
                facts.update(
                    trader=response["attacker"],
                    trade_tick=response["tick"],
                    trade_s=round((response["tick"] - t) / rate, 2),
                )
            inventory = [
                g.strip()
                for g in (me.get("inventory") or "").split(",")
                if g.strip().lower() in GRENADES
            ]
            if inventory:
                facts["grenades"] = inventory
            text = (
                f"Размен через {facts['trade_s']} с."
                if response
                else f"Ответного убийства за {TRADE_WINDOW_S:g} с не найдено."
            )
            emit(
                "support",
                "Поддержка при смерти",
                t,
                sample,
                people,
                facts,
                text,
                "Был ли безопасный угол для размена? Хватало ли времени на гранату?"
                if inventory
                else "Мог ли напарник выйти на ту же линию без лишнего риска?",
                last=facts.get("trade_tick"),
            )
        elif i == 0:
            emit(
                "opening",
                "Первый фраг",
                t,
                sample,
                people,
                facts,
                "Игрок выиграл первую дуэль раунда.",
                "Как команда использовала освободившееся пространство?",
            )
        else:
            emit(
                "contact",
                "Выигранный контакт",
                t,
                sample,
                people,
                facts,
                "Зафиксирован фраг в ходе раунда.",
                "Был ли после контакта путь отхода?",
            )

    # Require consecutive known samples. Gaps and unreported masks reset the sequence.
    last_seen, previous, paired = {}, None, set()
    plant = next(
        (
            e
            for e in events("bomb_events")
            if e.get("event_type") == "planted" and xyz(e)
        ),
        None,
    )
    if plant and xyz(plant) != (0, 0, 0):
        # The plant location is retrospective evidence, not prior player knowledge.
        pt = plant["tick"]
        for offset in (-5, 0, 5):
            idx = bisect_right(times, pt + offset * rate) - 1
            if idx < 0 or pt + offset * rate - times[idx] > rate / 4:
                continue
            sample = times[idx]
            group = living(sample, sample)
            if (
                sid not in group
                or len(frames[sample]) != 10
                or group[sid]["side"] != side
            ):
                continue
            if any(
                p.get("is_alive") is None or (p["is_alive"] and not xyz(p))
                for p in frames[sample].values()
            ):
                continue
            nearby = [s for s, p in group.items() if dist(xyz(p), xyz(plant)) <= 700]
            team = sum(group[s]["side"] == side for s in nearby)
            gap = round(dist(xyz(group[sid]), xyz(plant)))
            dz = round(group[sid]["z"] - plant["z"])
            emit(
                "site",
                "Распределение у точки установки",
                sample,
                sample,
                nearby,
                {
                    "plant_tick": pt,
                    "site": plant.get("site"),
                    "distance": gap,
                    "vertical_delta": dz,
                    "near_allies": team,
                    "near_enemies": len(nearby) - team,
                    "radius": 700,
                    "offset_s": round((sample - pt) / rate, 2),
                },
                f"В радиусе 700 ед. от бомбы — своих {team}, соперников {len(nearby) - team}. До точки {gap} ед. Разница высот игрока и бомбы {dz:+d} ед.",
                "Какие подходы оставались открыты? Позиции известны при просмотре демки, контроль и видимость не подтверждены.",
            )
    else:
        plant = None
    for flash in flashes:
        fields = flash.get("fields") or {}
        target = fields.get("victim_steamid")
        duration = fields.get("duration")
        tick = flash["tick"]
        idx = bisect_right(times, tick) - 1
        if (
            fields.get("attacker_steamid") != sid
            or not target
            or target == "0"
            or isinstance(duration, bool)
            or not isinstance(duration, (int, float))
            or not isfinite(duration)
            or duration <= 0
        ):
            continue
        # player_blind identifies the thrower even after death. Snapshots only
        # enrich this event and are never evidence of the thrower's position.
        sample = times[idx] if idx >= 0 and tick - times[idx] <= rate / 4 else None
        victim_side = frames.get(sample, {}).get(target, {}).get("side")
        if target == sid:
            victim_side = side
        elif victim_side not in ("CT", "T"):
            victim_side = None
        friend = victim_side == side if victim_side else None
        hit = next(
            (
                k
                for k in duels
                if k["victim"] == target
                and k["attacker_side"] == side
                and tick <= k["tick"] <= tick + duration * rate
            ),
            None,
        )
        emit(
            "flash",
            {
                True: "Флешка · своя команда",
                False: "Флешка · соперник",
                None: "Флешка · сторона цели неизвестна",
            }[friend],
            tick,
            sample,
            [target] + ([hit["attacker"]] if hit else []),
            {
                "victim": target,
                "thrower": sid,
                "victim_side": victim_side,
                "duration_s": duration,
                "kill_tick": hit["tick"] if hit else None,
                "friendly": friend,
            },
            f"Эффект на {round(duration, 2)} с."
            + (
                " В этом интервале команда убила цель. Вклад флешки в убийство не установлен."
                if hit
                else ""
            ),
            "Совпал ли выход с действием флешки? Длительность не показывает степень ослепления.",
            last=round(tick + duration * rate),
        )
    approach = None
    for t in times:
        if previous is None or t - previous > rate / 4:
            last_seen.clear()
            approach = None
        previous_sample = previous if previous is not None else t
        previous = t
        live = living(t, t)
        me = live.get(sid)
        if not me or me["side"] != side:
            last_seen.clear()
            approach = None
            continue
        for enemy in list(last_seen):
            if enemy not in live or live[enemy].get("spotted_by") is None:
                del last_seen[enemy]
        for enemy, target in live.items():
            observers = target.get("spotted_by") or []
            if target["side"] == side or sid not in observers:
                continue
            then = last_seen.get(enemy)
            last_seen[enemy] = t
            if (
                then is not None
                and previous_sample > then
                and 0.5 * rate <= t - then <= 4 * rate
            ):
                delta = round(dist(xyz(me), xyz(frames[then][sid])))
                emit(
                    "recontact",
                    "Повторная отметка соперника",
                    t,
                    t,
                    [enemy],
                    {
                        "previous_tick": then,
                        "gap_s": round((t - then) / rate, 2),
                        "displacement": delta,
                    },
                    f"Между отметками одного соперника смещение игрока {delta} ед.",
                    "Повторялся ли выход на прежний угол? Отметка сама по себе этого не доказывает.",
                    first=then,
                )
            for teammate in observers:
                if (
                    teammate == sid
                    or teammate not in live
                    or live[teammate]["side"] != side
                    or (enemy, teammate) in paired
                ):
                    continue
                degrees_apart = angle(me, live[teammate], target)
                if degrees_apart >= 35:
                    paired.add((enemy, teammate))
                    emit(
                        "crossfire",
                        "Возможный перекрёстный огонь",
                        t,
                        t,
                        [teammate, enemy],
                        {"angle_deg": degrees_apart, "target": enemy, "ally": teammate},
                        f"Две отметки одной цели под углом {degrees_apart}°.",
                        "Были ли обе линии открыты одновременно, мешали ли дым или ослепление?",
                    )
        if not plant or side != "CT" or t < plant["tick"]:
            continue
        distance = dist(xyz(me), xyz(plant))
        if t - plant["tick"] <= rate / 4 and approach is None and distance >= 1400:
            approach = (t, distance)
        if approach and distance <= 700:
            dz = round(me["z"] - plant["z"])
            since = round((t - plant["tick"]) / rate, 2)
            emit(
                "rotation",
                "Сближение с бомбой",
                t,
                t,
                [plant["player_steamid"]] if plant.get("player_steamid") else [],
                {
                    "plant_tick": plant["tick"],
                    "site": plant.get("site"),
                    "from_tick": approach[0],
                    "initial_distance": round(approach[1]),
                    "distance": round(distance),
                    "vertical_delta": dz,
                    "elapsed_s": since,
                    "kit": me.get("has_defuser"),
                },
                f"Через {since} с после установки игрок оказался в пределах 700 ед. от бомбы. Разница высот игрока и бомбы {dz:+d} ед.",
                "Успевали ли союзники к совместному ретейку? Дистанция по прямой не учитывает перекрытия и маршрут.",
                first=plant["tick"],
            )
            plant = None
    for obs in report.get("observations") or []:
        if (
            obs.get("round") != n
            or obs.get("kind") != "awp_shot"
            or not obs.get("samples")
        ):
            continue
        t = obs["tick"]
        before, after = obs["samples"]
        if before < start or after > end or sid not in frames.get(before, {}):
            continue
        emit(
            "awp",
            "AWP · позиция после выстрела",
            t,
            before,
            [],
            {
                "after_tick": after,
                "elapsed_s": obs["elapsed"],
                "displacement": obs["distance_xy"],
            },
            f"Смещение по горизонтали за {obs['elapsed']} с — {obs['distance_xy']} ед.",
            "Позволяло ли укрытие остаться или стоило сменить угол?",
            last=after,
        )
    return episodes
