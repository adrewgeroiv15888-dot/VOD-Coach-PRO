package parser

import (
	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/common"
	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/constants"
	st "github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/sendtables"
)

// A player can finish a round controlling a teammate bot after dying.
// Keep the freeze-end pawn and controller handles (including serial bits).
// Only HP follows the pawn. Kill, assist, side and participation use the event.
type healthPawn struct {
	pawn, controller st.Entity
	handle, owner    uint64
}

func healthHandle(e st.Entity, name string) uint64 {
	if e != nil {
		if v, ok := e.PropertyValue(name); ok {
			if h, ok := v.Any.(uint64); ok && h < constants.InvalidEntityHandleSource2 {
				return h
			}
		}
	}
	return 0
}

func (r *frameRecorder) rememberPawn(p *common.Player) {
	if r.pawns == nil || p.Entity == nil {
		return
	}
	if _, ok := r.pawns[p]; ok {
		return
	}
	pawn := p.PlayerPawnEntity()
	if pawn == nil {
		return
	}
	h := healthHandle(p.Entity, "m_hPawn")
	owner := healthHandle(pawn, "m_hController")
	if h != 0 && owner != 0 && h == healthHandle(p.Entity, "m_hPlayerPawn") &&
		int(h&constants.EntityHandleIndexMaskSource2) == pawn.ID() && int(owner&constants.EntityHandleIndexMaskSource2) == p.Entity.ID() {
		r.pawns[p] = healthPawn{pawn, p.Entity, h, owner}
	}
}

func (r *frameRecorder) healthOwner(p *common.Player) *common.Player {
	own, ok := r.pawns[p]
	if !ok || p.IsBot || p.Entity != own.controller || r.health[p] != 0 || (p.Team != common.TeamTerrorists && p.Team != common.TeamCounterTerrorists) {
		return p
	}
	h := healthHandle(p.Entity, "m_hPawn")
	if h == 0 || h == own.handle {
		return p
	}
	original := healthHandle(p.Entity, "m_hOriginalControllerOfCurrentPawn")
	var match *common.Player
	for bot, b := range r.pawns {
		if bot.IsBot && bot.Team == p.Team && bot.Entity == b.controller && h == b.handle && original == b.owner &&
			healthHandle(b.pawn, "m_hController") == own.owner {
			if match != nil {
				return p
			}
			match = bot
		}
	}
	if match != nil {
		return match
	}
	return p
}
