"""Retrospective checks at the last pre-kill sample. Never infer player visibility."""

import json
import math
import re
import subprocess

from ..paths import ensure_dirs


def valid(v):
    return (
        isinstance(v, (tuple, list))
        and len(v) == 3
        and all(isinstance(x, (int, float)) and math.isfinite(x) for x in v)
    )


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def trade_line(ally, target, effects, rnd, tick):
    a, b = ally.get("eye"), target.get("eye")
    line = {
        "geometry": "unknown",
        "angle_deg": None,
        "smoke_tick": None,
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
    for effect in effects:
        if (
            effect["round"] != rnd
            or not effect["tick"] <= tick < effect["estimated_end"]
            or not valid(effect["center"])
        ):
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

    if not re.fullmatch(r"de_[a-z0-9_]+", name):
        return None
    try:
        folder = ensure_dirs()["data"] / "3d_maps" / name
        scenes = [
            p
            for p in folder.glob("v*/maps/" + name + ".gltf")
            if (p.parents[1] / ".extraction-complete").is_file()
        ]
        if len(scenes) != 1:
            return None
        scene = scenes[0]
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


def assess(report, episodes):
    lines = [
        e["evidence"]["trade_line"] for e in episodes if "trade_line" in e["evidence"]
    ]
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
            or (angle is not None and angle > 45)
        ):
            line["assessment"] = "possible_constraint"
        elif (
            line["geometry"] == "no_hit_partial"
            and angle is not None
            and angle <= 15
            and line["flash"] is False
        ):
            line["assessment"] = "candidate"
