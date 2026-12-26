package parser

import (
	"testing"

	demoinfocs "github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs"
	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/common"
	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/events"
)

func TestKASTCreditsTradedVictimsOnly(t *testing.T) {
	s := roundStats{trades: map[uint64]bool{}}
	ct := common.TeamCounterTerrorists
	s.creditTradedDeaths([]killRecord{
		{tick: 100, killer: 1, victim: 2, victimTeam: ct},
		{tick: 101, killer: 1, victim: 3, victimTeam: ct},
		{tick: 99, killer: 1, victim: 4, victimTeam: ct},
		{tick: 120, killer: 1, victim: 5, victimTeam: common.TeamTerrorists},
		{tick: 130, killer: 1, victim: 6, victimTeam: ct},
	}, 6, ct, 1, 436, 336)
	if !s.trades[2] || !s.trades[3] || len(s.trades) != 2 {
		t.Fatalf("traded victims: %v", s.trades)
	}
}

func TestFreezeRestartPreservesEarlierRounds(t *testing.T) {
	r := frameRecorder{
		currentRound: &RoundData{StartTick: 200, RoundNumber: 2},
		priorStats:   map[uint64]*playerStatTracker{1: {deaths: 1}},
		playerStats:  map[uint64]*playerStatTracker{1: {deaths: 3}, 2: {deaths: 1}},
		roundStats:   map[int]*roundStats{1: {}, 2: {}},
		kills:        []KillEvent{{Tick: 100}, {Tick: 210}, {Tick: 250}},
		damageEvents: []DamageEvent{{Tick: 100}, {Tick: 210}},
		recentKills:  []killRecord{{tick: 250}},
	}
	r.discardFreezeCombat()
	if len(r.kills) != 1 || len(r.damageEvents) != 1 || len(r.recentKills) != 0 ||
		r.playerStats[1].deaths != 1 || r.playerStats[2] != nil || r.roundStats[2] != nil || r.roundStats[1] == nil {
		t.Fatal("restart contaminated the live round or destroyed earlier combat")
	}
	r.playerStats[1].deaths++
	if r.priorStats[1].deaths != 1 {
		t.Fatal("live stats aliased rollback state")
	}
}

func TestOnlyLiveBotsReachReplay(t *testing.T) {
	r := frameRecorder{}
	inactive := r.playerID(&common.Player{IsBot: true})
	live := r.playerID(&common.Player{IsBot: true})
	r.playerTotalRounds = map[uint64]int{live: 1}
	r.playerFrames = []PlayerFrame{{SteamID: inactive}, {SteamID: live}, {SteamID: 42}}
	r.dropFreezeOnlyBotFrames()
	if len(r.playerFrames) != 2 || r.playerFrames[0].SteamID != live || r.playerFrames[1].SteamID != 42 {
		t.Fatal("filter must keep live bots and human frames")
	}
}

type damageClock struct{ demoinfocs.Parser }

func (damageClock) CurrentFrame() int { return 100 }

func TestUtilityDamageUsesVictimAndRemainingHealth(t *testing.T) {
	r := frameRecorder{
		currentRound: &RoundData{RoundNumber: 2},
		playerStats:  map[uint64]*playerStatTracker{},
		damageMap:    map[uint64]map[uint64]int{},
	}
	hit := events.PlayerHurt{
		Attacker:     &common.Player{SteamID64: 1, Team: common.TeamTerrorists},
		Player:       &common.Player{SteamID64: 2, Team: common.TeamCounterTerrorists},
		Weapon:       &common.Equipment{Type: common.EqHE},
		HealthDamage: 70, HealthDamageTaken: 12,
	}
	r.recordPlayerHurt(hit, damageClock{})
	r.recordPlayerHurt(hit, damageClock{})
	a, v := r.playerStats[1], r.playerStats[2]
	if a.totalDamage != 12 || a.utilityDamage != 12 || a.utilityDamageTaken != 0 || v == nil || v.utilityDamageTaken != 12 {
		t.Fatal("duplicate, overkill or utility recipient attribution error")
	}
}
