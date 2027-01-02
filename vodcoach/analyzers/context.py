"""Shared derived state: alive counts, trades, first real duel, and side/team inference."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from ..models import Kill, Match

TRADE_WINDOW_S = 5.25  # project trade-detection window
FLIP = {"T": "CT", "CT": "T"}


@dataclass
class KillCtx:
    kill: Kill
    t_before: int
    ct_before: int
    time_in_round: float | None  # None when the round's freeze_end_tick is unknown
    traded: bool  # an enemy-caused death avenged by a teammate within TRADE_WINDOW_S
    teammates_alive_before: int
    trade_kill: bool = False

    @property
    def is_duel(self) -> bool:
        return self.kill.is_duel

    @property
    def tradeable(self) -> bool:
        """Only deaths caused by an enemy player can be traded; world/suicide/team-kill deaths cannot."""
        return self.is_duel and self.teammates_alive_before > 0


def _initial_alive_count(match: Match, rnd_num: int, side: str) -> int:
    economy = getattr(match, "econ", {}).get((rnd_num, side))
    if economy is not None and int(economy.n_players) > 0:
        return int(economy.n_players)

    snapshots = [
        row for row in getattr(match, "map_snapshots", [])
        if int(row.get("round") or 0) == rnd_num and row.get("side") == side
    ]
    if snapshots:
        first_tick = min(int(row.get("tick") or 0) for row in snapshots)
        first_rows = [
            row for row in snapshots
            if int(row.get("tick") or 0) == first_tick and row.get("is_alive") is not False
        ]
        player_ids = {str(row.get("steamid")) for row in first_rows if row.get("steamid")}
        if player_ids:
            return len(player_ids)

    warning = (
        f"Раунд {rnd_num}: стартовая численность {side} не извлечена из экономики или позиций; "
        "для расчёта численного преимущества используется допущение 5v5."
    )
    warnings = getattr(match, "warnings", None)
    if isinstance(warnings, list) and warning not in warnings:
        warnings.append(warning)
    return 5


def round_timeline(match: Match, rnd_num: int) -> list[KillCtx]:
    rnd = match.round_by_num(rnd_num)
    if rnd is None:
        return []
    kills = sorted((k for k in match.kills if k.round == rnd_num), key=lambda k: k.tick)
    responses = set()
    alive = {s: _initial_alive_count(match, rnd_num, s) for s in ("T", "CT")}
    out = []
    window = int(TRADE_WINDOW_S * match.tick_rate)
    for i, k in enumerate(kills):
        t_b, ct_b = alive["T"], alive["CT"]
        traded = False
        if k.is_duel:
            for index, j in enumerate(kills[i + 1:], i + 1):
                if j.tick - k.tick > window:
                    break
                if j.is_duel and j.victim == k.attacker and j.attacker_side == k.victim_side:
                    responses.add(index)
                    traded = True
                    break
        mates = (t_b if k.victim_side == "T" else ct_b) - 1
        t = None if rnd.freeze_end_tick is None else max(0.0, (k.tick - rnd.freeze_end_tick) / match.tick_rate)
        out.append(KillCtx(kill=k, t_before=t_b, ct_before=ct_b, time_in_round=t, traded=traded,
                           teammates_alive_before=mates, trade_kill=i in responses))
        if k.victim_side in alive:
            alive[k.victim_side] = max(0, alive[k.victim_side] - 1)
    return out


def first_duel(tl: list[KillCtx]) -> KillCtx | None:
    """First kill of the round between two enemy players (skips suicides / world / team kills)."""
    return next((c for c in tl if c.is_duel), None)


# ------------------------------------------------------------------ sides
@dataclass
class SideInfo:
    sides: dict = field(default_factory=dict)          # round -> "T"/"CT" (only rounds where it is known)
    unknown_rounds: list = field(default_factory=list)  # rounds where the side could not be determined
    conflicts: list = field(default_factory=list)       # human-readable contradictions found in the data


def _observations(match: Match):
    obs: dict[int, dict[str, str]] = {}
    conflicts = []
    for k in match.kills:
        for sid, side in ((k.attacker, k.attacker_side), (k.victim, k.victim_side)):
            if sid and side:
                d = obs.setdefault(k.round, {})
                if sid in d and d[sid] != side:
                    conflicts.append(f"раунд {k.round}: игрок {sid} замечен на обеих сторонах")
                else:
                    d.setdefault(sid, side)
    return obs, conflicts


class _Parity:
    """Union-find with parity: same team (0) / opposite team (1)."""

    def __init__(self):
        self.parent, self.par = {}, {}

    def find(self, x):
        if x not in self.parent:
            self.parent[x], self.par[x] = x, 0
        if self.parent[x] == x:
            return x
        p = self.parent[x]
        root = self.find(p)
        self.par[x] ^= self.par[p]
        self.parent[x] = root
        return root

    def union(self, a, b, diff) -> bool:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return (self.par[a] ^ self.par[b]) == diff
        self.parent[rb] = ra
        self.par[rb] = self.par[a] ^ self.par[b] ^ diff
        return True


def player_side_info(match: Match, sid: str) -> SideInfo:
    """Side of the player's team per round, derived ONLY from observed kills: any teammate/enemy seen in a round
    reveals the player's side there (teams are reconstructed from who shared a side in which round).
    No assumption about half-time or overtime swaps is made; rounds without information stay unknown."""
    obs, conflicts = _observations(match)
    uf = _Parity()
    for rn in sorted(obs):
        items = list(obs[rn].items())
        a_sid, a_side = items[0]
        uf.find(a_sid)
        for p_sid, p_side in items[1:]:
            if not uf.union(a_sid, p_sid, 0 if p_side == a_side else 1):
                conflicts.append(f"раунд {rn}: стороны игроков {a_sid} и {p_sid} противоречат составам команд из других раундов")
    info = SideInfo(conflicts=conflicts)

    # Killfeed cannot reveal a player's side in a round with no recorded kills.
    # The parser also stores direct team observations in sampled player frames;
    # use those only as a fallback, and never let them silently override a
    # contradictory side reconstructed from kill events.
    frame_sides: dict[int, set[str]] = {}
    for row in getattr(match, "map_snapshots", []) or []:
        if str(row.get("steamid") or "") != str(sid):
            continue
        side = str(row.get("side") or "").upper()
        if side in ("T", "CT") and row.get("round") is not None:
            frame_sides.setdefault(int(row["round"]), set()).add(side)

    if sid in uf.parent:
        root, my_par = uf.find(sid), uf.par[sid]
        for rd in match.rounds:
            votes = Counter()
            for p_sid, p_side in obs.get(rd.num, {}).items():
                if uf.find(p_sid) != root:
                    continue
                votes[p_side if (uf.par[p_sid] ^ my_par) == 0 else FLIP[p_side]] += 1
            if len(votes) == 1:
                info.sides[rd.num] = next(iter(votes))
            elif len(votes) > 1:
                info.sides[rd.num] = votes.most_common(1)[0][0]
                info.conflicts.append(f"раунд {rd.num}: наблюдения дают разные стороны игрока {sid}: {dict(votes)}")

    for round_num, observed_sides in frame_sides.items():
        if len(observed_sides) != 1:
            info.conflicts.append(
                f"раунд {round_num}: позиционные кадры дают разные стороны игрока {sid}: {sorted(observed_sides)}"
            )
            continue
        frame_side = next(iter(observed_sides))
        kill_side = info.sides.get(round_num)
        if kill_side is None:
            info.sides[round_num] = frame_side
        elif kill_side != frame_side:
            info.conflicts.append(
                f"раунд {round_num}: сторона игрока {sid} по killfeed ({kill_side}) "
                f"не совпадает с позиционными кадрами ({frame_side}); сохранена сторона killfeed"
            )

    info.unknown_rounds = [r.num for r in match.rounds if r.num not in info.sides]
    return info


def player_side_by_round(match: Match, sid: str) -> dict[int, str]:
    return player_side_info(match, sid).sides


def fmt_time(sec: float | None) -> str:
    if sec is None:
        return "?"
    return f"{int(sec // 60)}:{int(sec % 60):02d}"
