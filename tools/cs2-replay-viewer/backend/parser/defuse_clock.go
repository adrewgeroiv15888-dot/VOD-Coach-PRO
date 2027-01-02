package parser

import (
	"math"

	demo "github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs"
	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/constants"
	st "github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/sendtables"
)

// Private local review evidence. These deadlines share a server clock, whose
// origin need not agree with CurrentFrame or even IngameTick / TickRate.
type DefuseClock struct {
	Rate, TimerTicks, DurationTicks, MarginTicks int
}

func clockValue(e st.Entity, name string) any {
	v, ok := e.PropertyValue(name)
	if !ok {
		return nil
	}
	return v.Any
}

func readClock(bomb st.Entity, rate float64) *DefuseClock {
	if !(rate >= 1 && rate <= 1024 && rate == math.Trunc(rate)) ||
		clockValue(bomb, "m_bBombTicking") != true || clockValue(bomb, "m_bBeingDefused") != true ||
		clockValue(bomb, "m_bBombDefused") != false {
		return nil
	}
	ticks := func(key string) int {
		v, ok := clockValue(bomb, key).(float32)
		x := float64(v) * rate
		if !ok || !(x >= 1 && x < 1<<31 && x == math.Trunc(x)) {
			return 0
		}
		return int(x)
	}
	blow, end := ticks("m_flC4Blow"), ticks("m_flDefuseCountDown")
	timer, duration := ticks("m_flTimerLength"), ticks("m_flDefuseLength")
	if blow <= timer || end <= duration || timer == 0 || duration == 0 || end-duration <= blow-timer || end-duration >= blow {
		return nil
	}
	return &DefuseClock{int(rate), timer, duration, blow - end}
}

// Sample once after the start packet's entity updates, never during a
// partial property callback. FrameDone increments CurrentFrame by one.
func (r *frameRecorder) captureDefuseClock(p demo.Parser) {
	if len(r.bombs) == 0 {
		return
	}
	event := &r.bombs[len(r.bombs)-1]
	if event.EventType != "defuse_start" || event.Tick+1 != p.CurrentFrame() || event.PlayerSteamID == 0 {
		return
	}
	gs := p.GameState()
	var bomb st.Entity
	for _, e := range gs.Entities() {
		if e.ServerClass().Name() != "CPlantedC4" {
			continue
		}
		if bomb != nil {
			return
		}
		bomb = e
	}
	if bomb == nil {
		return
	}
	h, ok := clockValue(bomb, "m_hBombDefuser").(uint64)
	if !ok || h == 0 || h >= constants.InvalidEntityHandleSource2 {
		return
	}
	u := gs.Participants().FindByPawnHandle(h)
	if u == nil || u.IsBot || u.SteamID64 != event.PlayerSteamID || u.Entity == nil || clockValue(u.Entity, "m_hPlayerPawn") != h {
		return
	}
	pawn := gs.Entities()[int(h)&constants.EntityHandleIndexMaskSource2]
	if pawn == nil || pawn.SerialNum() != int(h>>constants.MaxEdictBitsSource2) ||
		clockValue(pawn, "m_pItemServices.m_bHasDefuser") != event.HasKit {
		return
	}
	event.Clock = readClock(bomb, p.TickRate())
}
