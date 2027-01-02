"""Core data types. Everything the analyzers emit is a Finding with an explicit epistemic level."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum


class Level(str, Enum):
    FACT = "fact"              # measured directly from the demo
    CONCLUSION = "conclusion"  # statistical inference from measured facts
    HYPOTHESIS = "hypothesis"  # plausible explanation that the demo alone cannot confirm


class Role(str, Enum):
    RIFLER = "rifler"
    AWPER = "awper"
    AUTO = "auto"
    ENTRY = "entry"
    SUPPORT = "support"
    LURKER = "lurker"
    IGL = "igl"
    ANCHOR = "anchor"
    ROTATOR = "rotator"


@dataclass
class Evidence:
    round: int
    tick: int | None
    time_in_round: float | None
    text: str


@dataclass
class Finding:
    key: str
    title: str
    level: Level
    confidence: float | None  # FACT: 1.0 (measured); CONCLUSION: computed posterior probability; HYPOTHESIS: None
    summary: str
    category: str
    evidence: list = field(default_factory=list)
    alternatives: list = field(default_factory=list)
    side: str | None = None
    metrics: dict = field(default_factory=dict)
    severity: float = 0.0
    is_issue: bool = False
    method: str = "rule-based statistics (not a machine-learning model)"

    @property
    def confidence_label(self) -> str:
        if self.level == Level.FACT:
            return "измерено парсером"
        if self.level == Level.HYPOTHESIS or self.confidence is None:
            return "не оценивается (гипотеза — проверить по VOD)"
        c = self.confidence
        return "высокая" if c >= 0.9 else "средняя" if c >= 0.75 else "низкая"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["level"] = self.level.value
        d["confidence_label"] = self.confidence_label
        return d


# ---- normalized match model (independent of the parser) ----

@dataclass
class Round:
    num: int
    start_tick: int
    freeze_end_tick: int | None  # None when the parser did not provide it -> no in-round times
    end_tick: int
    winner_side: str | None  # "T" / "CT"
    official_end_tick: int | None = None
    win_reason: str | None = None


@dataclass
class Kill:
    tick: int
    round: int | None
    attacker: str | None
    victim: str | None
    attacker_side: str | None
    victim_side: str | None
    weapon: str = ""
    headshot: bool = False
    thrusmoke: bool = False
    attackerblind: bool = False
    noscope: bool = False
    penetrated: int = 0
    assister: str | None = None

    @property
    def is_duel(self) -> bool:
        """A kill of one player by an enemy player (not suicide / world damage / team kill)."""
        return bool(self.attacker and self.victim and self.attacker != self.victim
                    and self.attacker_side and self.victim_side and self.attacker_side != self.victim_side)


@dataclass
class Econ:
    round: int
    side: str
    equipment_value: int
    buy_type: str  # pistol / eco / force / full
    n_players: int


@dataclass
class Match:
    match_id: str
    map_name: str
    tick_rate: float
    rounds: list
    kills: list
    econ: dict  # (round, side) -> Econ
    players: dict  # steamid -> {"name": str, "team": str|None}
    awp_rounds_hint: dict = field(default_factory=dict)  # steamid -> set(round) from shots/items
    awp_shots: dict = field(default_factory=dict)  # steamid -> {round: shots}
    warnings: list = field(default_factory=list)
    source_path: str = ""
    post_round_kills: list = field(default_factory=list)   # kills in (end_tick, official_end_tick] of their round
    unassigned_kills: list = field(default_factory=list)   # kills outside every round window (warmup, gaps, after last round)
    capabilities: dict = field(default_factory=dict)       # which optional datasets/columns were really available
    raw_kill_count: int = 0                                # kills received from the parser (= kills+post+unassigned)
    perf: dict = field(default_factory=dict)               # measured parse timings / row counts (filled by the loader)
    map_snapshots: list = field(default_factory=list)        # sampled player positions/yaw/health for round playback
    micro_frames: list = field(default_factory=list)         # 16 Hz movement/stance telemetry for micro-mechanics analysis
    smoke_effects: list = field(default_factory=list)
    grenade_trajectories: list = field(default_factory=list) # observed per-tick projectile paths from the demo
    item_events: list = field(default_factory=list) # per-player purchases, pickups and drops for round HUD
    player_stats: dict = field(default_factory=dict) # Go parser scoreboard: K/D/A, ADR and KAST
    shot_events: list = field(default_factory=list)  # all parsed shots with tick and player state
    damage_events: list = field(default_factory=list)  # all parsed player_hurt events
    bomb_events: list = field(default_factory=list)  # pickup/drop/plant/defuse/explosion events
    bomb_time_seconds: float = 40.0  # authoritative timer from demo header
    blind_events: list = field(default_factory=list)  # flash blind events where available
    chat_events: list = field(default_factory=list)  # recorded text chat only; not voice
    raw_events: list = field(default_factory=list)  # additional high-value raw game events
    event_counts: dict = field(default_factory=dict)  # event names/counts present in the demo

    def display_stats(self, sid: str) -> dict:
        row = self.player_stats.get(sid, {})
        board = row.get("scoreboard")
        return {**row, **board} if board else row

    def round_by_num(self, n: int) -> Round | None:
        for r in self.rounds:
            if r.num == n:
                return r
        return None
