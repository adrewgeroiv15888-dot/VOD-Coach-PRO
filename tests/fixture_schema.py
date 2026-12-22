"""Synthetic tabular fixture adapter used only by analyzer unit tests.

Column names are resolved from candidate lists and validated: if a REQUIRED logical column cannot be
found the load fails loudly with the columns that were actually present, instead of guessing."""
from __future__ import annotations

from typing import Any, Iterable, Optional

from vodcoach.models import Econ, Kill, Match, Round


class SchemaError(Exception):
    pass


SPECS = {
    "rounds": {
        "required": {"num": ["round_num", "round"], "start": ["start_tick", "start"],
                     "end": ["end_tick", "end"]},
        "optional": {"freeze_end": ["freeze_end_tick", "freeze_end"], "winner_side": ["winner_side", "winner"],
                     "official_end": ["official_end_tick"]},
    },
    "kills": {
        "required": {"tick": ["tick"], "attacker": ["attacker_steamid"], "victim": ["victim_steamid"],
                     "attacker_side": ["attacker_side"], "victim_side": ["victim_side"]},
        "optional": {"weapon": ["weapon", "weapon_name"], "headshot": ["headshot"],
                     "thrusmoke": ["thrusmoke", "thru_smoke"], "attackerblind": ["attackerblind", "attacker_blind"],
                     "noscope": ["noscope", "no_scope"], "penetrated": ["penetrated"], "assister": ["assister_steamid", "assister"]},
    },
    "round_economy": {
        "required": {"round": ["round_num", "round"], "side": ["side"], "value": ["equipment_value"],
                     "buy": ["buy_type"]},
        "optional": {"n": ["n_players"]},
    },
    "shots": {
        "required": {"tick": ["tick"], "player": ["steamid", "player_steamid", "attacker_steamid"],
                     "weapon": ["weapon", "weapon_name", "active_weapon"]},
        "optional": {},
    },
    "item_events": {
        "required": {"tick": ["tick"], "player": ["steamid", "player_steamid"], "item": ["item", "weapon", "name"]},
        "optional": {"action": ["action", "type"]},
    },
}


def resolve(dataset: str, columns: Iterable[str]) -> dict:
    cols = list(columns)
    spec = SPECS[dataset]
    out, missing = {}, []
    for logical, cands in spec["required"].items():
        hit = next((c for c in cands if c in cols), None)
        if hit is None:
            missing.append(f"{logical} (one of {cands})")
        else:
            out[logical] = hit
    if missing:
        raise SchemaError(f"Dataset '{dataset}': missing required columns {missing}. Present columns: {sorted(cols)}")
    for logical, cands in spec["optional"].items():
        hit = next((c for c in cands if c in cols), None)
        if hit:
            out[logical] = hit
    return out


def norm_side(v: Any) -> Optional[str]:
    if v is None:
        return None
    s = str(v).strip().lower()
    if s in ("2", "t", "terrorist", "terrorists"):
        return "T"
    if s in ("3", "ct", "counterterrorist", "counter-terrorist", "counterterrorists"):
        return "CT"
    return None


def norm_weapon(w: Any) -> str:
    s = str(w or "").lower().strip()
    return s[7:] if s.startswith("weapon_") else s


def _sid(v: Any) -> Optional[str]:
    if v is None:
        return None
    if isinstance(v, float):
        if v != v or v == 0 or not v.is_integer():
            return None
        v = int(v)  # never format a SteamID64 as 7.65e+16
    s = str(v)
    return None if s in ("", "0", "None", "nan") else s


def _b(v: Any) -> bool:
    return bool(v) if v is not None else False


def _rows(df: Any) -> tuple[list, list]:
    """Return (columns, list-of-dict rows) from a columnar frame or list of dicts."""
    if isinstance(df, list):
        return (list(df[0].keys()) if df else []), df
    if hasattr(df, "to_dicts"):
        return list(df.columns), df.to_dicts()
    if hasattr(df, "to_dict"):
        return list(df.columns), df.to_dict("records")
    raise SchemaError(f"Unsupported frame type {type(df)}")


def _opt_int(v):
    return None if v is None or (isinstance(v, float) and v != v) else int(v)


def build_match(*, match_id: str, map_name: str, tick_rate: float, rounds_df, kills_df, econ_df,
                players_df=None, shots_df=None, items_df=None, source_path: str = "") -> Match:
    warnings: list = []

    cols, rows = _rows(rounds_df)
    rm = resolve("rounds", cols)
    rounds = []
    for r in rows:
        rounds.append(Round(num=int(r[rm["num"]]), start_tick=int(r[rm["start"]]),
                            freeze_end_tick=_opt_int(r.get(rm["freeze_end"])) if "freeze_end" in rm else None,
                            end_tick=int(r[rm["end"]]),
                            winner_side=norm_side(r.get(rm.get("winner_side", ""), None)),
                            official_end_tick=_opt_int(r.get(rm["official_end"])) if "official_end" in rm else None))
    rounds.sort(key=lambda r: r.num)
    no_freeze = [r.num for r in rounds if r.freeze_end_tick is None]
    if no_freeze:
        warnings.append(f"freeze_end_tick неизвестен в раундах {no_freeze}: время внутри этих раундов не рассчитывается")

    def classify(tick: int):
        for r in rounds:
            if r.start_tick <= tick <= r.end_tick:
                return r.num, "in"
        for r in rounds:
            if r.official_end_tick is not None and r.end_tick < tick <= r.official_end_tick:
                return r.num, "post"
        return None, "out"

    def round_of(tick: int):
        rn, phase = classify(tick)
        return rn if phase == "in" else None

    cols, rows = _rows(kills_df)
    # An empty synthetic kill table has no inferable columns; it is still a valid
    # representation of a match with zero kills, so skip schema resolution.
    km = resolve("kills", cols) if rows else {}
    kills, post_kills, unassigned = [], [], []
    for r in rows:
        tick = int(r[km["tick"]])
        rn, phase = classify(tick)
        k = Kill(
            tick=tick, round=rn, attacker=_sid(r[km["attacker"]]), victim=_sid(r[km["victim"]]),
            attacker_side=norm_side(r[km["attacker_side"]]), victim_side=norm_side(r[km["victim_side"]]),
            weapon=norm_weapon(r.get(km.get("weapon", ""), "")),
            headshot=_b(r.get(km.get("headshot", ""))), thrusmoke=_b(r.get(km.get("thrusmoke", ""))),
            attackerblind=_b(r.get(km.get("attackerblind", ""))), noscope=_b(r.get(km.get("noscope", ""))),
            penetrated=int(r.get(km.get("penetrated", ""), 0) or 0),
            assister=_sid(r.get(km.get("assister", ""), None)))
        {"in": kills, "post": post_kills, "out": unassigned}[phase].append(k)
    kills.sort(key=lambda k: k.tick)
    raw_count = len(kills) + len(post_kills) + len(unassigned)
    if post_kills:
        pvp = sum(k.is_duel for k in post_kills)
        warnings.append(f"{len(post_kills)} убийств(а) после конца раунда (между end_tick и official_end_tick; раунды "
                        f"{sorted({k.round for k in post_kills})}) сохранены отдельно: между игроками — {pvp}; "
                        "в статистику дуэлей/разменов они не входят")
    if unassigned:
        pvp = [k for k in unassigned if k.is_duel]
        warnings.append(f"{len(unassigned)} убийств(а) вне окон раундов (разминка, пауза между раундами или после последнего раунда) "
                        f"не используются: между игроками — {len(pvp)}"
                        + (f" (тики {[k.tick for k in pvp][:5]})" if pvp else "")
                        + f", урон от мира/самоубийства/командные — {len(unassigned) - len(pvp)}")
    if "weapon" not in km:
        warnings.append("kills: нет колонки weapon — оружие убийств неизвестно, AWP-убийства не определяются")

    cols, rows = _rows(econ_df)
    m = resolve("round_economy", cols)
    econ = {}
    for r in rows:
        side = norm_side(r[m["side"]])
        if side is None:
            continue
        rn = int(r[m["round"]])
        econ[(rn, side)] = Econ(round=rn, side=side, equipment_value=int(r[m["value"]] or 0),
                                buy_type=str(r[m["buy"]]).lower(), n_players=int(r.get(m.get("n", ""), 5) or 5))

    players = {}
    if players_df is not None:
        cols, rows = _rows(players_df)
        for r in rows:
            sid = _sid(r.get("steamid"))
            if sid:
                players[sid] = {"name": str(r.get("name") or sid), "team": r.get("team_clan_name"), "user_id": r.get("user_id") or r.get("userid") or r.get("userID")}
    for k in kills:  # fallback roster
        for sid in (k.attacker, k.victim):
            if sid and sid not in players:
                players[sid] = {"name": sid, "team": None}

    awp_rounds, awp_shots = {}, {}
    shots_loaded = items_loaded = False
    if shots_df is not None:
        try:
            cols, rows = _rows(shots_df)
            m = resolve("shots", cols)
            shots_loaded = True
            for r in rows:
                if "awp" in norm_weapon(r[m["weapon"]]):
                    sid = _sid(r[m["player"]]); rn = round_of(int(r[m["tick"]]))
                    if sid and rn is not None:
                        awp_rounds.setdefault(sid, set()).add(rn)
                        d = awp_shots.setdefault(sid, {}); d[rn] = d.get(rn, 0) + 1
        except SchemaError as e:
            warnings.append(f"shots недоступны: {e}")
    else:
        warnings.append("shots: датасет не загружен — определение AWP-раундов менее точное")
    if items_df is not None:
        try:
            cols, rows = _rows(items_df)
            m = resolve("item_events", cols)
            items_loaded = True
            for r in rows:
                if "awp" in norm_weapon(r[m["item"]]):
                    act = str(r.get(m.get("action", ""), "")).lower()
                    if act and not any(a in act for a in ("purchase", "buy", "pickup", "pick")):
                        continue
                    sid = _sid(r[m["player"]]); rn = round_of(int(r[m["tick"]]))
                    if sid and rn is not None:
                        awp_rounds.setdefault(sid, set()).add(rn)
        except SchemaError as e:
            warnings.append(f"item_events недоступны: {e}")

    caps = {"weapon": "weapon" in km, "freeze_end": "freeze_end" in rm, "official_end": "official_end" in rm,
            "shots": shots_loaded, "item_events": items_loaded}
    return Match(match_id=match_id, map_name=map_name, tick_rate=float(tick_rate), rounds=rounds, kills=kills,
                 econ=econ, players=players, awp_rounds_hint=awp_rounds, awp_shots=awp_shots,
                 warnings=warnings, source_path=source_path, post_round_kills=post_kills,
                 unassigned_kills=unassigned, capabilities=caps, raw_kill_count=raw_count)
