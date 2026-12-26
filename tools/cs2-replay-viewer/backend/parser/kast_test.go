package parser

import (
	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/common"
	"testing"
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
