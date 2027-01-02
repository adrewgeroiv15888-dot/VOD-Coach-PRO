package parser

import (
	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/common"
	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/events"
	st "github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/sendtables"
	"testing"
)

type hpEntity struct {
	st.Entity
	props map[string]uint64
}

func (e *hpEntity) PropertyValue(k string) (st.PropertyValue, bool) {
	v, ok := e.props[k]
	return st.PropertyValue{Any: v}, ok
}
func TestControlledBotHealth(t *testing.T) {
	for _, scenario := range []string{"confirmed", "wrong controller", "wrong serial", "other side", "not bot", "still alive", "new round", "new entity", "ambiguous"} {
		t.Run(scenario, func(t *testing.T) {
			actor := &hpEntity{props: map[string]uint64{"m_hPawn": 16389, "m_hOriginalControllerOfCurrentPawn": 12}}
			body := &hpEntity{props: map[string]uint64{"m_hController": 7}}
			p := &common.Player{SteamID64: 1, Team: common.TeamCounterTerrorists, Entity: actor}
			b := &common.Player{Team: p.Team, IsBot: true, Entity: &hpEntity{}}
			r := frameRecorder{pawns: map[*common.Player]healthPawn{p: {controller: actor, handle: 3, owner: 7}, b: {controller: b.Entity, pawn: body, handle: 16389, owner: 12}}, health: map[*common.Player]int{p: 0, b: 100}}
			switch scenario {
			case "wrong controller":
				body.props["m_hController"] = 8
			case "wrong serial":
				actor.props["m_hPawn"] = 5
			case "other side":
				b.Team = common.TeamTerrorists
			case "not bot":
				b.IsBot = false
			case "still alive":
				r.health[p] = 55
			case "new round":
				r.pawns = nil
			case "new entity":
				p.Entity = &hpEntity{props: actor.props}
			case "ambiguous":
				other := *b
				r.pawns[&other] = r.pawns[b]
			}
			if scenario != "confirmed" {
				if r.healthOwner(p) != p {
					t.Fatal("unconfirmed transfer")
				}
				return
			}
			loss, pre := r.observeHurt(events.PlayerHurt{Player: p, HealthDamage: 35, Health: 65, HealthDamageTaken: 35})
			if pre == nil || *pre != 100 || loss != 35 || r.health[p] != 0 || r.health[b] != 65 {
				t.Fatal("wrong pool")
			}
			loss, pre = r.observeHurt(events.PlayerHurt{Player: p, HealthDamage: 108, Health: 0, HealthDamageTaken: 0})
			if pre == nil || *pre != 65 || loss != 65 || r.health[b] != 0 {
				t.Fatal("lost lethal damage")
			}
		})
	}
}
func TestExplicitSelfDeathAssist(t *testing.T) {
	for _, scenario := range []string{"confirmed", "same tick", "no HP", "other target", "same team", "multiple", "missing board", "delta", "prior mismatch", "flash", "world"} {
		t.Run(scenario, func(t *testing.T) {
			a := &common.Player{SteamID64: 1, Team: common.TeamCounterTerrorists}
			v := &common.Player{SteamID64: 2, Team: common.TeamTerrorists}
			kill := events.Kill{Killer: v, Victim: v, Assister: a}
			hp := 83
			r := frameRecorder{currentRound: &RoundData{StartTick: 12, FreezetimeEndTick: 20}, roundPlayers: map[uint64]bool{1: true, 2: true},
				priorStats: map[uint64]*playerStatTracker{1: {}}, playerStats: map[uint64]*playerStatTracker{1: {}},
				board:        map[uint64]*scoreboardRow{1: {Tick: 60, Assists: 1}},
				damageEvents: []DamageEvent{{Tick: 30, AttackerSteamID: 1, VictimSteamID: 2, AttackerTeam: 3, VictimTeam: 2, HealthBefore: &hp, HealthAfter: 44, DamageHealthTaken: 39}}}
			prev := map[uint64]*scoreboardRow{1: {Tick: 8}}
			switch scenario {
			case "same tick":
				r.damageEvents[0].Tick = 40
			case "no HP":
				r.damageEvents[0].HealthBefore = nil
			case "other target":
				r.damageEvents[0].VictimSteamID = 3
			case "same team":
				v.Team = a.Team
			case "multiple":
				r.noteSelfAssist(kill, 39)
			case "missing board":
				prev = nil
			case "delta":
				r.board[1].Assists = 2
			case "prior mismatch":
				prev[1].Assists = 1
			case "flash":
				kill.AssistedFlash = true
			case "world":
				kill.Killer = nil
			}
			r.noteSelfAssist(kill, 40)
			r.kills = []KillEvent{{Tick: 40, KillerSteamID: 2, VictimSteamID: 2}}
			stats := &roundStats{assists: map[uint64]bool{}}
			r.confirmSelfAssists(prev, stats)
			want := scenario == "confirmed"
			if stats.assists[1] != want || (r.kills[0].AssisterSteamID == 1) != want || (r.playerStats[1].assists == 1) != want || r.playerStats[1].kills != 0 {
				t.Fatal("wrong credit")
			}
		})
	}
}
