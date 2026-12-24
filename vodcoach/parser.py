"""CS2 demo loading via the Go demoinfocs parser and Valve-derived radar metadata."""
from __future__ import annotations

from pathlib import Path

from .map_assets import (
    MapAssetError,
    get_map_asset,
    project_world_to_radar,
    radar_level,
)
from .models import Match


class DemoParseError(Exception):
    pass


def project_match_to_radar(match: Match, projector=None,
                           cache_dir: str | Path | None = None) -> dict:
    """Project world positions with Valve overview data; projector is a test/dev override."""
    asset = None if projector is not None else get_map_asset(match.map_name, cache_dir=cache_dir)
    info = asset["transform"] if asset else {}
    vertical = (asset or {}).get("verticalsections") or {}

    def project(x, y, axis):
        value = x if axis == "x" else y
        if projector is not None:
            return float(projector(match.map_name, float(value), axis))
        px, py = project_world_to_radar(info, x, y)
        return px if axis == "x" else py

    for row in match.map_snapshots:
        if row.get("x") is None or row.get("y") is None:
            continue
        row["radar_x"] = project(row["x"], row["y"], "x")
        row["radar_y"] = project(row["x"], row["y"], "y")
        if vertical:
            row["radar_level"] = radar_level({"verticalsections": vertical}, row.get("z") or 0)
    for trajectory in match.grenade_trajectories:
        for point in trajectory.get("points") or []:
            if point.get("x") is None or point.get("y") is None:
                continue
            point["radar_x"] = project(point["x"], point["y"], "x")
            point["radar_y"] = project(point["x"], point["y"], "y")
            if vertical:
                point["radar_level"] = radar_level({"verticalsections": vertical}, point.get("z") or 0)
    return asset or {"source": "custom-projector", "transform": {}}


def load_demo(path: str | Path, workdir: Path | None = None, progress=None) -> Match:
    """Parse a demo with demoinfocs-golang and enrich it with independent CS2 radar assets."""
    from .go_parser import GoParserError, load_demo_go

    say = progress or (lambda _message: None)
    try:
        match = load_demo_go(path, workdir=workdir, progress=say)
        say("Подготовка координат карты CS2")
        try:
            asset = project_match_to_radar(match)
            match.capabilities["radar_projection"] = bool(match.map_snapshots)
            match.perf["map_assets_source"] = asset["source"]
        except (MapAssetError, OSError, ValueError, KeyError) as exc:
            match.capabilities["radar_projection"] = False
            match.warnings.append(f"Координаты радара недоступны: {exc}")
        match.perf.update({
            "parser": "demoinfocs-golang-v5",
            "rows": {
                "rounds": len(match.rounds), "kills": match.raw_kill_count,
                "players": len(match.players), "map_snapshots": len(match.map_snapshots),
                "grenade_trajectories": len(match.grenade_trajectories),
            },
        })
        return match
    except GoParserError as exc:
        raise DemoParseError(f"Демка не прочитана: {exc}") from exc
