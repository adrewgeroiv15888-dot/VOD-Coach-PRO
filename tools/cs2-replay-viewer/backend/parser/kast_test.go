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

func TestHealthLedgerCreditsActualDropAndSeparatesPostScore(t *testing.T) {
	a := &common.Player{SteamID64: 1, Team: common.TeamTerrorists}
	v := &common.Player{SteamID64: 2, Team: common.TeamCounterTerrorists}
	r := frameRecorder{currentRound: &RoundData{RoundNumber: 1}, health: map[*common.Player]int{v: 100},
		playerStats: map[uint64]*playerStatTracker{}, damageMap: map[uint64]map[uint64]int{}}
	hit := func(after, dmg int) {
		r.recordPlayerHurt(events.PlayerHurt{Attacker: a, Player: v, Health: after, HealthDamage: dmg, HealthDamageTaken: dmg}, damageClock{})
	}
	hit(99, 1)
	hit(96, 2)
	hit(96, 2)
	if len(r.damageEvents) != 2 || r.playerStats[1].totalDamage != 4 || r.playerStats[1].audit.Capped != 3 {
		t.Fatal("lost 1 HP or counted duplicate")
	}
	r.recordPlayerHurt(events.PlayerHurt{Player: v, Attacker: v, Health: 21, HealthDamage: 75, HealthDamageTaken: 75}, damageClock{})
	r.currentRound = nil
	r.postEnd = 101
	hit(0, 47)
	if r.playerStats[1].audit.Post != 21 || r.playerStats[1].totalDamage != 4 {
		t.Fatal("post-round overkill mixed into combat")
	}
}

func TestHealthLedgerUnknownAndWorldFlash(t *testing.T) {
	a := &common.Player{SteamID64: 1, Team: common.TeamTerrorists}
	v := &common.Player{SteamID64: 2, Team: common.TeamCounterTerrorists}
	r := frameRecorder{health: map[*common.Player]int{v: 100}}
	if _, known := r.observeHurt(events.PlayerHurt{Player: v, Health: 62, HealthDamage: 3}); known != nil {
		t.Fatal("unobserved gap")
	}
	if _, known := r.observeHurt(events.PlayerHurt{Player: &common.Player{SteamID64: 2}, Health: 59, HealthDamage: 3}); known != nil {
		t.Fatal("reused old connection")
	}
	k := events.Kill{Killer: v, Victim: v, Assister: a, AssistedFlash: true}
	if !r.validAssist(k) {
		t.Fatal("explicit flash on world death")
	}
	k.AssistedFlash = false
	if r.validAssist(k) {
		t.Fatal("inferred assist")
	}
	k.AssistedFlash = true
	k.Assister = v
	if r.validAssist(k) {
		t.Fatal("self assist")
	}
}

func TestCarriedFlashCountAndZeus(t *testing.T) {
	if !carriedItem(&common.Equipment{Type: common.EqZeus}) || carriedItem(nil) {
		t.Fatal("missing taser")
	}
	for _, c := range []struct {
		n     uint64
		items []string
		want  int
	}{
		{0, []string{"Flashbang"}, 1}, {2, []string{"Flashbang", "AK-47"}, 3},
		{2, []string{"Flashbang", "Flashbang"}, 2}, {2, []string{"AK-47"}, 1}, {3, []string{"Flashbang"}, 1},
	} {
		if got := len(completeFlashes(c.items, c.n)); got != c.want {
			t.Fatal(got, c)
		}
	}
}

func TestOnePointLossesAndMultiVictimTradeRemainNative(t *testing.T) {
	// Anonymized before/after/reported triples, including non-lethal hits.
	victim := &common.Player{}
	r := frameRecorder{health: map[*common.Player]int{}}
	total, reported := 0, 0
	for _, hit := range [][3]int{
		{71, 57, 13}, {25, 2, 22}, {74, 69, 4}, {69, 64, 4},
		{73, 45, 27}, {30, 27, 2}, {16, 9, 6}, {95, 44, 50},
	} {
		r.health[victim] = hit[0]
		loss, before := r.observeHurt(events.PlayerHurt{
			Player: victim, Health: hit[1], HealthDamage: hit[2], HealthDamageTaken: hit[2],
		})
		if before == nil || loss != hit[0]-hit[1] {
			t.Fatalf("lost measured HP difference for %v", hit)
		}
		total += loss
		reported += hit[2]
	}
	if total-reported != 8 {
		t.Fatal("event damage and HP loss conflated")
	}
	s := roundStats{trades: map[uint64]bool{}}
	side := common.TeamTerrorists
	s.creditTradedDeaths([]killRecord{
		{tick: 676, killer: 1, victim: 2, victimTeam: side},
		{tick: 740, killer: 1, victim: 3, victimTeam: side},
		{tick: 779, killer: 1, victim: 4, victimTeam: side},
	}, 5, side, 1, 851, 336)
	if !s.trades[3] || len(s.trades) != 3 {
		t.Fatal("native trades are not restricted to the last victim")
	}
}

func TestOutcomeSideUsesSameContributionAsMatch(t *testing.T) {
	r := frameRecorder{currentRound: &RoundData{Credits: map[uint64]RoundCredit{}}, playerTotalRounds: map[uint64]int{}, playerRoundContributions: map[uint64]int{}}
	// Flash assists enter the same assists set as other valid assists.
	s := &roundStats{assists: map[uint64]bool{1: true, 2: true}, trades: map[uint64]bool{1: true, 3: true}, deaths: map[uint64]bool{1: true, 3: true, 4: true}}
	for id := uint64(1); id <= 5; id++ {
		r.creditRound(id, 3, s, id >= 4)
		got := r.currentRound.Credits[id]
		want := 1
		if id == 4 {
			want = 0
		}
		if got.Side != 3 || got.Contributed != (want == 1) || r.playerTotalRounds[id] != 1 || r.playerRoundContributions[id] != want {
			t.Fatal(id, got)
		}
	}
	r.currentRound = &RoundData{Credits: map[uint64]RoundCredit{}}
	r.creditRound(1, 0, &roundStats{}, false)
	if r.playerTotalRounds[1] != 2 || r.playerRoundContributions[1] != 1 || r.currentRound.Credits[1].Side != 0 {
		t.Fatal("disconnect counted as survival or assigned to a side")
	}
}
