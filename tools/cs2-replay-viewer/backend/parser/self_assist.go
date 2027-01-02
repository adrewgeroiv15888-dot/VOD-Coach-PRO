package parser

import "github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/events"

// Some self deaths explicitly name an opposing damage assister. A name in
// the event alone is insufficient. Require independent scoreboard agreement
// at the outcome, and do not invent a kill or a trade for the assister.
func (r *frameRecorder) noteSelfAssist(e events.Kill, tick int) {
	if e.AssistedFlash || e.Assister == nil || e.Killer != e.Victim || e.Victim == nil ||
		!opposingSides(e.Assister.Team, e.Victim.Team) || r.currentRound == nil ||
		r.currentRound.FreezetimeEndTick <= r.currentRound.StartTick || tick <= r.currentRound.FreezetimeEndTick {
		return
	}
	id, victim := e.Assister.SteamID64, e.Victim.SteamID64
	if id == 0 || victim == 0 || id == victim || !r.roundPlayers[id] || !r.roundPlayers[victim] {
		return
	}
	if r.selfAssists == nil {
		r.selfAssists = make(map[uint64]int)
	}
	if _, seen := r.selfAssists[id]; seen {
		r.selfAssists[id] = -1
		return
	}
	r.selfAssists[id] = -1
	for i := len(r.damageEvents) - 1; i >= 0; i-- {
		d := r.damageEvents[i]
		if d.Tick < r.currentRound.FreezetimeEndTick {
			break
		}
		if d.Tick < tick && d.AttackerSteamID == id && d.VictimSteamID == victim &&
			d.AttackerTeam == int(e.Assister.Team) && d.VictimTeam == int(e.Victim.Team) &&
			d.HealthBefore != nil && d.HealthAfter > 0 && d.DamageHealthTaken > 0 && *d.HealthBefore-d.HealthAfter == d.DamageHealthTaken {
			r.selfAssists[id] = len(r.kills)
			return
		}
	}
}

func (r *frameRecorder) confirmSelfAssists(previous map[uint64]*scoreboardRow, stats *roundStats) {
	for id, index := range r.selfAssists {
		before, after := previous[id], r.board[id]
		prior, now := r.priorStats[id], r.playerStats[id]
		if index < 0 || index >= len(r.kills) || before == nil || after == nil || prior == nil || now == nil ||
			before.Tick >= r.currentRound.StartTick || before.Assists != prior.assists ||
			after.Assists != now.assists+1 || after.Assists != before.Assists+1 {
			continue
		}
		k := &r.kills[index]
		if k.KillerSteamID != k.VictimSteamID || k.AssisterSteamID != 0 || k.Tick > after.Tick || k.Tick <= r.currentRound.FreezetimeEndTick {
			continue
		}
		k.AssisterSteamID = id
		now.assists++
		stats.assists[id] = true
	}
}
