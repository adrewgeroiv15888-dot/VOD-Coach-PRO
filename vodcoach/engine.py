from __future__ import annotations

from dataclasses import dataclass, field

from .analyzers.awp import analyze_awp, detect_role
from .analyzers.context import player_side_info
from .analyzers.duels import analyze_duels
from .analyzers.micro import build_micro_analysis
from .analyzers.personal import build_personal_stats
from .analyzers.rounds import review_rounds
from .analyzers.team import analyze_team
from .evidence_timeline import build_evidence_timeline
from .models import Finding, Match, Role

ANALYSIS_VERSION = 5  # Observed HP deltas and separate post-score evidence.


@dataclass
class AnalysisResult:
    match_id: str
    map_name: str
    tick_rate: float
    steamid: str
    player_name: str
    role_requested: str
    role_used: str
    team_analysis: bool
    findings: list = field(default_factory=list)
    rounds: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    unknown_side_rounds: list = field(default_factory=list)
    personal_stats: dict = field(default_factory=dict)
    micro_analysis: dict = field(default_factory=dict)
    error_timeline: list = field(default_factory=list)
    map_snapshots: list = field(default_factory=list)
    smoke_effects: list = field(default_factory=list)
    grenade_trajectories: list = field(default_factory=list)
    item_events: list = field(default_factory=list)
    player_stats: dict = field(default_factory=dict)
    capabilities: dict = field(default_factory=dict)
    kills: list = field(default_factory=list)
    players: dict = field(default_factory=dict)
    kill_events: list = field(default_factory=list)
    shot_events: list = field(default_factory=list)
    damage_events: list = field(default_factory=list)
    bomb_events: list = field(default_factory=list)
    blind_events: list = field(default_factory=list)
    chat_events: list = field(default_factory=list)
    raw_events: list = field(default_factory=list)
    event_counts: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        from .timeline import decisions, timeline
        result = {"analysis_version": ANALYSIS_VERSION, "match_id": self.match_id, "map_name": self.map_name, "tick_rate": self.tick_rate, "steamid": self.steamid,
                "player_name": self.player_name, "role_requested": self.role_requested, "role_used": self.role_used,
                "team_analysis": self.team_analysis, "findings": [f.to_dict() for f in self.findings],
                "rounds": self.rounds, "warnings": self.warnings,
                "unknown_side_rounds": self.unknown_side_rounds, "personal_stats": self.personal_stats,
                "micro_analysis": self.micro_analysis, "error_timeline": self.error_timeline,
                "map_snapshots": self.map_snapshots, "smoke_effects": self.smoke_effects, "grenade_trajectories": self.grenade_trajectories, "item_events": self.item_events, "player_stats": self.player_stats, "capabilities": self.capabilities, "kills": self.kills, "players": self.players, "kill_events": self.kill_events,
                "shot_events": self.shot_events, "damage_events": self.damage_events, "bomb_events": self.bomb_events,
                "blind_events": self.blind_events, "chat_events": self.chat_events,
                "raw_events": self.raw_events, "event_counts": self.event_counts}


        from .analyzers.observations import observations, postplants

        result["observations"] = observations(result)
        result["postplants"] = postplants(result)
        from .analyzers.tactics import tactical_episodes
        result["tactical_episodes"] = tactical_episodes(result)
        result["tactical_episodes_version"] = 2
        result["timeline"] = timeline(result)
        result["decisions"] = decisions(result)
        return result


def analyze(match: Match, steamid: str, role: Role = Role.AUTO, team: bool = False) -> AnalysisResult:
    if steamid not in match.players:
        raise ValueError(f"Игрок {steamid} не найден в демке")
    role_used = detect_role(match, steamid) if role == Role.AUTO else role.value
    info = player_side_info(match, steamid)
    findings: list[Finding] = analyze_duels(match, steamid, sides=info.sides)
    if role_used == Role.AWPER.value:
        findings += analyze_awp(match, steamid, sides=info.sides)
    if team:
        findings += analyze_team(match, steamid, sides=info.sides)
    findings.sort(key=lambda f: (not f.is_issue, -f.severity))
    warnings = list(match.warnings)
    if info.unknown_rounds:
        warnings.append(f"Сторона игрока неизвестна в раундах {info.unknown_rounds} (в них нет убийств/смертей, по которым её можно вывести): "
                        "они не вошли в статистику по сторонам и командный анализ")
    warnings += [f"Противоречие в данных о сторонах: {c}" for c in info.conflicts]
    if role == Role.AUTO and not match.capabilities.get("weapon", True) and not match.awp_rounds_hint.get(steamid):
        warnings.append("Роль определена как rifler по умолчанию: недостаточно данных об оружии (нет kills.weapon, shots, item_events)")
    micro_analysis = build_micro_analysis(match, steamid)
    personal_stats = build_personal_stats(match, steamid, sides=info.sides)
    error_timeline = build_evidence_timeline(match, steamid, findings, personal_stats, micro_analysis)
    return AnalysisResult(match_id=match.match_id, map_name=match.map_name, tick_rate=match.tick_rate, steamid=steamid,
                          player_name=match.players[steamid]["name"], role_requested=role.value, role_used=role_used,
                          team_analysis=team, findings=findings, rounds=review_rounds(match, steamid, sides=info.sides),
                          warnings=warnings, unknown_side_rounds=info.unknown_rounds,
                          personal_stats=personal_stats,
                          micro_analysis=micro_analysis, error_timeline=error_timeline,
                          map_snapshots=match.map_snapshots, smoke_effects=match.smoke_effects, grenade_trajectories=match.grenade_trajectories, item_events=match.item_events, player_stats={pid: match.display_stats(pid) for pid in match.player_stats},
                          capabilities=match.capabilities,
                          kills=[{"tick": k.tick, "round": k.round, "attacker": k.attacker, "victim": k.victim,
                                  "attacker_side": k.attacker_side, "victim_side": k.victim_side,
                                  "weapon": k.weapon, "headshot": k.headshot, "thrusmoke": k.thrusmoke,
                                  "attackerblind": k.attackerblind, "noscope": k.noscope,
                                  "penetrated": k.penetrated, "assister": k.assister, "is_duel": k.is_duel}
                                 for k in match.kills],
                          players={pid: {"name": info.get("name"), "team": info.get("team"), "match_team": info.get("match_team")}
                                   for pid, info in match.players.items()},
                          kill_events=[
                              {"phase": phase, "tick": k.tick, "round": k.round,
                               "attacker": k.attacker, "victim": k.victim,
                               "attacker_name": match.players.get(k.attacker, {}).get("name", k.attacker),
                               "victim_name": match.players.get(k.victim, {}).get("name", k.victim),
                               "attacker_side": k.attacker_side, "victim_side": k.victim_side,
                               "weapon": k.weapon, "headshot": k.headshot, "thrusmoke": k.thrusmoke,
                               "attackerblind": k.attackerblind, "noscope": k.noscope,
                               "penetrated": k.penetrated, "assister": k.assister, "is_duel": k.is_duel}
                              for phase, group in (("round", match.kills),
                                                   ("post_round", match.post_round_kills),
                                                   ("unassigned", match.unassigned_kills))
                              for k in group],
                          shot_events=match.shot_events, damage_events=match.damage_events, bomb_events=match.bomb_events,
                          blind_events=match.blind_events, chat_events=match.chat_events,
                          raw_events=match.raw_events, event_counts=match.event_counts)
