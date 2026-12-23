"""Build replay-addressable, evidence-first moments for the selected player."""
from __future__ import annotations

import hashlib
from bisect import bisect_right
from collections import defaultdict


def _value(item, key, default=None):
    if isinstance(item, dict):
        return item.get(key, default)
    return getattr(item, key, default)


def build_evidence_timeline(match, steamid: str, findings: list, personal_stats: dict,
                            micro_analysis: dict) -> list[dict]:
    """Create stable timeline entries without promoting a signal into an unsupported mistake."""
    sid = str(steamid)
    snapshots = defaultdict(list)
    for row in getattr(match, "map_snapshots", []) or []:
        if str(row.get("steamid") or "") == sid and row.get("round") is not None:
            snapshots[int(row["round"])].append(row)
    snapshot_ticks = {}
    for rnd, rows in snapshots.items():
        rows.sort(key=lambda row: int(row.get("tick") or 0))
        snapshot_ticks[rnd] = [int(row.get("tick") or 0) for row in rows]

    shot_positions = {}
    for event in getattr(match, "shot_events", []) or []:
        fields = event.get("fields") or {}
        if str(fields.get("steamid") or fields.get("player_steamid") or "") != sid:
            continue
        tick = int(event.get("tick") or 0)
        rnd = event.get("round")
        if (tick and rnd is not None and fields.get("has_eye_position")
                and all(fields.get(k) is not None for k in ("eye_x", "eye_y", "eye_z"))):
            shot_positions[(int(rnd), tick)] = {
                "x": float(fields["eye_x"]), "y": float(fields["eye_y"]), "z": float(fields["eye_z"]),
                "source": "shot_eye_position", "source_tick": tick, "age_ticks": 0,
                "yaw": fields.get("yaw"),
            }

    def position_at(rnd, tick):
        direct = shot_positions.get((rnd, tick))
        if direct:
            return direct
        rows, ticks = snapshots.get(rnd, []), snapshot_ticks.get(rnd, [])
        index = bisect_right(ticks, tick) - 1
        if index < 0:
            return None
        row = rows[index]
        age = tick - ticks[index]
        if age > max(2, int((match.tick_rate or 64) * 1.25)):
            return None
        if row.get("x") is None or row.get("y") is None:
            return None
        result = {
            "x": float(row["x"]), "y": float(row["y"]),
            "source": "player_snapshot", "source_tick": ticks[index], "age_ticks": age,
        }
        if row.get("z") is not None:
            result["z"] = float(row["z"])
        if row.get("yaw") is not None:
            result["yaw"] = float(row["yaw"])
        for field in ("side", "health", "active_weapon", "is_alive"):
            if row.get(field) is not None:
                result[field] = row[field]
        return result

    entries = []
    seen = set()

    def add(source, kind, rnd, tick, title, summary, level, confidence, severity,
            is_error=False, time_in_round=None, category=None):
        if rnd is None or tick is None:
            return
        rnd, tick = int(rnd), int(tick)
        if tick < 0:
            return
        if time_in_round is None:
            round_info = match.round_by_num(rnd)
            freeze_tick = getattr(round_info, "freeze_end_tick", None) if round_info else None
            if freeze_tick is not None:
                time_in_round = round((tick - int(freeze_tick)) / (match.tick_rate or 64), 3)
        identity = f"{match.match_id}|{sid}|{source}|{rnd}|{tick}|{title}"
        event_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:20]
        if event_id in seen:
            return
        seen.add(event_id)
        entries.append({
            "id": event_id, "source": source, "kind": kind, "round": rnd, "tick": tick,
            "time_in_round": time_in_round, "map_name": str(match.map_name),
            "title": str(title), "summary": str(summary or ""),
            "level": str(level), "confidence": confidence, "severity": float(severity or 0),
            "is_error": bool(is_error), "category": category,
            "position": position_at(rnd, tick),
            "replay": {"match_id": str(match.match_id), "round": rnd, "tick": tick, "steamid": sid},
        })

    for finding in findings or []:
        if not _value(finding, "is_issue", False):
            continue
        title = _value(finding, "title", "Сигнал анализа")
        for evidence in _value(finding, "evidence", []) or []:
            add("finding", "analysis_finding", _value(evidence, "round"), _value(evidence, "tick"),
                title, _value(evidence, "text", _value(finding, "summary", "")),
                _value(finding, "level", "hypothesis").value if hasattr(_value(finding, "level", None), "value") else _value(finding, "level", "hypothesis"),
                _value(finding, "confidence"), _value(finding, "severity", 0), True,
                _value(evidence, "time_in_round"), _value(finding, "category"))

    for review in (personal_stats or {}).get("death_reviews", []) or []:
        category = review.get("review_category") or "Эпизод"
        is_error = category == "Ошибка"
        add("death_review", "death_episode", review.get("round"), review.get("tick"),
            f"Смерть игрока · {category}", review.get("review_category_reason") or review.get("outcome_note") or "",
            "hypothesis" if is_error else "fact", None, 0.65 if is_error else 0.2, is_error,
            review.get("time_in_round"), "death_review")

    for shot in (micro_analysis or {}).get("shots", []) or []:
        if shot.get("moving_at_shot") is not True:
            continue
        rnd, tick = shot.get("round"), shot.get("tick")
        speed = shot.get("horizontal_speed")
        threshold = shot.get("movement_threshold")
        add("micro_telemetry", "mechanics_signal", rnd, tick,
            "Выстрел при движении",
            f"{shot.get('weapon') or 'Оружие неизвестно'} · скорость {speed} ед./с при ориентировочном пороге {threshold} ед./с. Это измеренный сигнал, а не автоматический вердикт о причине промаха.",
            "fact", 1.0, 0.35, False, None, "movement")

    return sorted(entries, key=lambda row: (row["tick"], row["source"], row["id"]))
