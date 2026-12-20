"""Safe JSON cache for parsed Match objects. Never unpickle cache data."""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import logging
import os
from dataclasses import asdict
from pathlib import Path
from typing import Optional

from . import __version__
from .models import Econ, Kill, Match, Round

CACHE_VERSION = 3
KEEP = 5
log = logging.getLogger("vodcoach.cache")


def _awpy_version() -> str | None:
    try:
        return importlib.metadata.version("awpy")
    except importlib.metadata.PackageNotFoundError:
        return None


def _key(path: str) -> str:
    """Identity includes file contents, not only mutable filesystem metadata."""
    h = hashlib.sha256()
    with open(path, "rb") as src:
        for chunk in iter(lambda: src.read(1024 * 1024), b""):
            h.update(chunk)
    st = os.stat(path)
    raw = f"{CACHE_VERSION}|{__version__}|{_awpy_version()}|{os.path.abspath(path)}|{st.st_size}|{st.st_mtime_ns}|{h.hexdigest()}"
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
        "capabilities": m.capabilities, "raw_kill_count": m.raw_kill_count, "perf": m.perf,\n        "map_snapshots": m.map_snapshots,
    }


def _decode(d: dict) -> Match:
    required = {"match_id", "map_name", "tick_rate", "rounds", "kills", "econ", "players",
                "awp_rounds_hint", "awp_shots", "warnings", "source_path", "post_round_kills",
                "unassigned_kills", "capabilities", "raw_kill_count", "perf", "map_snapshots"}
    if not isinstance(d, dict) or set(d) != required:
        raise ValueError("invalid Match cache schema")
    return Match(
        match_id=str(d["match_id"]), map_name=str(d["map_name"]), tick_rate=float(d["tick_rate"]),
        rounds=[Round(**x) for x in d["rounds"]],
        kills=[Kill(**x) for x in d["kills"]],
        econ={(x["round"], x["side"]): Econ(**x) for x in d["econ"]},
        players=d["players"],
        awp_rounds_hint={str(k): set(v) for k, v in d["awp_rounds_hint"].items()},
        awp_shots=d["awp_shots"], warnings=d["warnings"], source_path=d["source_path"],
        post_round_kills=[Kill(**x) for x in d["post_round_kills"]],
        unassigned_kills=[Kill(**x) for x in d["unassigned_kills"]],
        capabilities=d["capabilities"], raw_kill_count=int(d["raw_kill_count"]), perf=d["perf"],\n        map_snapshots=d["map_snapshots"],
    )


def load(cache_dir: Path, path: str) -> Optional[Match]:
    try:
        f = Path(cache_dir) / f"{_key(path)}.json"
    except OSError:
        return None
    if not f.exists():
        return None
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        if data.get("header") != {"v": CACHE_VERSION, "app": __version__, "awpy": _awpy_version()}:
            raise ValueError("cache header mismatch")
        return _decode(data["match"])
    except Exception as e:
        log.warning("Кэш %s повреждён или устарел (%s) — удаляю", f.name, e)
        f.unlink(missing_ok=True)
        return None


def save(cache_dir: Path, path: str, match: Match) -> None:
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    f = cache_dir / f"{_key(path)}.json"
    tmp = f.with_suffix(f".{os.getpid()}.tmp")
    data = {"header": {"v": CACHE_VERSION, "app": __version__, "awpy": _awpy_version()},
            "match": _encode(match)}
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, f)
    finally:
        tmp.unlink(missing_ok=True)
    for old_pickle in cache_dir.glob("*.pkl"):
        old_pickle.unlink(missing_ok=True)
    entries = sorted(cache_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in entries[KEEP:]:
        old.unlink(missing_ok=True)
