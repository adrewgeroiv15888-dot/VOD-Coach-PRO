package parser

import (
	"testing"

	demo "github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs"
	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/common"
	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/constants"
	st "github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/sendtables"
)

type clockEntity struct {
	st.Entity
	fields map[string]any
}

func (e clockEntity) PropertyValue(key string) (st.PropertyValue, bool) {
	v, ok := e.fields[key]
	return st.PropertyValue{Any: v}, ok
}

func TestDefuseClockUsesPairedServerDeadlines(t *testing.T) {
	e := clockEntity{fields: map[string]any{"m_bBombTicking": true, "m_bBeingDefused": true, "m_bBombDefused": false,
		"m_flC4Blow": float32(200), "m_flDefuseCountDown": float32(198.5), "m_flTimerLength": float32(35), "m_flDefuseLength": float32(7)}}
	if c := readClock(e, 64); c == nil || *c != (DefuseClock{64, 2240, 448, 96}) {
		t.Fatalf("clock %+v", c)
	}
	for key, v := range e.fields {
		delete(e.fields, key)
		if readClock(e, 64) != nil {
			t.Fatal("missing", key)
		}
		e.fields[key] = v
	}
	for _, invalid := range []float32{0, 160, 207, 198.501} {
		e.fields["m_flDefuseCountDown"] = invalid
		if readClock(e, 64) != nil {
			t.Fatal("invalid deadline", invalid)
		}
	}
	e.fields["m_flDefuseCountDown"] = float32(201)
	if c := readClock(e, 64); c == nil || c.MarginTicks != -64 {
		t.Fatal("late start")
	}
	if readClock(e, 0) != nil || readClock(e, 64.5) != nil {
		t.Fatal("unknown or fractional clock")
	}
}

type clockState struct {
	*ownerState
	entities map[int]st.Entity
}

func (s clockState) Entities() map[int]st.Entity { return s.entities }

type clockParser struct {
	ownerParser
	gs clockState
}

func (p clockParser) GameState() demo.GameState { return p.gs }
func (clockParser) CurrentFrame() int           { return 101 }

func TestDefuserIdentityAndExplicitKit(t *testing.T) {
	const h = uint64(2<<constants.MaxEdictBitsSource2 | 7)
	pawn := &testObject{class: "CCSPlayerPawn", serial: 2}
	kit := map[string]any{"m_pItemServices.m_bHasDefuser": false}
	controller := map[string]any{"m_hPlayerPawn": h}
	user := &common.Player{SteamID64: 11, Entity: clockEntity{fields: controller}}
	bomb := clockEntity{Entity: &testObject{class: "CPlantedC4"}, fields: map[string]any{
		"m_hBombDefuser": h, "m_bBombTicking": true, "m_bBeingDefused": true, "m_bBombDefused": false,
		"m_flC4Blow": float32(200), "m_flDefuseCountDown": float32(198), "m_flTimerLength": float32(35), "m_flDefuseLength": float32(7)}}
	p := clockParser{gs: clockState{&ownerState{roster: &ownerRoster{found: map[uint64]*common.Player{h: user}}}, map[int]st.Entity{5: bomb, 7: clockEntity{pawn, kit}}}}
	check := func(want bool) {
		t.Helper()
		r := frameRecorder{bombs: []BombEvent{{Tick: 100, EventType: "defuse_start", PlayerSteamID: 11}}}
		r.captureDefuseClock(p)
		if (r.bombs[0].Clock != nil) != want {
			t.Fatal("unexpected clock availability")
		}
	}
	check(true)
	pawn.serial++
	check(false)
	pawn.serial--
	controller["m_hPlayerPawn"] = h + 1
	check(false)
	controller["m_hPlayerPawn"] = h
	user.SteamID64++
	check(false)
	user.SteamID64--
	kit["m_pItemServices.m_bHasDefuser"] = true
	check(false)
	delete(kit, "m_pItemServices.m_bHasDefuser")
	check(false)
}
