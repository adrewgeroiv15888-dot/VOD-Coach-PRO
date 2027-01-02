"""Safe JSON cache for parsed Match objects. Never unpickle cache data."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import uuid
from dataclasses import asdict
from pathlib import Path

from . import __version__
from .demo_files import DemoSizeLimitError, read_job_json, write_job_json
from .models import Econ, Kill, Match, Round

CACHE_VERSION = 21
KEEP = 5
log = logging.getLogger("vodcoach.cache")


def _parser_version() -> str:
    return "demoinfocs-golang-v5-json-v18-buy-debit"


def _key(path: str) -> str:
    """Identity includes file contents, not only mutable filesystem metadata."""
    h = hashlib.sha256()
    with open(path, "rb") as src:
        for chunk in iter(lambda: src.read(1024 * 1024), b""):
            h.update(chunk)
    st = os.stat(path)
    raw = f"{CACHE_VERSION}|{__version__}|{_parser_version()}|{os.path.abspath(path)}|{st.st_size}|{st.st_mtime_ns}|{h.hexdigest()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def _encode(m: Match) -> dict:
    return {
        "match_id": m.match_id, "map_name": m.map_name, "tick_rate": m.tick_rate,
        "rounds": [asdict(x) for x in m.rounds],
        "kills": [asdict(x) for x in m.kills],
        "econ": [asdict(x) for x in m.econ.values()],
        "players": m.players,
        "awp_rounds_hint": {str(k): sorted(v) for k, v in m.awp_rounds_hint.items()},
        "awp_shots": m.awp_shots, "warnings": m.warnings, "source_path": m.source_path,
        "post_round_kills": [asdict(x) for x in m.post_round_kills],
        "unassigned_kills": [asdict(x) for x in m.unassigned_kills],
        "capabilities": m.capabilities, "raw_kill_count": m.raw_kill_count, "perf": m.perf,
        "map_snapshots": m.map_snapshots,
        "micro_frames": m.micro_frames,
        "smoke_effects": m.smoke_effects, "grenade_trajectories": m.grenade_trajectories,
        "item_events": m.item_events,
        "player_stats": m.player_stats,
        "shot_events": m.shot_events,
        "damage_events": m.damage_events,
        "bomb_events": m.bomb_events,
        "blind_events": m.blind_events,
        "chat_events": m.chat_events,
        "raw_events": m.raw_events,
        "event_counts": m.event_counts,
    }


def _decode(d: dict) -> Match:
    required = {"match_id", "map_name", "tick_rate", "rounds", "kills", "econ", "players",
                "awp_rounds_hint", "awp_shots", "warnings", "source_path", "post_round_kills",
                "unassigned_kills", "capabilities", "raw_kill_count", "perf", "map_snapshots", "micro_frames",
                "smoke_effects", "grenade_trajectories", "item_events", "player_stats", "shot_events", "damage_events",
                "bomb_events", "blind_events", "chat_events", "raw_events", "event_counts"}
    if not isinstance(d, dict) or set(d) != required:
        raise ValueError("invalid Match cache schema")
    return Match(
        match_id=str(d["match_id"]), map_name=str(d["map_name"]), tick_rate=float(d["tick_rate"]),
        rounds=[Round(**x) for x in d["rounds"]],
        kills=[Kill(**x) for x in d["kills"]],
        econ={(x["round"], x["side"]): Econ(**x) for x in d["econ"]},
        players=d["players"],
        awp_rounds_hint={str(k): set(v) for k, v in d["awp_rounds_hint"].items()},
        awp_shots={str(k): {int(r): int(v) for r, v in rounds.items()} for k, rounds in d["awp_shots"].items()},
        warnings=d["warnings"], source_path=d["source_path"],
        post_round_kills=[Kill(**x) for x in d["post_round_kills"]],
        unassigned_kills=[Kill(**x) for x in d["unassigned_kills"]],
        capabilities=d["capabilities"], raw_kill_count=int(d["raw_kill_count"]), perf=d["perf"],
        map_snapshots=d["map_snapshots"], micro_frames=d["micro_frames"],
        smoke_effects=d["smoke_effects"], grenade_trajectories=d["grenade_trajectories"], item_events=d["item_events"],
        player_stats=d["player_stats"], shot_events=d["shot_events"], damage_events=d["damage_events"],
        bomb_events=d["bomb_events"], blind_events=d["blind_events"], chat_events=d["chat_events"],
        raw_events=d["raw_events"], event_counts=d["event_counts"],
    )


def _damage_checksum(payload: dict) -> str:
    # Cover the ledger and its evidence without serializing positional telemetry again.
    digest = hashlib.sha256()
    for part in (payload["player_stats"], payload["damage_events"]):
        digest.update(json.dumps(part, sort_keys=True, separators=(",", ":")).encode())
    return digest.hexdigest()


def load(cache_dir: Path, path: str, *, origin=None) -> Match | None:
    try:
        f = Path(cache_dir) / f"{_key(path)}.json"
        if origin is not None:
            origin["key"] = f.stem
    except OSError:
        return None
    if not f.exists():
        return None
    try:
        digest = hashlib.sha256() if origin is not None else None
        data = read_job_json(f, digest=digest)
        if data.get("header") != {"v": CACHE_VERSION, "app": __version__, "parser": _parser_version()}:
            raise ValueError("cache header mismatch")
        if data.get("damage_checksum") != _damage_checksum(data["match"]):
            raise ValueError("damage ledger mismatch")
        match = _decode(data["match"])
        if (match.perf or {}).get("parser") == "demoinfocs-golang-v5":
            from .go_parser import finalize_go_roster
            finalize_go_roster(match, cached=True)
        if origin is not None:
            origin["cache"] = digest.hexdigest()
        return match
    except DemoSizeLimitError:
        raise  # Keep oversized entries distinct from corrupt cache misses.
    except (ValueError, TypeError, KeyError, AttributeError) as e:
        log.warning("Кэш %s повреждён или устарел (%s) — удаляю", f.name, e)
        f.unlink(missing_ok=True)
        return None


def save(cache_dir: Path, path: str, match: Match, *, workdir: Path | None = None, origin=None) -> None:
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    f = cache_dir / f"{_key(path)}.json"
    if origin is not None and origin.get("key") != f.stem:
        raise OSError("Исходный файл изменился во время разбора.")
    tmp = (workdir or cache_dir) / f"{f.stem}.{uuid.uuid4().hex}.tmp"
    data = {"header": {"v": CACHE_VERSION, "app": __version__, "parser": _parser_version()},
            "match": _encode(match)}
    data["damage_checksum"] = _damage_checksum(data["match"])
    try:
        digest = hashlib.sha256() if origin is not None else None
        write_job_json(tmp, data, digest=digest)
        os.replace(tmp, f)
        if origin is not None:
            origin["cache"] = digest.hexdigest()
    finally:
        tmp.unlink(missing_ok=True)
    for old_pickle in cache_dir.glob("*.pkl"):
        old_pickle.unlink(missing_ok=True)
    entries = sorted(cache_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in entries[KEEP:]:
        old.unlink(missing_ok=True)
