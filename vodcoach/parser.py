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



def normalize_grenade_trajectories(frame, rounds: list, tick_rate: float = 64.0) -> list[dict]:
    """Normalize grenade projectile rows across Awpy schema variants.

    entity_serial is optional in some Awpy releases. Prefer the projectile handle;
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
                # Awpy may omit projectile handles while retaining thrower/type.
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

def _json_event_value(value):
    """Convert Awpy/Polars scalars to strict JSON-compatible Python values."""
    import math
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if hasattr(value, "item"):
        try:
            return _json_event_value(value.item())
        except Exception:
            return str(value)
    if isinstance(value, dict):
        return {str(k): _json_event_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_event_value(v) for v in value]
    return str(value)


def _event_frame_rows(frame, event_name: str, rounds: list[Round]) -> list[dict]:
    """Convert an Awpy event dataset into JSON-safe, round-aware event rows."""
    if frame is None:
        return []
    try:
        rows = frame.to_dicts() if hasattr(frame, "to_dicts") else frame
    except Exception:
        return []
    result = []
    for raw in rows:
        try:
            tick = int(raw.get("tick") or raw.get("game_tick"))
        except (TypeError, ValueError):
            continue
        rd = next((r for r in rounds
                   if r.start_tick <= tick <= max(r.end_tick, r.official_end_tick or r.end_tick)), None)
        fields = {str(key): _json_event_value(value) for key, value in raw.items()
                  if key not in ("tick", "game_tick")}
        result.append({"event": event_name, "tick": tick,
                       "round": rd.num if rd else None, "fields": fields})
    return sorted(result, key=lambda x: (x["round"] or 0, x["tick"]))


def project_match_to_radar(match: Match, projector=None) -> None:
    """Attach Awpy's canonical radar projection and floor level to positions."""
    meta = None
    if projector is None:
        try:
            from awpy import data
            meta = data.map_data()[match.map_name]
            scale, pos_x, pos_y = float(meta["scale"]), float(meta["pos_x"]), float(meta["pos_y"])
            projector = lambda _map, value, axis: (
                (value - pos_x) / scale if axis == "x" else (pos_y - value) / scale
            )
        except Exception:
            # Older Awpy versions expose the same conversion from plot.utils.
            from awpy.plot.utils import game_to_pixel_axis
            projector = game_to_pixel_axis
    lower = (meta or {}).get("verticalsections", {}).get("lower") or {}
    for row in match.map_snapshots:
        if row.get("x") is None or row.get("y") is None:
            continue
        row["radar_x"] = float(projector(match.map_name, float(row["x"]), "x"))
        row["radar_y"] = float(projector(match.map_name, float(row["y"]), "y"))
        if meta:
            z = float(row.get("z") or 0)
            row["radar_level"] = "lower" if lower and float(lower["AltitudeMin"]) <= z < float(lower["AltitudeMax"]) else "upper"
    for trajectory in match.grenade_trajectories:
        for point in trajectory.get("points") or []:
            if point.get("x") is None or point.get("y") is None:
                continue
            point["radar_x"] = float(projector(match.map_name, float(point["x"]), "x"))
            point["radar_y"] = float(projector(match.map_name, float(point["y"]), "y"))
            if meta:
                z = float(point.get("z") or 0)
                point["radar_level"] = "lower" if lower and float(lower["AltitudeMin"]) <= z < float(lower["AltitudeMax"]) else "upper"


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
            preload_warnings = []
            requested_datasets = ("rounds", "kills", "players", "round_economy", "grenades", "shots", "item_events", "stats", "damages", "bomb", "blinds", "chat", "events")
            try:
                available_datasets = set(Demo.available_datasets())
            except Exception:
                available_datasets = set()
            for dataset_name in requested_datasets:
                if available_datasets and dataset_name not in available_datasets:
                    preload_warnings.append(f"Awpy dataset {dataset_name} недоступен в этой версии")
                    continue
                try:
                    demo.load(dataset_name)
                except Exception as dataset_error:
                    preload_warnings.append(f"Awpy dataset {dataset_name} не загружен: {dataset_error}")
            header = demo.header
            perf["awpy_open_s"] = timer.lap()
            rounds, kills = demo.rounds, demo.kills
            econ, players = demo.round_economy, demo.players
        except InvalidDemoError as e:
            raise DemoParseError(f"Демка не читается (повреждена, обрезана или это не CS2-демка): {e}") from e
        except Exception as e:  # native parser errors
            raise DemoParseError(f"Ошибка парсера: {e}") from e

        shots = items = stats = damages = bomb = blinds = chat = None
        extra_warnings = list(preload_warnings)
        datasets = {}
        for name in ("shots", "item_events", "stats", "damages", "bomb", "blinds", "chat"):
            try:
                datasets[name] = getattr(demo, name)
            except Exception as e:
                extra_warnings.append(f"{name} не прочитан: {e}")
        shots, items, stats = datasets.get("shots"), datasets.get("item_events"), datasets.get("stats")
        damages, bomb, blinds, chat = (datasets.get("damages"), datasets.get("bomb"),
                                       datasets.get("blinds"), datasets.get("chat"))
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
                        "damages": damages.height if damages is not None else None,
                        "bomb": bomb.height if bomb is not None else None,
                        "blinds": blinds.height if blinds is not None else None,
                        "chat": chat.height if chat is not None else None,
                        "snapshot_frames": len(snapshot_frames)}
        say("Нормализация данных")
        match = build_match(match_id=match_id, map_name=str(header.get("map_name", "unknown")),
                            tick_rate=demo.tick_rate, rounds_df=rounds, kills_df=kills, econ_df=econ,
                            players_df=players, shots_df=shots, items_df=items, source_path=str(original))
        try:
            project_match_to_radar(match)
            match.capabilities["radar_projection"] = True
        except Exception as e:
            match.capabilities["radar_projection"] = False
            extra_warnings.append(f"Координаты радара: используется fallback transform ({e})")
        match.shot_events = _event_frame_rows(shots, "shot", match.rounds)
        if damages is None:
            # Some Awpy releases expose player_hurt only through the event registry.
            try:
                event_names_for_damage = set(demo.events.names)
                if "player_hurt" in event_names_for_damage:
                    damages = demo.events["player_hurt"]
            except Exception as e:
                extra_warnings.append(f"События player_hurt не удалось получить для расчёта ADR: {e}")
        match.damage_events = _event_frame_rows(damages, "player_hurt", match.rounds)
        match.bomb_events = _event_frame_rows(bomb, "bomb", match.rounds)
        match.blind_events = _event_frame_rows(blinds, "player_blind", match.rounds)
        match.chat_events = _event_frame_rows(chat, "chat", match.rounds)
        try:
            match.event_counts = {str(name): int(count) for name, count in demo.events.counts.items()}
            important_events = (
                "weapon_fire", "weapon_reload", "weapon_zoom", "flashbang_detonate",
                "hegrenade_detonate", "smokegrenade_detonate", "smokegrenade_expired",
                "inferno_startburn", "inferno_expire", "decoy_started", "decoy_detonate",
                "player_ping",
            )
            for event_name in important_events:
                if event_name in demo.events.names:
                    match.raw_events.extend(_event_frame_rows(demo.events[event_name], event_name, match.rounds))
            match.raw_events.sort(key=lambda x: (x["round"] or 0, x["tick"], x["event"]))
        except Exception as e:
            extra_warnings.append(f"Дополнительные игровые события не прочитаны: {e}")
        match.capabilities["shot_events"] = shots is not None
        match.capabilities["damage_events"] = damages is not None and bool(match.damage_events)
        match.capabilities["bomb_events"] = bomb is not None
        match.capabilities["blind_events"] = blinds is not None
        match.capabilities["chat_events"] = chat is not None
        match.capabilities["raw_events"] = getattr(demo, "events", None) is not None
        if stats is not None:
            try:
                stat_rows = stats.to_dicts() if hasattr(stats, "to_dicts") else stats.to_dict("records")
                stat_fields = ("kills", "deaths", "assists", "adr", "kast", "opening_kills",
                               "opening_deaths", "traded_deaths", "headshot_pct", "flash_assists",
                               "utility_damage", "enemies_flashed", "flash_duration_dealt", "clutches_won", "flash_assists")
                for raw in stat_rows:
                    sid = str(raw.get("steamid") or raw.get("player_steamid") or "").strip()
                    if not sid or sid in ("0", "None"):
                        raw_name = str(raw.get("name") or raw.get("player_name") or raw.get("user_name") or "").strip().casefold()
                        sid = next((pid for pid, info in match.players.items()
                                    if str(info.get("name") or "").strip().casefold() == raw_name), "")
                    if not sid:
                        continue
                    match.player_stats[sid] = {key: raw.get(key) for key in stat_fields if key in raw}
            except Exception as e:
                extra_warnings.append(f"Турнирная статистика игроков не нормализована: {e}")
        match.map_snapshots = normalize_snapshots(snapshot_frames, match.rounds, match.tick_rate)
        # Awpy event tables often expose transient user IDs instead of SteamIDs.
        # Resolve them through the sampled player roster before ADR/utility analysis.
        user_to_steam = {}
        for sid, info in match.players.items():
            uid = info.get("user_id")
            if uid not in (None, "", 0, "0"):
                user_to_steam[str(uid)] = str(sid)
        for snapshot in match.map_snapshots:
            uid = snapshot.get("user_id")
            if uid not in (None, "", 0, "0"):
                user_to_steam[str(uid)] = str(snapshot.get("steamid") or "")
        for event in match.damage_events:
            fields = event.get("fields") or {}
            raw_attacker = (fields.get("attacker_userid") or fields.get("attacker_user_id")
                            or fields.get("attackerid") or fields.get("attacker"))
            resolved = user_to_steam.get(str(raw_attacker))
            if resolved:
                fields.setdefault("attacker_steamid", resolved)
            event["fields"] = fields
        for event in match.raw_events:
            fields = event.get("fields") or {}
            raw_user = fields.get("userid") or fields.get("user_id") or fields.get("userID")
            resolved = user_to_steam.get(str(raw_user))
            if resolved:
                fields.setdefault("user_steamid", resolved)
                fields.setdefault("player_steamid", resolved)
            event["fields"] = fields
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
        match.capabilities["item_timeline"] = items is not None
        grenade_frame = None
        try:
            grenade_frame = demo.grenades
            match.grenade_trajectories = normalize_grenade_trajectories(grenade_frame, match.rounds, match.tick_rate)
            # An empty but schema-valid event table means zero throws,
            # not missing telemetry. A present but incompatible table is unknown.
            grenade_columns = {str(c).lower() for c in (getattr(grenade_frame, "columns", []) or [])}
            if not grenade_columns and isinstance(grenade_frame, list) and grenade_frame:
                grenade_columns = {str(c).lower() for c in grenade_frame[0]}
            has_tick = bool(grenade_columns & {"tick", "game_tick", "simulation_tick"})
            has_x = bool(grenade_columns & {"x", "pos_x", "grenade_x"})
            has_y = bool(grenade_columns & {"y", "pos_y", "grenade_y"})
            has_thrower_or_type = bool(grenade_columns & {
                "thrower_steamid", "steamid", "player_steamid", "thrower_id",
                "thrower_name", "player_name", "player", "thrower"
            })
            has_identity = bool(grenade_columns & {
                "entity_id", "entityid", "projectile_id", "grenade_id",
                "entity_serial", "serial", "entityserial", "start_tick", "throw_tick",
                "grenade_start_tick"
            })
            frame_rows = int(getattr(grenade_frame, "height", len(grenade_frame) if isinstance(grenade_frame, list) else 0) or 0)
            match.capabilities["grenades"] = bool(
                grenade_frame is not None and has_tick and has_x and has_y
                and (frame_rows == 0 or has_identity)
            )
            perf["grenade_schema"] = {
                "columns": sorted(grenade_columns),
                "rows": int(getattr(grenade_frame, "height", len(grenade_frame) if isinstance(grenade_frame, list) else 0) or 0),
                "identity_supported": has_identity,
                "thrower_or_type_supported": has_thrower_or_type,
                "normalized_trajectories": len(match.grenade_trajectories),
            }
            if grenade_frame is not None and not match.capabilities["grenades"]:
                extra_warnings.append(
                    "Таблица гранат получена, но схема Awpy не содержит подтверждённые tick/x/y и идентификатор снаряда; "
                    "броски не будут выдумываться. Колонки: " + ", ".join(sorted(grenade_columns))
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


# The Source 2 Go parser is the authoritative event source. Awpy's former loader
# remains above temporarily for migration diagnostics only; production loading
# goes through the Go bridge below.
def load_demo(path: str | Path, workdir: Path | None = None, progress=None) -> Match:
    from .go_parser import GoParserError, load_demo_go
    say = progress or (lambda _message: None)
    try:
        match = load_demo_go(path, workdir=workdir, progress=say)
        say("Подготовка координат карты")
        try:
            project_match_to_radar(match)
            match.capabilities["radar_projection"] = bool(match.map_snapshots)
        except Exception as exc:
            match.capabilities["radar_projection"] = False
            match.warnings.append(f"Преобразование координат радара недоступно: {exc}")
        match.perf = {
            "parser": "demoinfocs-golang",
            "rows": {
                "rounds": len(match.rounds), "kills": match.raw_kill_count,
                "players": len(match.players), "map_snapshots": len(match.map_snapshots),
                "grenade_trajectories": len(match.grenade_trajectories),
            },
        }
        return match
    except GoParserError as exc:
        raise DemoParseError(f"Демка не прочитана: {exc}") from exc
