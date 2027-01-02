package parser

import (
	"slices"
	"testing"

	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/common"
	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/msg"
	st "github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/sendtables"
)

type fireController struct {
	st.Entity
	handle uint64
}

func (c fireController) PropertyValue(name string) (st.PropertyValue, bool) {
	return st.PropertyValue{Any: c.handle}, name == "m_hPlayerPawn"
}

func TestReviewBulletEvidence(t *testing.T) {
	const h = uint32(1<<14 | 19)
	player := &common.Player{SteamID64: 1, Entity: fireController{handle: uint64(h)}}
	roster := &ownerRoster{found: map[uint64]*common.Player{uint64(h): player, 19: player}}
	r := ReplayData{reviewFires: make(reviewFires), ShotEvents: []ShotEvent{
		{Tick: 10, PlayerSteamID: 1, Weapon: "Glock-18"}, {Tick: 20, PlayerSteamID: 2, Weapon: "AK-47"},
	}}
	fire := func(tick int, handle, gun uint32) {
		r.reviewFires.observe(tick, roster, &msg.CMsgTEFireBullets{Player: &handle, ItemDefIndex: &gun})
	}
	fire(9, h, 4)
	fire(10, h, 4)
	fire(13, h, 4)
	fire(13, h, 4) // repeated transport
	fire(16, h, 4)
	fire(17, 19, 4) // stale serial
	fire(18, h, 44) // grenade
	fire(19, h, 0)
	fire(20, h, 7) // final shot, no weapon owner callback, simultaneous with another player
	fire(21, h, 7)
	if len(r.reviewFires) != 6 {
		t.Fatalf("unexpected evidence %v", r.reviewFires)
	}
	inside := func(tick int) bool { return tick >= 10 && tick <= 20 }
	counts := map[RecordedShot]int{}
	for s := range r.RecordedShots(inside) {
		counts[s]++
	}
	for _, want := range []RecordedShot{{10, 1, "Glock-18"}, {13, 1, "Glock-18"}, {16, 1, "Glock-18"}, {20, 1, "AK-47"}, {20, 2, "AK-47"}} {
		if counts[want] != 1 {
			t.Fatal(counts)
		}
	}
	if len(counts) != 5 || len(r.ShotEvents) != 2 {
		t.Fatal("changed native events or counted outside round")
	}
	fire(13, h, 7)
	if got := slices.Collect(r.RecordedShots(inside)); len(got) != 2 {
		t.Fatalf("conflicting weapons %v", got)
	}
}

func TestReviewShotsRequireFullCoverage(t *testing.T) {
	base := ShotEvent{Tick: 10, PlayerSteamID: 1, Weapon: "AK-47"}
	for _, shots := range [][]ShotEvent{
		nil, {base, base}, {base, {Tick: 11, PlayerSteamID: 1, Weapon: "AK-47"}}, {{Tick: 10, PlayerSteamID: 1, Weapon: "Glock-18"}},
	} {
		r := ReplayData{ShotEvents: shots, reviewFires: reviewFires{{10, 1}: "AK-47", {12, 1}: "AK-47"}}
		if got := slices.Collect(r.RecordedShots(func(int) bool { return true })); len(got) != len(shots) {
			t.Fatalf("partial or shifted stream %v", got)
		}
	}
}

func TestSingleCueNeedsSelectorAndExactBullet(t *testing.T) {
	r := ReplayData{reviewFires: reviewFires{{10, 1}: "Glock-18", {11, 1}: "USP-S", {12, 1}: ""}}
	s := ShotEvent{Tick: 10, PlayerSteamID: 1, Weapon: "Glock-18"}
	if r.ReviewGlockSingle(s) {
		t.Fatal("unknown mode")
	}
	s.glockSingle = true
	if !r.ReviewGlockSingle(s) {
		t.Fatal("missing single")
	}
	for _, tick := range []int{9, 11, 12} {
		s.Tick = tick
		if r.ReviewGlockSingle(s) {
			t.Fatal("unconfirmed")
		}
	}
	s.Tick = 10
	s.PlayerSteamID = 2
	if r.ReviewGlockSingle(s) {
		t.Fatal("other owner")
	}
}
