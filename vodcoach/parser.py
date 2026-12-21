"""CS2 demo loading via the Go demoinfocs parser and Valve-derived radar metadata."""
from __future__ import annotations

import bz2
import gzip
import shutil
import tempfile
from pathlib import Path

from .models import Match
from .map_assets import MapAssetError, get_map_asset, project_world_to_radar, radar_level


class DemoParseError(Exception):
    pass


def prepare_demo_file(path: str | Path, workdir: Path | None = None) -> Path:
    """FACEIT ships demos as .dem.gz / .dem.zst / .dem.bz2 — decompress into a temp dir if needed."""
    p = Path(path)
    if not p.exists():
        raise DemoParseError(f"Файл не найден: {p}")
    suffix = p.suffix.lower()
    if suffix == ".dem":
        return p
    workdir = workdir or Path(tempfile.mkdtemp(prefix="vodcoach_"))
    out = workdir / p.stem  # strips .gz/.zst/.bz2
    if out.suffix.lower() != ".dem":
        out = out.with_suffix(".dem")
    if suffix == ".gz":
        with gzip.open(p, "rb") as src, open(out, "wb") as dst:
            shutil.copyfileobj(src, dst)
    elif suffix == ".bz2":
        with bz2.open(p, "rb") as src, open(out, "wb") as dst:
            shutil.copyfileobj(src, dst)
    elif suffix in (".zst", ".zstd"):
        import zstandard
        with open(p, "rb") as src, open(out, "wb") as dst:
            zstandard.ZstdDecompressor().copy_stream(src, dst)
    else:
        raise DemoParseError(f"Неподдерживаемое расширение: {p.suffix} (ожидается .dem, .dem.gz, .dem.bz2, .dem.zst)")
    return out


def normalize_grenade_trajectories(frame, rounds: list, tick_rate: float = 64.0) -> list[dict]:
    """Normalize grenade projectile rows across Go parser schema variants.

    entity_serial is optional in some parser releases. Prefer the projectile handle;
    when it is absent, use stable throw metadata and a bounded tick window.
    """
    if frame is None:
        return []
    rows = frame.to_dicts() if hasattr(frame, "to_dicts") else frame
    def pick(row, *keys):
        lowered = {str(k).lower(): v for k, v in row.items()}
        for key in keys:
            value = lowered.get(key.lower())
            if value is not None and str(value).strip() not in ("", "None", "nan"):
                return value
        return None

    grouped = {}
    fallback_gap = max(128, int(float(tick_rate or 64) * 2.0))
    for row in rows:
        try:
            tick = int(pick(row, "tick", "game_tick", "simulation_tick"))
            entity = pick(row, "entity_id", "entityid", "projectile_id", "grenade_id")
            serial = pick(row, "entity_serial", "serial", "entityserial")
            raw_start = pick(row, "start_tick", "throw_tick", "grenade_start_tick")
            try:
                trajectory_start = int(raw_start) if raw_start is not None else None
            except (TypeError, ValueError):
                trajectory_start = None
            kind = str(pick(row, "type", "grenade_type", "weapon", "projectile_type") or "grenade").lower()
            thrower = str(pick(row, "thrower_name", "player_name", "player", "thrower") or "")
            thrower_id = str(pick(row, "thrower_steamid", "steamid", "player_steamid", "thrower_id") or "")
            if entity is not None:
                identity = ("entity", str(entity), str(serial or ""), kind, thrower_id or thrower)
            elif trajectory_start is not None and (thrower_id or thrower):
                identity = ("throw", str(trajectory_start), kind, thrower_id or thrower)
            else:
                # Some parser versions may omit projectile handles while retaining thrower/type.
                # Group samples by player/type, then split on long tick gaps.
                identity = ("point", str(tick), kind, thrower_id or thrower)
            key = (*identity, trajectory_start)
            group = grouped.setdefault(key, {"meta": row, "points": []})
            x, y = pick(row, "x", "pos_x", "grenade_x"), pick(row, "y", "pos_y", "grenade_y")
            z = pick(row, "z", "pos_z", "grenade_z")
            if x is None or y is None:
                continue
            group["points"].append({
                "tick": tick, "x": round(float(x), 2),
                "y": round(float(y), 2), "z": round(float(z or 0), 2)
            })
        except (TypeError, ValueError):
            continue

    out = []
    for key, group in grouped.items():
        points = sorted(group["points"], key=lambda p: p["tick"])
        if not points:
            continue
        meta = group["meta"]
        try:
            start_tick = int(pick(meta, "start_tick", "throw_tick", "grenade_start_tick") or points[0]["tick"])
        except (TypeError, ValueError):
            start_tick = points[0]["tick"]
        rd = next((r for r in rounds if r.start_tick <= start_tick <= r.end_tick), None)
        if rd is None:
            continue
        # Split recycled entity handles if the parser omitted serial/start_tick.
        segments, current = [], []
        for point in points:
            if current and point["tick"] - current[-1]["tick"] > fallback_gap:
                segments.append(current)
                current = []
            current.append(point)
        if current:
            segments.append(current)
        for segment in segments:
            stride = max(1, (len(segment) - 1) // 48)
            sampled = segment[::stride]
            if sampled[-1]["tick"] != segment[-1]["tick"]:
                sampled.append(segment[-1])
            try:
                end_tick = int(pick(meta, "end_tick", "detonate_tick", "last_tick") or segment[-1]["tick"])
            except (TypeError, ValueError):
                end_tick = segment[-1]["tick"]
            kind = pick(meta, "type", "grenade_type", "weapon", "projectile_type") or "grenade"
            player = pick(meta, "thrower_name", "player_name", "player", "thrower") or "Неизвестный игрок"
            out.append({
                "round": rd.num, "entity_id": pick(meta, "entity_id", "entityid", "projectile_id", "grenade_id"),
                "entity_serial": pick(meta, "entity_serial", "serial", "entityserial"),
                "thrower_steamid": str(pick(meta, "thrower_steamid", "steamid", "player_steamid", "thrower_id") or ""),
                "type": str(kind), "player": str(player),
                "side": str(pick(meta, "thrower_side", "side") or ""),
                "start_tick": start_tick if pick(meta, "start_tick", "throw_tick", "grenade_start_tick") is not None else segment[0]["tick"],
                "end_tick": max(segment[-1]["tick"], end_tick), "points": sampled,
            })
    return sorted(out, key=lambda x: (x["round"], x["start_tick"]))


def _event_frame_rows(frame, event_name: str, rounds: list) -> list[dict]:
    """Normalize parser event rows to a stable, round-aware event contract."""
    if frame is None:
        return []
    if hasattr(frame, "to_dicts"):
        rows = frame.to_dicts()
    elif hasattr(frame, "to_dict") and not isinstance(frame, list):
        rows = frame.to_dict("records")
    else:
        rows = list(frame)
    result = []
    for raw in rows:
        try:
            tick = int(raw.get("tick") or raw.get("game_tick"))
        except (TypeError, ValueError):
            continue
        rd = next((item for item in rounds
                   if item.start_tick <= tick <= max(item.end_tick, item.official_end_tick or item.end_tick)), None)
        fields = {str(key): value for key, value in raw.items() if key not in ("tick", "game_tick")}
        result.append({"event": event_name, "tick": tick,
                       "round": rd.num if rd else None, "fields": fields})
    return sorted(result, key=lambda row: (row["round"] or 0, row["tick"]))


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
