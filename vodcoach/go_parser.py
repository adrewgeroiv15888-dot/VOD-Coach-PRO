"""Go/demoinfocs adapter: converts the authoritative Source 2 replay output to Match."""
from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from bisect import bisect_left, bisect_right
from pathlib import Path

from . import demo_files
from .demo_files import DemoSizeLimitError, check_json, prepare_demo_file, require_disk
from .models import Econ, Kill, Match, Round


class GoParserError(RuntimeError):
    pass


_PARSER_PROCESS_LOCK = threading.Lock()
_PARSER_PROCESSES: set[subprocess.Popen] = set()


def shutdown_parser_processes() -> None:
    """Terminate parser subprocesses owned by this Python process."""
    with _PARSER_PROCESS_LOCK:
        active = list(_PARSER_PROCESSES)
    for process in active:
        if process.poll() is None:
            try:
                process.terminate()
            except OSError:
                pass
    for process in active:
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        except OSError:
            pass


def _run_parser_process(args: list[str], *, cwd: Path, timeout: int) -> subprocess.CompletedProcess:
    process = subprocess.Popen(
        args, cwd=str(cwd), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    with _PARSER_PROCESS_LOCK:
        _PARSER_PROCESSES.add(process)
    try:
        stdout, stderr = process.communicate(timeout=timeout)
        return subprocess.CompletedProcess(args, process.returncode, stdout, stderr)
    except subprocess.TimeoutExpired as exc:
        if process.poll() is None:
            process.terminate()
        try:
            stdout, stderr = process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            stdout, stderr = process.communicate()
        raise subprocess.TimeoutExpired(args, timeout, output=stdout, stderr=stderr) from exc
    except BaseException:
        if process.poll() is None:
            try:
                process.terminate()
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        raise
    finally:
        with _PARSER_PROCESS_LOCK:
            _PARSER_PROCESSES.discard(process)


def _parser_executable() -> Path:
    roots = []
    frozen = getattr(sys, "_MEIPASS", None)
    if frozen:
        roots.append(Path(frozen))
    roots.append(Path(__file__).resolve().parent.parent)
    for root in roots:
        candidate = root / "tools" / "cs2-replay-viewer" / ("cs2-parser.exe" if os.name == "nt" else "cs2-parser")
        if candidate.is_file():
            return candidate
    raise GoParserError("Не найден основной CS2-парсер demoinfocs. Переустановите приложение или соберите tools/cs2-replay-viewer/backend.")


def _metric(value, *, decimal=False):
    if type(value) not in (int, float) or value < 0 or not math.isfinite(value):
        return None
    if decimal:
        return float(value)
    return int(value) if int(value) == value else None


def _side(team):
    try:
        value = int(team)
    except (TypeError, ValueError):
        return None
    return "T" if value == 2 else "CT" if value == 3 else None


def _sha1(path: Path, source_hash=None) -> str:
    h = hashlib.sha1()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
            if source_hash is not None:
                source_hash.update(chunk)
    return h.hexdigest()[:16]


def _prepare_demo_file(source: Path, unpacked: Path) -> Path:
    """Return an unpacked .dem path, with a hard cap on decompressed size."""
    try:
        return prepare_demo_file(source, unpacked)
    except DemoSizeLimitError as exc:
        raise GoParserError(str(exc)) from exc
    except (OSError, EOFError, ValueError) as exc:
        raise GoParserError(f"Не удалось распаковать демку: {exc}") from exc


def _buy_type(round_num: int, equipment_value: int, cash_left=None) -> str:
    """Classify the observed average freeze-end loadout value; thresholds are explicit heuristics."""
    if round_num in (1, 13) and equipment_value <= 1500:
        return "pistol"
    if equipment_value < 1500:
        return "eco"
    if equipment_value < 3500:
        return "force" if cash_left is not None and cash_left < 1000 else "half"
    return "full"


def _damage_coverage(data, stats, events, invalid, round_count):
    """Check retained enemy hits per player. Board is a cross-check, never a source of hits."""
    hits = {}
    seen = {}
    for event in events:
        if not event["round"]:  # Discarded knife rounds survive in the raw stream.
            continue
        f = event["fields"]
        sid, victim = f["attacker_steamid"], f["victim_steamid"]
        if sid not in stats:
            invalid.add("*")
            continue
        if victim not in stats or not f["attacker_side"] or not f["victim_side"]:
            invalid.add(sid)
            continue
        if f["attacker_side"] == f["victim_side"]:
            continue
        key = (event["tick"], victim, f["health_after"])
        if key in seen:
            invalid.update((sid, seen[key]))
            continue
        seen[key] = sid
        hits.setdefault(sid, []).append(f)

    measured = data.get("DamageMeasured") is True and bool(hits)
    for sid, row in stats.items():
        audit = row.get("damage_audit")
        if not audit:
            continue
        if not row["rounds_played"]:
            row["adr"] = row["total_damage"] = None
            audit["coverage"] = "partial"
            continue
        records = hits.get(sid, [])
        board = row.get("scoreboard", {})
        rounds = row["rounds_played"]
        taken = [f["dmg_health_taken"] for f in records]
        reported = [f["reported_taken"] for f in records]
        zero = (not records and board.get("total_damage") == audit["post_hp"]
                and audit["post_hp"] is not None and audit["live_hp"] == 0 and row["total_damage"] == 0)
        stream = (measured and sid not in invalid and "*" not in invalid
                  and rounds <= round_count and (bool(records) or zero)
                  and all(n is not None and n > 0 for n in taken) and sum(taken) == row["total_damage"])
        raw_ok = stream and None not in reported and sum(reported) == audit["capped"]
        hp_ok = stream and audit["live_hp"] is not None and all(
            f["health_before"] is not None and f["health_after"] is not None
            and f["health_before"] - f["health_after"] == f["dmg_health_taken"] for f in records
        )
        mismatch = (hp_ok and audit["post_hp"] is not None and bool(board)
                    and audit["live_hp"] + audit["post_hp"] != board["total_damage"])
        audit["observed_hits"] = len(records)
        audit["coverage"] = ("partial" if mismatch or not stream else
                             "events" if hp_ok and raw_ok else "go_only" if raw_ok else
                             "hp_only" if hp_ok else "partial")
        if raw_ok and mismatch:
            audit["observed_go"] = audit["capped"]
        if not raw_ok or mismatch:
            audit["capped"] = None
        if hp_ok and not mismatch:
            row["adr"] = audit["live_hp"] / rounds
        else:
            audit["live_hp"] = audit["event_adr"] = None
            row["adr"] = row["total_damage"] = None
        if not stream or mismatch:
            audit["post_hp"] = None
            row["utility_damage"] = None


def _buy_snapshot(rd, original):
    """Keep the freeze snapshot unless the same player has a confirmed later debit."""
    later = original.get("AfterFreeze")
    if not isinstance(later, dict) or not original.get("SteamID") or any(
        later.get(key) != original.get(key) for key in ("SteamID", "Team")
    ):
        return original
    freeze, tick, end = (_metric(v) for v in (rd.get("FreezetimeEndTick"), later.get("Tick"), rd.get("EndTick")))
    if not freeze or not tick or not end or not freeze < tick <= end:
        return original
    cash, spent, balance, total = (_metric(row.get(k)) for row in (original, later) for k in ("Money", "Spent"))
    if None in (cash, spent, balance, total) or not cash > balance or cash - balance != total - spent:
        return original
    return later


def _defuse_clock(raw, rate):
    """Only native deadline evidence. A legacy header can contain a default."""
    clock = raw.get("Clock")
    if (raw.get("EventType") != "defuse_start" or type(raw.get("HasKit")) is not bool
            or not isinstance(clock, dict) or clock.get("Rate") != rate):
        return {}
    keys = ("Rate", "TimerTicks", "DurationTicks", "MarginTicks")
    if not all(type(clock.get(k)) is int and abs(clock[k]) < 2**31 for k in keys):
        return {}
    hz, timer, duration, margin = (clock[k] for k in keys)
    if not (1 <= hz <= 1024 and duration > 0 and 0 < duration + margin < timer):
        return {}
    return {"defuse_clock": {"rate": hz, "timer": timer, "duration": duration, "margin": margin}}


def _to_match(data: dict, source: Path, match_id: str) -> Match:
    header = data.get("Header") or {}
    tick_rate = float(header.get("TickRate") or 64)
    rounds = []
    for raw in data.get("Rounds") or []:
        start = int(raw.get("StartTick") or 0)
        end = int(raw.get("EndTick") or start)
        freeze = int(raw.get("FreezetimeEndTick") or 0)
        rounds.append(Round(
            num=int(raw.get("RoundNumber") or len(rounds) + 1),
            start_tick=start, freeze_end_tick=freeze if freeze > 0 else None,
            end_tick=end, winner_side=_side(raw.get("WinnerTeam")),
            win_reason=raw.get("WinReason") or None,
        ))
    rounds.sort(key=lambda item: item.num)
    # Frame streams can contain millions of samples. A linear scan through every
    # round for every player frame made normalization O(frames × rounds), which
    # was a major avoidable delay on full FACEIT demos.
    chronological_rounds = sorted(rounds, key=lambda item: item.start_tick)
    round_starts = [item.start_tick for item in chronological_rounds]

    def round_for_tick(tick: int):
        index = bisect_right(round_starts, tick) - 1
        if index < 0:
            return None
        candidate = chronological_rounds[index]
        return candidate if tick <= candidate.end_tick else None

    def post_round_for_tick(tick: int):
        index = bisect_right(round_starts, tick) - 1
        if index < 0:
            return None
        candidate = chronological_rounds[index]
        return candidate if candidate.end_tick < tick <= candidate.end_tick + int(tick_rate * 8) else None

    def round_num_for_tick(tick: int):
        candidate = round_for_tick(tick)
        return candidate.num if candidate else None

    econ = {}
    for raw in data.get("Rounds") or []:
        if not raw.get("EconomyKnown") or not raw.get("FreezetimeEndTick"):
            continue
        round_num = int(raw.get("RoundNumber") or 0)
        for side, value_key, count_key in (
            ("T", "TeamTEquipmentValue", "TeamTPlayers"),
            ("CT", "TeamCTEquipmentValue", "TeamCTPlayers"),
        ):
            value = int(raw.get(value_key) or 0)
            count = int(raw.get(count_key) or 0)
            # Current exports include Spent (nullable). Never infer a team
            # economy from an incomplete snapshot or a previous freeze.
            buys = [_buy_snapshot(raw, b) for b in raw.get("PlayerBuys") or []]
            cash = None
            if any("Spent" in b for b in buys):
                team = [b for b in buys if _side(b.get("Team")) == side]
                ids = {str(b.get("SteamID") or "0") for b in team}
                values = [_metric(b.get("EquipmentValue")) for b in team]
                if (len(team) != 5 or len(ids) != 5 or "0" in ids or not all(values)
                        or any(_side(b.get("Team")) != side and str(b.get("SteamID")) in ids for b in buys)):
                    continue
                value, count = sum(values) // len(values), len(values)
                money = [_metric(b.get("Money")) for b in team]
                if None not in money:
                    cash = sum(money) / count
            if round_num and count > 0 and value > 0:
                econ[(round_num, side)] = Econ(
                    round=round_num, side=side, equipment_value=value,
                    buy_type=_buy_type(round_num, value, cash), n_players=count,
                )

    item_events = []
    for raw_round in data.get("Rounds") or []:
        round_num = int(raw_round.get("RoundNumber") or 0)
        freeze_tick = int(raw_round.get("FreezetimeEndTick") or 0)
        for original in raw_round.get("PlayerBuys") or []:
            buy = _buy_snapshot(raw_round, original)
            sid = str(buy.get("SteamID") or "")
            if not sid or sid == "0" or not round_num or not freeze_tick:
                continue
            item_events.append({
                "event": "round_buy", "tick": freeze_tick if buy is original else buy["Tick"], "round": round_num,
                "fields": {
                    "steamid": sid, "name": str(buy.get("Name") or ""),
                    "side": _side(buy.get("Team")), "money": _metric(buy.get("Money")),
                    "equipment_value": _metric(buy.get("EquipmentValue")) or None,
                    "spent": _metric(buy.get("Spent")),
                    **({"freeze": {
                        "money": original.get("Money"), "spent": original.get("Spent"),
                        "equipment_value": original.get("EquipmentValue"), "armor": original.get("Armor"),
                        "helmet": original.get("Helmet"), "defuse_kit": original.get("DefuseKit"),
                        "weapons": original.get("Weapons") or [],
                    }} if buy is not original else {}),
                    "armor": _metric(buy.get("Armor")), "helmet": buy.get("Helmet"),
                    "defuse_kit": buy.get("DefuseKit"),
                    "weapons": [str(item) for item in (buy.get("Weapons") or []) if item],
                },
            })

    frames = data.get("PlayerFrames") or []
    players = {}
    # Share the text of each native uint64 ID within this roster only.
    roster_ids = {}
    for raw in data.get("Players") or []:
        identity = raw.get("SteamID")
        sid = str(identity or "")
        if not sid or sid == "0":
            continue
        team = _side(raw.get("Team"))
        players[sid] = {"name": str(raw.get("Name") or sid), "team": team, "user_id": None}
        if type(identity) is int:
            roster_ids[identity] = sid
    frame_by_player = {}
    snapshots = []
    micro_frames = []
    # The Go replay keeps 16 Hz frames for 3D. The 2D analysis payload only
    # needs 8 Hz snapshots: this halves retained JSON/IPC/store data on long demos.
    snapshot_interval = max(1, round(tick_rate / 8))
    last_snapshot_tick_by_round = {}
    sampled_ticks_by_round = {}
    recorded = {str(p.get("SteamID")) for p in data.get("Players") or []}
    # The controller feed can include warm-up, spectators and freeze-only
    # stand-ins that never took part in a live round. Retain real substitutes.
    live_ids = set(recorded)
    frame_tick = rd = None
    take_snapshot = False
    for frame in frames:
        identity = frame.get("SteamID")
        sid = roster_ids.get(identity) if type(identity) is int else None
        if sid is None:
            sid = str(identity or "")
        if not sid or sid == "0":
            continue
        tick = int(frame.get("Tick") or 0)
        team = _side(frame.get("Team"))
        frame_by_player.setdefault(sid, []).append((tick, team))
        if not team:
            continue
        # Decide once per run of valid samples. A tick can recur out of
        # order, so preserve per-round sampling history as before.
        if tick != frame_tick:
            frame_tick = tick
            rd = round_for_tick(tick)
            if rd is not None:
                sampled_ticks = sampled_ticks_by_round.setdefault(rd.num, set())
                last_tick = last_snapshot_tick_by_round.get(rd.num)
                if last_tick is None or tick - last_tick >= snapshot_interval:
                    sampled_ticks.add(tick)
                    last_snapshot_tick_by_round[rd.num] = tick
                take_snapshot = tick in sampled_ticks
        if rd is None:
            continue
        if tick >= (rd.freeze_end_tick or rd.start_tick):
            live_ids.add(sid)
        micro = {
            "round": rd.num, "tick": tick, "steamid": sid,
            "x": float(frame.get("X") or 0), "y": float(frame.get("Y") or 0),
            "z": float(frame.get("Z") or 0), "yaw": float(frame.get("Yaw") or 0),
            "pitch": float(frame.get("Pitch") or 0),
            "eye_x": float(frame.get("EyeX") or 0), "eye_y": float(frame.get("EyeY") or 0),
            "eye_z": float(frame.get("EyeZ") or 0), "has_eye_position": bool(frame.get("HasEyePosition")),
            "velocity_x": float(frame.get("VelocityX") or 0),
            "velocity_y": float(frame.get("VelocityY") or 0),
            "velocity_z": float(frame.get("VelocityZ") or 0),
            "velocity_known": bool(frame.get("HasVelocity")),
            "on_ground": bool(frame.get("OnGround")),
            "is_ducking": bool(frame.get("IsDucking")),
            # A missing life flag on an unlisted controller cannot prove inactivity.
            "is_alive": None if sid not in recorded and frame.get("IsAlive") is None else bool(frame.get("IsAlive")),
            "active_weapon": frame.get("Weapon") or None,
        }
        micro_frames.append(micro)
        if not take_snapshot:
            continue
        snapshots.append({
            "round": rd.num, "tick": tick, "steamid": sid,
            "name": players[sid]["name"] if sid in players else sid, "side": team,
            "x": micro["x"], "y": micro["y"], "z": micro["z"],
            "yaw": micro["yaw"], "pitch": micro["pitch"], "health": _metric(frame.get("Health")),
            "armor": _metric(frame.get("Armor")), "active_weapon": frame.get("Weapon") or None,
            "has_bomb": bool(frame.get("HasBomb")), "has_defuser": bool(frame.get("HasDefuseKit")),
            "spotted_by": [str(v) for v in frame["SpottedBy"]] if isinstance(frame.get("SpottedBy"), list) else None,
            "flash_active": frame.get("FlashActive"),
            "eye": [frame.get(k) for k in ("EyeX", "EyeY", "EyeZ")] if frame.get("HasEyePosition") else None,
            "view_recorded": frame.get("Yaw") is not None and frame.get("Pitch") is not None,
            "money": _metric(frame.get("Money")), "inventory": ", ".join(frame.get("Utilities") or []),
            "is_alive": bool(frame.get("IsAlive")),
        })

    if frame_by_player.keys() - live_ids:
        snapshots = [s for s in snapshots if s["steamid"] in live_ids]
        micro_frames = [s for s in micro_frames if s["steamid"] in live_ids]
    for sid, player_frames in frame_by_player.items():
        if sid not in live_ids:
            continue
        # Some demos leave disconnected participants unassigned in the final
        # scoreboard. Recover their stable team identity from their last
        # recorded in-game side so opponent contribution is not silently lost.
        observed_team = next((team for _tick, team in reversed(player_frames) if team), None)
        if sid not in players:
            players[sid] = {"name": sid, "team": observed_team, "user_id": None}
        elif not players[sid].get("team") and observed_team:
            players[sid]["team"] = observed_team

    frame_ticks = {}
    for sid, candidates in frame_by_player.items():
        candidates.sort(key=lambda item: item[0])
        frame_ticks[sid] = [item[0] for item in candidates]

    # The normalized frame arrays are now independent; keep only the compact
    # per-player tick/team index needed to resolve kill and damage attribution.
    data.pop("PlayerFrames", None)
    del frames

    def side_at(sid, tick):
        candidates = frame_by_player.get(str(sid), [])
        if not candidates:
            return players.get(str(sid), {}).get("team")
        ticks = frame_ticks[str(sid)]
        index = bisect_left(ticks, tick)
        if index <= 0:
            observed_side = candidates[0][1]
        elif index >= len(candidates):
            observed_side = candidates[-1][1]
        else:
            before, after = candidates[index - 1], candidates[index]
            observed_side = before[1] if tick - ticks[index - 1] <= ticks[index] - tick else after[1]
        return observed_side or players.get(str(sid), {}).get("team")

    kills, post, outside = [], [], []
    raw_kills = data.get("Kills") or []
    seen_kills = set()
    for raw in raw_kills:
        tick = int(raw.get("Tick") or 0)
        rd = round_for_tick(tick)
        post_rd = post_round_for_tick(tick)
        attacker, victim = str(raw.get("KillerSteamID") or ""), str(raw.get("VictimSteamID") or "")
        if victim and (tick, victim) in seen_kills:
            continue
        seen_kills.add((tick, victim))
        kill = Kill(
            tick=tick, round=rd.num if rd else (post_rd.num if post_rd else None),
            attacker=attacker or None, victim=victim or None,
            attacker_side=side_at(attacker, tick), victim_side=side_at(victim, tick),
            weapon=str(raw.get("Weapon") or "").removeprefix("weapon_").lower(),
            headshot=bool(raw.get("IsHeadshot")), thrusmoke=bool(raw.get("ThroughSmoke")),
            attackerblind=bool(raw.get("AttackerBlind")), noscope=bool(raw.get("NoScope")),
            penetrated=int(raw.get("PenetratedObjects") or 0),
            assister=str(raw.get("AssisterSteamID") or "") or None,
        )
        (kills if rd else post if post_rd else outside).append(kill)
    kills.sort(key=lambda k: k.tick)

    shot_events = []
    awp_rounds_hint = {}
    awp_shots = {}
    for raw in data.get("ShotEvents") or []:
        tick = int(raw.get("Tick") or 0)
        sid = str(raw.get("PlayerSteamID") or "")
        rd = round_for_tick(tick)
        weapon = str(raw.get("Weapon") or "").removeprefix("weapon_").lower()
        shot_events.append({
            "event": "weapon_fire", "tick": tick, "round": rd.num if rd else None,
            "fields": {"steamid": sid, "player_steamid": sid, "weapon": weapon,
                       "x": float(raw.get("X") or 0), "y": float(raw.get("Y") or 0),
                       "z": float(raw.get("Z") or 0), "yaw": float(raw.get("Yaw") or 0),
                       "pitch": float(raw.get("Pitch") or 0),
                       "eye_x": float(raw.get("EyeX") or 0), "eye_y": float(raw.get("EyeY") or 0),
                       "eye_z": float(raw.get("EyeZ") or 0),
                       "has_eye_position": bool(raw.get("HasEyePosition"))},
        })
        if sid and rd and "awp" in weapon:
            awp_rounds_hint.setdefault(sid, set()).add(rd.num)
            player_rounds = awp_shots.setdefault(sid, {})
            player_rounds[rd.num] = player_rounds.get(rd.num, 0) + 1

    player_stats = {}
    for raw in data.get("Players") or []:
        sid = str(raw.get("SteamID") or "")
        if sid:
            stats = {} if raw.get("StatsAvailable") is False else raw
            participation = _metric(raw.get("RoundsPlayed"))
            player_stats[sid] = {
                "kills": _metric(stats.get("Kills")), "deaths": _metric(stats.get("Deaths")),
                "assists": _metric(stats.get("Assists")),
                "adr": _metric(stats.get("ADR"), decimal=True) if participation != 0 else None,
                "kast": _metric(raw.get("KAST"), decimal=True) if participation != 0 else None,
                "total_damage": _metric(stats.get("TotalDamage")),
                "rounds_played": participation,
                "utility_damage": _metric(stats.get("UtilityDamage")),
                "utility_damage_taken": _metric(stats.get("UtilityDamageTaken")),
                "utility_throws": _metric(stats.get("UtilityThrows")),
                "utility_rounds_with_throws": _metric(stats.get("UtilityRoundsWithThrows")),
                "enemies_flashed": _metric(stats.get("EnemiesFlashed")),
                "flash_assists": _metric(stats.get("FlashAssists")),
            }

            # Keep scoring and combat evidence separate when display_stats overlays Board.
            audit = stats.get("DamageAudit")
            if "DamageAudit" in raw or "DamageMeasured" in data:
                audit = audit if isinstance(audit, dict) else {}
                values = {k: _metric(audit.get(k)) for k in
                          ("Live", "Capped", "Post", "UnknownLive", "UnknownPost", "PostAssists")}
                live = values["Live"] if (participation and values["UnknownLive"] == 0 and
                                          values["Live"] == player_stats[sid]["total_damage"]) else None
                unknown = (values["UnknownLive"], values["UnknownPost"])
                player_stats[sid]["damage_audit"] = {
                    "live_hp": live, "capped": values["Capped"] if participation else None,
                    "event_adr": round(live / participation, 1) if live is not None else None,
                    "post_hp": values["Post"] if values["UnknownPost"] == 0 and participation else None,
                    "live_assists": player_stats[sid]["assists"], "post_assists": values["PostAssists"],
                    "unknown_hits": sum(unknown) if None not in unknown else None,
                }
            board = raw.get("Board") if isinstance(raw.get("Board"), dict) else {}
            totals = {k: _metric(board.get(k)) for k in ("Kills", "Deaths", "Assists", "Damage", "Tick")}
            if (rounds and participation and all(v is not None for v in totals.values())
                    and rounds[-1].start_tick <= totals["Tick"] <= rounds[-1].end_tick):
                player_stats[sid]["scoreboard"] = {
                    "kills": totals["Kills"], "deaths": totals["Deaths"], "assists": totals["Assists"],
                    "total_damage": totals["Damage"], "adr": totals["Damage"] / participation,
                    "scoreboard_tick": totals["Tick"],
                }
            contributions = _metric(raw.get("KASTRounds"))
            if participation and contributions is not None and contributions <= participation:
                player_stats[sid]["kast"] = round(100 * contributions / participation, 1)
                player_stats[sid]["kast_rounds"] = contributions

    trajectories = []
    smoke_effects = []
    for raw in data.get("Nades") or []:
        sid = str(raw.get("ThrowerSteamID") or "")
        event_tick = int(raw.get("Tick") or 0)
        end_tick = int(raw.get("DetonationTick") or event_tick)
        path = raw.get("Trajectory3D") or raw.get("Trajectory") or []
        # Go emits independent detonation/effect records for the 3D renderer.
        # Only the projectile or an explicit flight interval represents a throw.
        if (raw.get("NadeType") == "smoke" and not path and event_tick == end_tick
                and (raw.get("FadeTick") or 0) > event_tick and (raw.get("EffectRadius") or 0) > 0):
            smoke_effects.append({"round": round_num_for_tick(event_tick), "tick": event_tick,
                                  "estimated_end": raw["FadeTick"], "radius": raw["EffectRadius"],
                                  "end_source": raw.get("SmokeEndSource") or "estimate",
                                  "center": [raw.get(k) for k in ("EndX", "EndY", "EndZ")]})
        if not path and event_tick >= end_tick:
            continue
        start_tick = min(event_tick, int(path[0].get("Tick") or event_tick)) if path else event_tick
        rd = round_for_tick(start_tick)
        if rd is None:
            continue
        points = [{"tick": int(p.get("Tick") or 0), "x": float(p.get("X") or 0),
                   "y": float(p.get("Y") or 0), "z": float(p.get("Z") or 0)}
                  for p in path]
        trajectories.append({
            "round": rd.num, "thrower_steamid": sid, "player": players.get(sid, {}).get("name", sid),
            "type": str(raw.get("NadeType") or "unknown"), "start_tick": start_tick,
            "end_tick": end_tick, "points": points,
        })

    flash_events = []
    for raw in data.get("Flashes") or []:
        flash_events.append({"event": "player_blind", "tick": int(raw.get("Tick") or 0),
            "end_tick": raw.get("EndTick"),
            "round": round_num_for_tick(int(raw.get("Tick") or 0)),
            "fields": {"victim_steamid": str(raw.get("PlayerSteamID") or ""),
                       "attacker_steamid": str(raw.get("AttackerSteamID") or ""),
                       "duration": float(raw.get("DurationSeconds") or 0)}})

    warnings = []
    damage_events = []
    invalid = set()
    stream = data.get("DamageEvents")
    if not isinstance(stream, list) or not stream:
        invalid.add("*")
    for raw in stream if isinstance(stream, list) else []:
        if not isinstance(raw, dict) or not raw.get("AttackerSteamID"):
            invalid.add("*")
            continue
        tick = _metric(raw.get("Tick"))
        if tick is None:
            invalid.add(str(raw["AttackerSteamID"]))
            continue
        rd = round_for_tick(tick)
        if rd and "ReportedTaken" in raw and (raw.get("AttackerTeam") not in (2, 3)
                                             or raw.get("VictimTeam") not in (2, 3)):
            invalid.add(str(raw["AttackerSteamID"]))
        damage_events.append({
            "event": "player_hurt", "tick": tick, "round": rd.num if rd else None,
            "fields": {
                "attacker_steamid": str(raw.get("AttackerSteamID") or ""),
                "victim_steamid": str(raw.get("VictimSteamID") or ""),
                "weapon": str(raw.get("Weapon") or ""),
                "health_before": _metric(raw.get("HealthBefore")),
                "health_after": _metric(raw.get("HealthAfter")),
                "reported_taken": _metric(raw.get("ReportedTaken")),
                "dmg_health_raw": _metric(raw.get("DamageHealth")),
                "dmg_health": _metric(raw.get("DamageHealthTaken") if "HealthAfter" in raw else raw.get("DamageHealth")),
                "dmg_health_taken": _metric(raw.get("DamageHealthTaken")),
                "dmg_armor": _metric(raw.get("DamageArmor")),
                "attacker_side": _side(raw.get("AttackerTeam")) or side_at(str(raw.get("AttackerSteamID") or ""), tick),
                "victim_side": _side(raw.get("VictimTeam")) or side_at(str(raw.get("VictimSteamID") or ""), tick),
            },
        })

    _damage_coverage(data, player_stats, damage_events, invalid, len(rounds))
    if data.get("DamageMeasured") is False:
        for stats in player_stats.values():
            if not stats["total_damage"]:
                stats["adr"] = stats["utility_damage"] = None
    if not snapshots:
        warnings.append("Парсер не вернул позиционные кадры игроков; 2D Replay недоступен для этой демки.")
    if not econ:
        warnings.append("Экономика раундов отсутствует в этой демке или парсер не получил экипировку в конце freeze time.")
    else:
        warnings.append("Тип закупки определяется по средней стоимости экипировки в конце freeze time; границы eco/force/full являются эвристикой.")
    if not damage_events:
        warnings.append("Подробные события урона не найдены в демке.")
    if not rounds:
        raise GoParserError("В демке не обнаружены игровые раунды.")
    if not kills and raw_kills:
        warnings.append("События убийств не удалось сопоставить с окнами раундов.")
    if not trajectories:
        warnings.append("Траектории гранат в этой демке отсутствуют или не были записаны.")
    if player_stats and not damage_events:
        warnings.append("Доступна агрегированная статистика урона/ADR, но подробная лента попаданий в этой демке отсутствует.")

    match = Match(
        match_id=match_id, map_name=str(header.get("MapName") or "unknown"),
        tick_rate=tick_rate, rounds=rounds, kills=kills, econ=econ, players=players,
        awp_rounds_hint=awp_rounds_hint, awp_shots=awp_shots,
        warnings=warnings, source_path=str(source), post_round_kills=post,
        unassigned_kills=outside, capabilities={
            "voice_packets": data.get("VoicePackets"),
            "weapon": bool(raw_kills), "positions": bool(snapshots),
            "grenades": bool(trajectories), "damage_events": bool(damage_events),
            "player_stats": bool(player_stats), "round_economy": bool(econ), "round_player_buys": bool(item_events), "shot_events": bool(shot_events),
            "radar_projection": False, "flash_events": bool(flash_events),
            "micro_movement": bool(micro_frames),
        }, raw_kill_count=len(raw_kills), map_snapshots=snapshots,
        smoke_effects=smoke_effects, grenade_trajectories=trajectories, micro_frames=micro_frames, blind_events=flash_events, item_events=item_events,
        bomb_events=[{
            "tick": int(raw.get("Tick") or 0),
            "round": round_num_for_tick(int(raw.get("Tick") or 0)),
            "event_type": str(raw.get("EventType") or "").lower(),
            "player_steamid": str(raw.get("PlayerSteamID") or ""),
            "site": str(raw.get("Site") or ""),
            "has_kit": bool(raw.get("HasKit")),
            **_defuse_clock(raw, header.get("TickRate")),
            "x": float(raw.get("X") or 0), "y": float(raw.get("Y") or 0), "z": float(raw.get("Z") or 0),
        } for raw in (data.get("Bombs") or [])],
        bomb_time_seconds=float(header.get("BombTimeSeconds") or 40),
        player_stats=player_stats, damage_events=damage_events, shot_events=shot_events,
    )
    finalize_go_roster(match)
    return match


def _inactive_controllers(match: Match) -> set[str]:
    # Go emits a Players row for every credited participant, including bots
    # and disconnects. PlayerFrames may also contain inactive controllers.
    candidates = {sid for sid, p in match.players.items() if sid not in match.player_stats and p.get("name") == sid}
    if not candidates:
        return set()
    inactive = set()
    for frame in match.micro_frames:
        sid = frame["steamid"]
        if sid in candidates:
            if frame.get("is_alive") is False:
                inactive.add(sid)
            else:
                candidates.discard(sid)
    inactive.intersection_update(candidates)
    if not inactive:
        return set()
    inactive.difference_update(s["steamid"] for s in match.map_snapshots
                               if s["steamid"] in inactive and (s.get("is_alive") or (s.get("health") or 0) > 0))
    # A sparse trace can miss the live pawn entirely. Retain independent
    # participation evidence, even for a single death or assist.
    for kill in match.kills + match.post_round_kills:
        inactive.difference_update((kill.attacker, kill.victim, kill.assister))
    for stream in (match.shot_events, match.damage_events, match.item_events, match.blind_events):
        for event in stream:
            fields = event["fields"]
            inactive.difference_update(fields.get(k) for k in ("steamid", "attacker_steamid", "victim_steamid"))
    inactive.difference_update(e.get("player_steamid") for e in match.bomb_events)
    inactive.difference_update(e.get("thrower_steamid") for e in match.grenade_trajectories)
    return inactive


def finalize_go_roster(match: Match, *, cached=False) -> None:
    """Reconcile frame-only controllers before they can vote on team switches."""
    players = match.players
    inactive = _inactive_controllers(match)
    if inactive:
        for sid in inactive:
            del players[sid]
        match.map_snapshots = [s for s in match.map_snapshots if s["steamid"] not in inactive]
        match.micro_frames = [s for s in match.micro_frames if s["steamid"] not in inactive]
        match.capabilities.update(positions=bool(match.map_snapshots), micro_movement=bool(match.micro_frames))
        if cached and isinstance(match.perf.get("rows"), dict):
            match.perf["rows"].update(players=len(players), map_snapshots=len(match.map_snapshots))
        match.warnings.append(f"Вне состава · только неактивные кадры без подтверждения участия · {len(inactive)}.")
        for player in players.values():
            player.pop("match_team", None)
    elif cached:
        return

    rounds, snapshots = match.rounds, match.map_snapshots
    # Anchor A to the initial T roster. Returning players vote on orientation
    # before assigning substitutes, including during overtime and reconnects.
    rosters = {}
    live_start = {rd.num: rd.freeze_end_tick or rd.start_tick for rd in rounds}
    for snap in snapshots:
        if snap["side"] and snap["tick"] >= live_start[snap["round"]]:
            rosters.setdefault(snap["round"], {}).setdefault(snap["steamid"], snap["side"])
    for number in sorted(rosters):
        roster = rosters[number]
        votes = [1 if (side == "T") == (players[sid]["match_team"] == "A") else -1
                 for sid, side in roster.items() if players[sid].get("match_team")]
        if number != min(rosters) and not sum(votes):
            continue
        for sid, side in roster.items():
            players[sid].setdefault("match_team", "A" if (side == "T") == (sum(votes) >= 0) else "B")


def _consume_frames(frames: list):
    """Release private decoder rows in source order as Match replaces them."""
    frames.reverse()
    while frames:
        yield frames.pop()


def _parser_result(completed, demo, output):
    # Older binaries have no receipt. They can still produce ordinary reports.
    receipt = json.loads(completed.stdout or "{}")
    if not isinstance(receipt, dict) or not {"format", "dem_sha256", "json_sha256"} & receipt.keys():
        with output.open("r", encoding="utf-8") as stream:
            return json.load(stream), _sha1(demo), None

    source_hash = hashlib.sha256()
    mid = _sha1(demo, source_hash)
    with output.open("rb") as stream:
        size = os.fstat(stream.fileno()).st_size
        if size > demo_files.MAX_JOB_JSON:
            raise DemoSizeLimitError("Временный результат превышает лимит 2 GiB.")
        raw = stream.read(size + 1)
    if (len(raw) != size or receipt.get("success") is not True or receipt.get("path") != str(output)
            or receipt.get("format") != "analysis-json-1"
            or receipt.get("dem_sha256") != source_hash.hexdigest()
            or receipt.get("json_sha256") != hashlib.sha256(raw).hexdigest()):
        raise GoParserError("Изменились данные демки или результат парсера.")
    text = raw.decode("utf-8")
    del raw
    return json.loads(text), mid, source_hash.hexdigest()


def load_demo_go(path: str | Path, workdir: Path | None = None, progress=None) -> Match:
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise GoParserError(f"Файл демки не найден: {source}")
    say = progress or (lambda _message: None)
    executable = _parser_executable()
    temp_root = Path(workdir) if workdir else Path(tempfile.mkdtemp(prefix="vodcoach_go_"))
    temp_root.mkdir(parents=True, exist_ok=True)
    owned = workdir is None
    unpacked = temp_root / "input.dem"
    output = temp_root / "replay.json"
    try:
        started = time.perf_counter()
        decompress_started = started
        say("Подготовка демки")
        demo = _prepare_demo_file(source, unpacked)
        decompress_seconds = time.perf_counter() - decompress_started
        require_disk(temp_root, demo.stat().st_size)
        parse_started = time.perf_counter()
        say("Парсинг демки (demoinfocs)")
        completed = _run_parser_process(
            [str(executable), str(demo), "--json-output", str(output)],
            cwd=executable.parent, timeout=900,
        )
        if completed.returncode:
            try:
                detail = json.loads(completed.stdout).get("error") or completed.stderr
            except (ValueError, AttributeError):
                detail = completed.stderr or completed.stdout
            raise GoParserError(f"Go-парсер не смог прочитать демку: {str(detail).strip()[:1400]}")
        if not output.is_file() or output.stat().st_size == 0:
            raise GoParserError("Go-парсер не создал JSON с результатами.")
        check_json(output)
        say("Нормализация игровых событий")
        parsed_replay, mid, origin = _parser_result(completed, demo, output)
        # Only the decoder's private list is disposable. Callers of
        # _to_match with their own frame lists keep their original rows.
        if isinstance(parsed_replay.get("PlayerFrames"), list):
            parsed_replay["PlayerFrames"] = _consume_frames(parsed_replay["PlayerFrames"])
        match = _to_match(parsed_replay, source, mid)
        if origin:
            # Deliberately outside the dataclass, public perf and Match JSON.
            match._analysis_source = origin
        match.perf.update({
            "decompress_s": round(decompress_seconds, 4),
            "go_parse_s": round(time.perf_counter() - parse_started, 4),
            "total_parse_s": round(time.perf_counter() - started, 4),
        })
        return match
    except subprocess.TimeoutExpired as exc:
        raise GoParserError("Разбор демки превысил лимит 15 минут.") from exc
    except (OSError, EOFError) as exc:
        raise GoParserError(f"Ошибка чтения демки: {exc}") from exc
    finally:
        if owned:
            shutil.rmtree(temp_root, ignore_errors=True)
