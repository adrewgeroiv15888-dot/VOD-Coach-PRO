"""Factual per-round review: economy of both teams, kill timeline with alive counts, player involvement."""
from __future__ import annotations

from ..models import Match
from .context import fmt_time, player_side_by_round, round_timeline


def review_rounds(match: Match, sid: str, *, sides: dict[int, str] | None = None) -> list[dict]:
    if sides is None:
        sides = player_side_by_round(match, sid)
    names = {k: v["name"] for k, v in match.players.items()}
    post_by_round: dict[int, list] = {}
    for k in match.post_round_kills:
        post_by_round.setdefault(k.round, []).append(k)
    out = []
    for rd in match.rounds:
        my = sides.get(rd.num)
        en = None if my is None else ("CT" if my == "T" else "T")
        tl = round_timeline(match, rd.num)
        events, flags = [], []
        if my is None:
            flags.append("Сторона игрока в этом раунде неизвестна (нет ни одного убийства/смерти, по которым её можно вывести)")
        for c in tl:
            k = c.kill
            events.append({
                "time": fmt_time(c.time_in_round),
                "clock_time": (fmt_time(max(0.0, 115.0 - c.time_in_round)) if c.time_in_round is not None else "?"),
                "tick": k.tick,
                "attacker": names.get(k.attacker, k.attacker), "victim": names.get(k.victim, k.victim),
                "assister": names.get(k.assister, k.assister) if k.assister else None,
                "attacker_side": k.attacker_side, "victim_side": k.victim_side,
                "weapon": k.weapon, "headshot": k.headshot, "alive_before": f"{c.t_before}T v {c.ct_before}CT",
                "trade_kill": c.trade_kill, "traded": c.traded, "is_duel": c.is_duel, "involves_player": sid in (k.attacker, k.victim),
            })
            if k.victim == sid and my:
                mine_before = c.t_before if my == "T" else c.ct_before
                theirs_before = c.ct_before if my == "T" else c.t_before
                if mine_before > theirs_before:
                    flags.append(f"Смерть игрока при перевесе {mine_before}v{theirs_before} ({fmt_time(c.time_in_round)})")
                if c.tradeable and not c.traded:
                    flags.append(f"Смерть без размена ({fmt_time(c.time_in_round)}), живых тиммейтов: {c.teammates_alive_before}")
        post = [{"tick": k.tick, "attacker": names.get(k.attacker, k.attacker), "victim": names.get(k.victim, k.victim),
                 "weapon": k.weapon, "is_duel": k.is_duel,
                 "ticks_after_round_end": k.tick - rd.end_tick} for k in post_by_round.get(rd.num, [])]
        e_my = match.econ.get((rd.num, my)) if my else None
        e_en = match.econ.get((rd.num, en)) if en else None
        out.append({
            "round": rd.num, "start_tick": rd.start_tick, "freeze_end_tick": rd.freeze_end_tick, "end_tick": rd.end_tick,
            "player_side": my, "winner_side": rd.winner_side,
            "win_reason": rd.win_reason,
            "won": (rd.winner_side == my) if (my and rd.winner_side) else None,
            "own_buy": e_my.buy_type if e_my else None, "own_equipment": e_my.equipment_value if e_my else None,
            "enemy_buy": e_en.buy_type if e_en else None, "enemy_equipment": e_en.equipment_value if e_en else None,
            "kills": events, "post_round_kills": post, "flags": flags,
            "time_known": rd.freeze_end_tick is not None,
        })
    wins = losses = 0
    known = True
    for row in out:
        known = known and row["won"] is not None
        wins += row["won"] is True
        losses += row["won"] is False
        row["score"] = [wins, losses] if known else None
    return out
