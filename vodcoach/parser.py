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
    """Normalize Awpy projectile rows; some Awpy versions omit start_tick on every row."""
    if frame is None:
        return []
    rows = frame.to_dicts() if hasattr(frame, "to_dicts") else frame
    grouped = {}
    for row in rows:
        try:
            tick = int(row.get("tick"))
            entity = row.get("entity_id", row.get("entityid"))
            serial = row.get("entity_serial", row.get("serial"))
            # Group by projectile identity, not by tick: start_tick is absent in several Awpy schemas.
            if entity is None or serial is None:
                # Without the Source 2 entity handle we cannot safely join points
                # from separate projectiles; do not merge unrelated throws.
                continue
            raw_start = row.get("start_tick")
            try:
                trajectory_start = int(raw_start) if raw_start is not None else None
            except (TypeError, ValueError):
                trajectory_start = None
            key = (entity, serial, trajectory_start,
                   str(row.get("thrower_steamid") or row.get("thrower_name") or ""))
            group = grouped.setdefault(key, {"meta": row, "points": []})
            group["points"].append({
                "tick": tick, "x": round(float(row["x"]), 2),
                "y": round(float(row["y"]), 2), "z": round(float(row.get("z") or 0), 2)
            })
        except (TypeError, ValueError, KeyError):
            continue
    out = []
    for key, group in grouped.items():
        points = sorted(group["points"], key=lambda p: p["tick"])
        if not points:
            continue
        meta = group["meta"]
        try:
            start_tick = int(meta.get("start_tick") or points[0]["tick"])
        except (TypeError, ValueError):
            start_tick = points[0]["tick"]
        rd = next((r for r in rounds if r.start_tick <= start_tick <= r.end_tick), None)
        if rd is None:
            continue
        stride = max(1, (len(points) - 1) // 48)
        sampled = points[::stride]
        if sampled[-1]["tick"] != points[-1]["tick"]:
            sampled.append(points[-1])
        try:
            end_tick = int(meta.get("end_tick") or points[-1]["tick"])
        except (TypeError, ValueError):
            end_tick = points[-1]["tick"]
        kind = meta.get("type") or meta.get("grenade_type") or meta.get("weapon") or "grenade"
        out.append({
            "round": rd.num, "entity_id": key[0], "entity_serial": key[1],
            "type": str(kind), "player": str(meta.get("thrower_name") or meta.get("player_name") or "Неизвестный игрок"),
            "side": str(meta.get("thrower_side") or ""), "start_tick": start_tick,
            "end_tick": max(points[-1]["tick"], end_tick), "points": sampled,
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

        shots = items = stats = None
        extra_warnings = []
        for name in ("shots", "item_events", "stats"):
            try:
                val = getattr(demo, name)
                if name == "shots":
                    shots = val
                elif name == "item_events":
                    items = val
                else:
                    stats = val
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
                        "stats": stats.height if stats is not None else None,
                        "snapshot_frames": len(snapshot_frames)}
        say("Нормализация данных")
        match = build_match(match_id=match_id, map_name=str(header.get("map_name", "unknown")),
                            tick_rate=demo.tick_rate, rounds_df=rounds, kills_df=kills, econ_df=econ,
                            players_df=players, shots_df=shots, items_df=items, source_path=str(original))
        if stats is not None:
            try:
                stat_rows = stats.to_dicts() if hasattr(stats, "to_dicts") else stats.to_dict("records")
                stat_fields = ("kills", "deaths", "assists", "adr", "kast", "opening_kills",
                               "opening_deaths", "traded_deaths", "headshot_pct", "flash_assists",
                               "utility_damage", "enemies_flashed", "flash_duration_dealt", "clutches_won", "flash_assists")
                for raw in stat_rows:
                    sid = str(raw.get("steamid") or "").strip()
                    if not sid or sid in ("0", "None"):
                        continue
                    match.player_stats[sid] = {key: raw.get(key) for key in stat_fields if key in raw}
            except Exception as e:
                extra_warnings.append(f"Турнирная статистика игроков не нормализована: {e}")
        match.map_snapshots = normalize_snapshots(snapshot_frames, match.rounds, match.tick_rate)
        match.capabilities["positions"] = bool(match.map_snapshots)
        armor_samples = sum(row.get("armor") is not None for row in match.map_snapshots)
        helmet_samples = sum(row.get("has_helmet") is not None for row in match.map_snapshots)
        match.capabilities["armor"] = armor_samples > 0
        match.capabilities["helmet"] = helmet_samples > 0
        match.capabilities["loadout"] = any(
            row.get("inventory") or row.get("primary_weapon") or row.get("active_weapon")
            for row in match.map_snapshots
        )
        perf["snapshot_equipment_samples"] = {
            "total": len(match.map_snapshots), "armor_known": armor_samples,
            "helmet_known": helmet_samples,
        }
        if match.map_snapshots and not armor_samples:
            match.warnings.append("Awpy не вернул armor в снапшотах этой демки: броня отображается как «нет данных», ноль не подставляется")
        if items is not None:
            try:
                item_rows = items.to_dicts() if hasattr(items, "to_dicts") else items.to_dict("records")
                for raw in item_rows:
                    try:
                        tick = int(raw.get("tick"))
                        sid = str(raw.get("steamid") or raw.get("player_steamid") or "").strip()
                        item = str(raw.get("item") or raw.get("weapon") or raw.get("item_name") or raw.get("name") or "").strip()
                        if not sid or sid in ("0", "None") or not item:
                            continue
                        rd = next((r for r in match.rounds if r.start_tick <= tick <= r.end_tick), None)
                        if rd is None:
                            continue
                        match.item_events.append({
                            "round": rd.num, "tick": tick, "steamid": sid,
                            "name": match.players.get(sid, {}).get("name", sid),
                            "item": item, "action": str(raw.get("action") or raw.get("type") or raw.get("event_name") or "").lower()
                        })
                    except (TypeError, ValueError):
                        continue
                match.item_events.sort(key=lambda x: (x["round"], x["tick"], x["steamid"]))
            except Exception as e:
                extra_warnings.append(f"События покупки/подбора предметов не нормализованы: {e}")
        match.capabilities["item_timeline"] = bool(match.item_events)
        grenade_frame = None
        try:
            grenade_frame = demo.grenades
            match.grenade_trajectories = normalize_grenade_trajectories(grenade_frame, match.rounds)
            # An empty but schema-valid event table means zero throws,
            # not missing telemetry. A present but incompatible table is unknown.
            grenade_columns = set(getattr(grenade_frame, "columns", []) or [])
            if not grenade_columns and isinstance(grenade_frame, list) and grenade_frame:
                grenade_columns = set(grenade_frame[0])
            has_entity_id = ("entity_id" in grenade_columns or "entityid" in grenade_columns)
            has_entity_serial = ("entity_serial" in grenade_columns or "serial" in grenade_columns)
            match.capabilities["grenades"] = (
                grenade_frame is not None and {"tick", "x", "y"}.issubset(grenade_columns)
                and has_entity_id and has_entity_serial
            )
        except Exception as e:
            match.capabilities["grenades"] = False
            extra_warnings.append(f"Траектории гранат не прочитаны: {e}")
        perf["rows"]["grenade_trajectories"] = len(match.grenade_trajectories)
        if not match.map_snapshots:
            match.warnings.append("Позиции игроков не извлечены: карта и позиционный разбор для этой демки недоступны")
        perf["rows"]["map_snapshots"] = len(match.map_snapshots)
        perf["normalize_s"] = timer.lap()
        match.warnings.extend(extra_warnings)
        match.perf = perf
        del demo, rounds, kills, econ, players, shots, items, stats, grenade_frame  # release the big native frames before returning
        return match
    finally:
        if own_tmp is not None:
            shutil.rmtree(own_tmp, ignore_errors=True)
