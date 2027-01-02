package parser

import (
	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/common"
	"os"
	"path/filepath"
	"testing"
)

func TestParseFileMissingPathReturnsError(t *testing.T) {
	_, err := ParseFile(filepath.Join(t.TempDir(), "missing.dem"))
	if err == nil {
		t.Fatal("expected an error for a missing demo")
	}
}

func TestParseFileRejectsInvalidDemo(t *testing.T) {
	path := filepath.Join(t.TempDir(), "invalid.dem")
	if err := os.WriteFile(path, []byte("not a Source 2 demo"), 0600); err != nil {
		t.Fatalf("write fixture: %v", err)
	}
	if _, err := ParseFile(path); err == nil {
		t.Fatal("expected an error for an invalid demo")
	}
}

func TestStatsAvailabilityAndAssists(t *testing.T) {
	var info PlayerInfo
	info.applyStats(nil)
	if info.StatsAvailable {
		t.Fatal("no tracker must not produce measured zeroes")
	}
	info.applyStats(&playerStatTracker{assists: 3, totalDamage: 100})
	if !info.StatsAvailable || info.Assists != 3 || info.TotalDamage != 100 || info.UtilityDamage != 0 {
		t.Fatalf("lost recorded stats: %+v", info)
	}
}

func TestPreMatchStatsAreNotAwardedToRoundOne(t *testing.T) {
	r := frameRecorder{
		playerStats: map[uint64]*playerStatTracker{1: {kills: 1, totalDamage: 50}},
		roundStats:  map[int]*roundStats{1: {kills: map[uint64]bool{1: true}}},
		kills:       []KillEvent{{Tick: 228}},
	}
	r.resetPreMatchStats()
	if len(r.playerStats) != 0 || len(r.roundStats) != 0 || len(r.kills) != 1 {
		t.Fatal("expected raw events only, without pre-match credits")
	}
}

func TestKnifeNeedsRoundEvidence(t *testing.T) {
	round := RoundData{RoundNumber: 1, StartTick: 100, KnifeOnly: true}
	if confirmedKnifeRound(round, []KillEvent{{Tick: 80, Weapon: "Knife"}}) {
		t.Fatal("warmup knife kill leaked into pistol round")
	}
	if !confirmedKnifeRound(round, []KillEvent{{Tick: 140, Weapon: "Knife"}}) {
		t.Fatal("confirmed knife round included")
	}
	round.RoundNumber = 2
	if confirmedKnifeRound(round, []KillEvent{{Tick: 140, Weapon: "Knife"}}) {
		t.Fatal("dropped competitive round")
	}
}

func TestSlotReuseAndRoundRestart(t *testing.T) {
	r := frameRecorder{currentRound: &RoundData{RoundNumber: 2}, priorStats: map[uint64]*playerStatTracker{10: {kills: 1}}, playerStats: map[uint64]*playerStatTracker{10: {kills: 2}}}
	first := &common.Player{IsBot: true, EntityID: 1, Name: "Same"}
	next := &common.Player{IsBot: true, EntityID: 1, Name: "Same"}
	if r.playerID(first) == r.playerID(next) || r.playerID(first) == 0 {
		t.Fatal("bot slot reused")
	}
	first.SteamID64 = 10
	next.SteamID64 = 10
	if r.playerID(first) != r.playerID(next) {
		t.Fatal("reconnected user lost")
	}
	r.rollbackIncompleteRound()
	if r.playerStats[10].kills != 1 || r.currentRound != nil {
		t.Fatal("abandoned round counted")
	}
}

func TestAfterFreezeDebit(t *testing.T) {
	zero, vest := 0, 650
	b := PlayerBuy{Team: 3, Money: 800, Spent: &zero, EquipmentValue: 200, Weapons: []string{"USP-S"}}
	if b.confirmsDebit(3, 800, 0) || b.confirmsDebit(3, 150, 0) ||
		b.confirmsDebit(2, 150, 650) || !b.confirmsDebit(3, 150, 650) {
		t.Fatal("require same side and matching cash and spend deltas")
	}
	b.AfterFreeze = &PlayerBuy{Money: 150, Spent: &vest}
	if b.confirmsDebit(3, 150, 650) || !b.confirmsDebit(3, 100, 700) {
		t.Fatal("use the most recent debit")
	}
	b.AfterFreeze, b.Spent = nil, nil
	if b.confirmsDebit(3, 150, 650) {
		t.Fatal("unknown spending must not be inferred")
	}
}

func TestReviewInventoryKeepsBombWithoutDesktopLoadout(t *testing.T) {
	p := &common.Player{Inventory: map[int]*common.Equipment{
		1: nil, 2: {Type: common.EqAK47}, 3: {Type: common.EqBomb},
	}}
	for _, carried := range []bool{true, false} {
		if !carried {
			delete(p.Inventory, 3)
		}
		var full, review PlayerFrame
		(&frameRecorder{}).recordLoadout(p, &full)
		(&frameRecorder{mode: browserReview}).recordLoadout(p, &review)
		if full.HasBomb != carried || review.HasBomb != carried || len(full.Utilities) == 0 || review.Utilities != nil {
			t.Fatal("review must keep bomb possession and leave desktop equipment intact")
		}
	}
}
