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
                        "snapshot_frames": len(snapshot_frames)}
        say("Нормализация данных")
        match = build_match(match_id=match_id, map_name=str(header.get("map_name", "unknown")),
                            tick_rate=demo.tick_rate, rounds_df=rounds, kills_df=kills, econ_df=econ,
                            players_df=players, shots_df=shots, items_df=items, source_path=str(original))
        match.map_snapshots = normalize_snapshots(snapshot_frames, match.rounds, match.tick_rate)
        match.capabilities["positions"] = bool(match.map_snapshots)
        if not match.map_snapshots:
            match.warnings.append("Позиции игроков не извлечены: карта и позиционный разбор для этой демки недоступны")
        perf["rows"]["map_snapshots"] = len(match.map_snapshots)
        perf["normalize_s"] = timer.lap()
        match.warnings.extend(extra_warnings)
        match.perf = perf
        del demo, rounds, kills, econ, players, shots, items  # release the big native frames before returning
        return match
    finally:
        if own_tmp is not None:
            shutil.rmtree(own_tmp, ignore_errors=True)
