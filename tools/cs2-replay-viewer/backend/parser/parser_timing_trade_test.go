package parser

import "testing"

func TestTicksForSecondsUsesDemoTickRate(t *testing.T) {
	tests := []struct {
		name     string
		rate     float64
		seconds  float64
		expected int
	}{
		{name: "64 tick smoke", rate: 64, seconds: 18, expected: 1152},
		{name: "128 tick smoke", rate: 128, seconds: 18, expected: 2304},
		{name: "32 tick decoy", rate: 32, seconds: 15, expected: 480},
		{name: "fallback tick rate", rate: 0, seconds: 7, expected: 448},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if got := ticksForSeconds(tt.seconds, tt.rate); got != tt.expected {
				t.Fatalf("ticksForSeconds(%v, %v) = %d, want %d", tt.seconds, tt.rate, got, tt.expected)
			}
		})
	}
}

func TestPlayerFrameSampleIntervalMaintainsTargetRate(t *testing.T) {
	tests := []struct {
		rate     float64
		expected int
	}{
		{rate: 32, expected: 2},
		{rate: 64, expected: 4},
		{rate: 128, expected: 8},
		{rate: 0, expected: 4},
	}
	for _, tt := range tests {
		if got := playerFrameSampleIntervalForRate(tt.rate); got != tt.expected {
			t.Errorf("playerFrameSampleIntervalForRate(%v) = %d, want %d", tt.rate, got, tt.expected)
		}
	}
}

func TestIsTradeKillRequiresAvengingThePreviousKiller(t *testing.T) {
	previous := killRecord{tick: 100, killer: 11, victim: 22}
	if !isTradeKill(previous, 11, 120, 256, true) {
		t.Fatal("expected teammate's kill of the previous killer to count as a trade")
	}
	if isTradeKill(previous, 22, 120, 256, true) {
		t.Fatal("a kill of someone other than the previous killer must not count as a trade")
	}
	if isTradeKill(previous, 11, 400, 256, true) {
		t.Fatal("a kill outside the trade window must not count as a trade")
	}
	if isTradeKill(previous, 11, 120, 256, false) {
		t.Fatal("a trade requires the previous victim to be the current killer's teammate")
	}
	if isTradeKill(previous, 11, 99, 256, true) {
		t.Fatal("an event before the previous kill must not count as a trade")
	}
}

func TestParticipatedInRoundExcludesDisconnectedInactiveRosterEntries(t *testing.T) {
	stats := &roundStats{
		kills:   map[uint64]bool{10: true},
		assists: map[uint64]bool{},
		deaths:  map[uint64]bool{20: true},
		trades:  map[uint64]bool{},
	}
	if !participatedInRound(stats, 10, false) {
		t.Fatal("player with a kill must count as having played the round")
	}
	if !participatedInRound(stats, 20, false) {
		t.Fatal("player who died during the round must count as having played it")
	}
	if !participatedInRound(stats, 30, true) {
		t.Fatal("player alive at round end must count as having played it")
	}
	if participatedInRound(stats, 40, false) {
		t.Fatal("inactive disconnected roster entry must not inflate rounds played")
	}
	if participatedInRound(nil, 40, false) {
		t.Fatal("missing round stats and no alive state must not count")
	}
}
