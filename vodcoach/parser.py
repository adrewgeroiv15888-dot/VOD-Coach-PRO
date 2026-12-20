"""Local .dem parsing through Awpy (Rust-based parser). No network access required."""
from __future__ import annotations

import bz2
import gzip
import hashlib
import shutil
import tempfile
from pathlib import Path

from .models import Match
from .mapdata import normalize_snapshots
from .perf import Timer
from .schema import build_match


class DemoParseError(Exception):
    pass


def _sha1(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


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



def normalize_grenade_trajectories(frame, rounds: list) -> list[dict]:
    """Group Awpy's observed per-tick projectile positions into real grenade flight paths."""
    if frame is None:
        return []
    rows = frame.to_dicts() if hasattr(frame, "to_dicts") else frame
    grouped = {}
    for row in rows:
        try:
            tick = int(row.get("tick"))
            start_tick = int(row.get("start_tick", tick))
            end_tick = int(row.get("end_tick", tick))
            key = (row.get("entity_id"), row.get("entity_serial"), start_tick)
            grouped.setdefault(key, []).append({
                "tick": tick, "x": round(float(row["x"]), 2),
                "y": round(float(row["y"]), 2), "z": round(float(row.get("z") or 0), 2)
            })
        except (TypeError, ValueError, KeyError):
            continue
    out = []
    for key, points in grouped.items():
        points.sort(key=lambda p: p["tick"])
        start_tick = int(key[2])
        end_tick = max(p["tick"] for p in points)
        rd = next((r for r in rounds if r.start_tick <= start_tick <= r.end_tick), None)
        if rd is None:
            continue
        stride = max(1, (len(points) - 1) // 36)
        sampled = points[::stride]
        if sampled[-1]["tick"] != points[-1]["tick"]:
            sampled.append(points[-1])
        first_row = next((r for r in rows if
                          r.get("entity_id") == key[0] and r.get("entity_serial") == key[1]
                          and int(r.get("start_tick", -1)) == start_tick), {})
        out.append({
            "round": rd.num, "entity_id": key[0], "entity_serial": key[1],
            "type": str(first_row.get("type") or "grenade"),
            "player": str(first_row.get("thrower_name") or "Неизвестный игрок"),
            "side": str(first_row.get("thrower_side") or ""),
            "start_tick": start_tick, "end_tick": max(end_tick, int(first_row.get("end_tick") or end_tick)),
            "points": sampled,
        })
    return sorted(out, key=lambda x: (x["round"], x["start_tick"]))

def load_demo(path: str | Path, workdir: Path | None = None, progress=None) -> Match:
    """Parse a demo into a Match. `progress(stage_text)` is called between stages (parsing itself is one native call,
    so there is no percentage inside it). Temporary decompressed files are always removed."""
    from awpy import Demo, InvalidDemoError  # imported lazily: heavy native module

    say = progress or (lambda _s: None)
    timer = Timer()
    original = Path(path)
    perf: dict = {"file_mb": round(original.stat().st_size / 2**20, 1) if original.exists() else None}
    own_tmp = None
    if original.suffix.lower() != ".dem" and workdir is None:
        own_tmp = Path(tempfile.mkdtemp(prefix="vodcoach_"))
    try:
        say("Подготовка файла")
        dem = prepare_demo_file(original, workdir or own_tmp)
        perf["decompress_s"] = timer.lap()
        match_id = _sha1(dem)
        perf["sha1_s"] = timer.lap()
        say("Парсинг демки (Awpy)")
        try:
            demo = Demo(str(dem))
            header = demo.header
            perf["awpy_open_s"] = timer.lap()
            rounds, kills = demo.rounds, demo.kills
            econ, players = demo.round_economy, demo.players
        except InvalidDemoError as e:
            raise DemoParseError(f"Демка не читается (повреждена, обрезана или это не CS2-демка): {e}") from e
        except Exception as e:  # native parser errors
            raise DemoParseError(f"Ошибка парсера: {e}") from e

        shots = items = None
        extra_warnings = []
        for name in ("shots", "item_events"):
            try:
                val = getattr(demo, name)
                if name == "shots":
                    shots = val
                else:
                    items = val
            except Exception as e:
                extra_warnings.append(f"{name} не прочитан: {e}")
        # Player snapshots are sampled once per second plus exact death/fire event ticks.
        # This keeps the cache small while preserving useful context around engagements.
        snapshot_frames = []
        try:
            snapshot_frames.append(demo.snapshots(seconds=1.0))
        except Exception as e:
            extra_warnings.append(f"Позиционные снапшоты недоступны: {e}")
        try:
            event_names = set(demo.events.names)
            wanted = [name for name in ("player_death", "player_hurt", "weapon_fire") if name in event_names]
            if wanted:
                snapshot_frames.append(demo.snapshots(events=wanted))
        except Exception as e:
            extra_warnings.append(f"Снапшоты игровых событий недоступны: {e}")
        perf["awpy_read_s"] = timer.lap()
        perf["rows"] = {"rounds": rounds.height, "kills": kills.height, "round_economy": econ.height,
                        "players": players.height, "shots": shots.height if shots is not None else None,
                        "item_events": items.height if items is not None else None,
                        "snapshot_frames": len(snapshot_frames),
                        "grenade_trajectories": len(match.grenade_trajectories)}
        say("Нормализация данных")
        match = build_match(match_id=match_id, map_name=str(header.get("map_name", "unknown")),
                            tick_rate=demo.tick_rate, rounds_df=rounds, kills_df=kills, econ_df=econ,
                            players_df=players, shots_df=shots, items_df=items, source_path=str(original))
        match.map_snapshots = normalize_snapshots(snapshot_frames, match.rounds, match.tick_rate)
        match.capabilities["positions"] = bool(match.map_snapshots)
        grenade_frame = None
        try:
            grenade_frame = demo.grenades
            match.grenade_trajectories = normalize_grenade_trajectories(grenade_frame, match.rounds)
        except Exception as e:
            extra_warnings.append(f"Траектории гранат не прочитаны: {e}")
        match.capabilities["grenades"] = bool(match.grenade_trajectories)
        if not match.map_snapshots:
            match.warnings.append("Позиции игроков не извлечены: карта и позиционный разбор для этой демки недоступны")
        perf["rows"]["map_snapshots"] = len(match.map_snapshots)
        perf["normalize_s"] = timer.lap()
        match.warnings.extend(extra_warnings)
        match.perf = perf
        del demo, rounds, kills, econ, players, shots, items, grenade_frame  # release the big native frames before returning
        return match
    finally:
        if own_tmp is not None:
            shutil.rmtree(own_tmp, ignore_errors=True)
