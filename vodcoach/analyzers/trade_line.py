"""Retrospective checks at the last pre-kill sample. Never infer player visibility."""

import json
import math
import subprocess

from ..replay_cache import current_scene


def valid(v):
    return (
        isinstance(v, (tuple, list))
        and len(v) == 3
        and all(type(x) in (int, float) and math.isfinite(x) for x in v)
    )


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def trade_line(ally, target, effects, rnd, tick):
    a, b = ally.get("eye"), target.get("eye")
    line = {
        "geometry": "unknown",
        "angle_deg": None,
        "smoke_tick": None,
        "smoke_checked": isinstance(effects, list),
        "flash": ally.get("flash_active"),
        "assessment": "unknown",
    }
    if not valid(a) or not valid(b) or math.dist(a, b) < 2:
        return line
    d = [y - x for x, y in zip(a, b)]
    line["segment"] = [[y * 0.0254, z * 0.0254, x * 0.0254] for x, y, z in (a, b)]
    angles = [ally.get("yaw"), ally.get("pitch"), 0]
    if ally.get("view_recorded") and valid(angles):
        yaw, pitch, _ = map(math.radians, angles)
        direction = [
            math.cos(yaw) * math.cos(pitch),
            math.sin(yaw) * math.cos(pitch),
            -math.sin(pitch),
        ]
        line["angle_deg"] = round(
            math.degrees(
                math.acos(max(-1, min(1, dot(direction, d) / math.dist(a, b))))
            ),
            1,
        )
    for effect in effects if isinstance(effects, list) else ():
        if not isinstance(effect, dict) or type(effect.get("round")) is not int:
            line["smoke_checked"] = False
            continue
        if effect["round"] != rnd:
            continue
        start, end = effect.get("tick"), effect.get("estimated_end")
        if type(start) is not int or type(end) is not int or start > end:
            line["smoke_checked"] = False
            continue
        if not start <= tick < end:
            continue
        radius = effect.get("radius")
        if (not valid(effect.get("center")) or type(radius) not in (int, float)
                or not math.isfinite(radius) or radius <= 0):
            line["smoke_checked"] = False
            continue
        rel = [x - y for x, y in zip(effect["center"], a)]
        fraction = min(1, max(0, dot(rel, d) / dot(d, d)))
        if math.dist(rel, [v * fraction for v in d]) <= effect["radius"]:
            line["smoke_tick"] = effect["tick"]
            line["estimated_radius"] = effect["radius"]
            break
    return line


def probe(name, rays):
    from ..go_parser import GoParserError, _parser_executable

    try:
        scene = current_scene(name)
        if scene is None:
            return None
        proc = subprocess.run(
            [str(_parser_executable()), "--probe-static", str(scene)],
            input=json.dumps(rays),
            check=False,
            capture_output=True,
            text=True,
            timeout=12,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode:
            return None
        hits = json.loads(proc.stdout)
        if (
            isinstance(hits, list)
            and len(hits) == len(rays)
            and all(type(x) is bool for x in hits)
        ):
            return scene.parents[1].name, hits
    except (OSError, ValueError, subprocess.TimeoutExpired, GoParserError):
        return None
    return None


def trade_lines(episodes):
    for episode in episodes:
        facts = episode["evidence"]
        if "trade_line" in facts:
            yield facts["trade_line"]
        yield from facts.get("other_trade_lines", [])


def assess(report, episodes):
    lines = list(trade_lines(episodes))
    ready = [line for line in lines if "segment" in line]
    if ready:
        result = probe(
            report.get("map_name") or "", [line.pop("segment") for line in ready]
        )
        if result:
            key, hits = result
            for line, hit in zip(ready, hits):
                line.update(
                    geometry="intersection" if hit else "no_hit_partial", export=key
                )
    for line in lines:
        angle = line["angle_deg"]
        if (
            line["geometry"] == "intersection"
            or line["smoke_tick"] is not None
            or line["flash"] is True
            or "blind_tick" in line
            or (angle is not None and angle > 45)
        ):
            line["assessment"] = "possible_constraint"
        elif (
            line["geometry"] == "no_hit_partial"
            and angle is not None
            and angle <= 15
            and line["flash"] is False
            and line["smoke_checked"]
        ):
            line["assessment"] = "candidate"
