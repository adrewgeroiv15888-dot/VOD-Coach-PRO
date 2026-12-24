package parser

import (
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
