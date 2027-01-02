package parser

import (
	"fmt"

	dem "github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs"
	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/common"
	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/events"
)

// Entity destruction can be long after the last flame. Require both game
// events and the matching entity's replicated burning state at frame completion.
// Never use FadeTick (timer, destruction or round cleanup) for this layer.
func (r *frameRecorder) reviewFire(p dem.Parser) {
	type observation struct {
		entity      *common.Inferno
		tick, index int
		start       bool
	}
	var pending []observation
	// Optional detail has a separate work cap. Never drop center evidence.
	tracks := make(map[int]*common.Inferno)
	samples, started := 0, 0
	observe := func(id int, start bool) {
		if id <= 0 {
			return
		}
		inf := p.GameState().Infernos()[id]
		if inf == nil {
			return
		}
		index, ok := r.infernoNadeIndices[inf.UniqueID()]
		if !ok {
			return
		}
		if len(pending) >= 32 {
			r.nades[index].fireInvalid = true
			return
		}
		pending = append(pending, observation{inf, p.CurrentFrame(), index, start})
	}
	p.RegisterEventHandler(func(e events.FireGrenadeStart) { observe(e.GrenadeEntityID, true) })
	p.RegisterEventHandler(func(e events.FireGrenadeExpired) { observe(e.GrenadeEntityID, false) })
	p.RegisterEventHandler(func(events.FrameDone) {
		for _, v := range pending {
			n := &r.nades[v.index]
			if p.CurrentFrame() != v.tick+1 || p.GameState().Infernos()[v.entity.Entity.ID()] != v.entity || !burnState(v.entity, v.start) {
				n.fireInvalid = true
			}
			n.observeFire(v.tick, v.start)
			if !v.start || n.fireInvalid {
				delete(tracks, v.index)
			} else if len(tracks) < 16 && started < 256 {
				started++
				n.fireTrack = &fireTrack{last: v.tick - 1}
				tracks[v.index] = v.entity
			}
		}
		samples += len(tracks)
		for index, inf := range tracks {
			n := &r.nades[index]
			if samples > 65536 || p.GameState().Infernos()[inf.Entity.ID()] != inf ||
				!n.fireTrack.sample(p.CurrentFrame()-1, inf.Entity.PropertyValue) {
				n.fireTrack = nil
				delete(tracks, index)
			}

		}
		clear(pending)
		pending = pending[:0]
	})
}

func burnState(inf *common.Inferno, want bool) bool {
	e := inf.Entity
	prop := e.Property("m_fireCount")
	if prop == nil {
		return false
	}
	count, ok := prop.Value().Any.(int32)
	if !ok || count < 1 || count > 64 {
		return false
	}
	active := false
	for i := int32(0); i < count; i++ {
		flag := e.Property(fmt.Sprintf("m_bFireIsBurning.%04d", i))
		if flag == nil {
			return false
		}
		burning, ok := flag.Value().Any.(bool)
		if !ok {
			return false
		}
		active = active || burning
	}
	return active == want
}

func (n *NadeEvent) observeFire(tick int, start bool) {
	if n.fireInvalid || start == n.fireStarted || n.fireEnd != 0 || (start && tick != n.Tick) || (!start && tick <= n.Tick) {
		n.fireInvalid = true
		return
	}
	if start {
		n.fireStarted = true
	} else {
		n.fireEnd = tick
	}
}

func (n *NadeEvent) ReviewFireEnd() int {
	if n.fireInvalid || !n.fireStarted {
		return 0
	}
	return n.fireEnd
}
