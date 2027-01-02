"""Offline drills based on distinct saved matches and measurable opportunities."""

import hashlib
import json

DRILLS = {
    "opening_loss": (
        "Разобрать проигранные первые дуэли",
        "проигранные первые дуэли / первые дуэли игрока",
        10,
        "Отмотай три секунды перед каждым контактом. Отметь укрытие и возможную поддержку. Повтори каждый выход с другим таймингом.",
    ),
    "lead": (
        "Сохранить преимущество после первого фрага",
        "проигранные раунды после своего первого фрага / такие раунды с известным исходом",
        12,
        "Останови оба эпизода после фрага. Назови путь отхода и позицию для поддержки. Проиграй каждый маршрут трижды.",
    ),
    "spacing": (
        "Сократить число смертей без близкой поддержки",
        "смерти без размена при союзнике от 650 ед. / смерти с известными дистанцией и разменом",
        10,
        "За секунду до каждой смерти найди ближайшего союзника. Выбери точку ожидания и дважды повтори выход парой.",
    ),
    "after_plant": (
        "Проверить действия после установки",
        "проигранные раунды / установки, при которых игрок был жив и исход известен",
        15,
        "Разбери два эпизода с момента установки. Выбери порядок проверки углов и позицию напарника. Повтори каждый вариант дважды.",
    ),
}


def measure(rows, kind, side):
    hits, total, matches = 0, 0, 0
    proofs = []
    for r in rows:
        possible = r["opportunities"][side][kind]
        if not possible:
            continue
        matches += 1
        total += possible
        events = [e for e in r["evidence"] if e["kind"] == kind and e["side"] == side]
        hits += len(events)
        if events:
            proofs.append(
                {"match_id": r["match_id"], "revision": r["revision"], **events[0]}
            )
    return {
        "hits": hits,
        "total": total,
        "matches": matches,
        "affected": len(proofs),
    }, proofs[:2]


def prescribe(groups, matches):
    for group in groups:
        rows = [
            matches[mid]
            for period in ("recent", "prior")
            for mid in group[period]["ids"]
        ]
        plans = []
        for kind, (goal, metric, minutes, exercise) in DRILLS.items():
            for side in ("CT", "T"):
                baseline, proofs = measure(rows, kind, side)
                if len(proofs) < 2:
                    continue
                # Re-importing the same observed events refreshes proof links,
                # but must not create another completion for the same drill.
                identity = [
                    rows[0]["steamid"],
                    kind,
                    side,
                    group["map"],
                    group["role"],
                    sorted(
                        (
                            r["match_id"],
                            r["opportunities"][side][kind],
                            sorted(
                                (e["round"], e["tick"])
                                for e in r["evidence"]
                                if e["side"] == side and e["kind"] == kind
                            ),
                        )
                        for r in rows
                        if r["opportunities"][side][kind]
                    ),
                ]
                key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
                plans.append(
                    {
                        "id": key,
                        "kind": kind,
                        "side": side,
                        "map": group["map"],
                        "role": group["role"],
                        "goal": goal,
                        "metric": metric,
                        "minutes": minutes,
                        "exercise": exercise,
                        "baseline": baseline,
                        "proofs": proofs,
                    }
                )
        group["plans"] = sorted(plans, key=lambda p: -p["baseline"]["affected"])


def reassess(plan, matches, cutoff):
    rows = [
        r
        for r in matches.values()
        if r["map_name"] == plan["map"]
        and r["role_used"] == plan["role"]
        and r["seen"] > cutoff
    ]
    now, _ = measure(rows, plan["kind"], plan["side"])
    before = plan["baseline"]
    if now["matches"] >= 2:
        now["lower"] = now["hits"] * before["total"] < before["hits"] * now["total"]
    return now
