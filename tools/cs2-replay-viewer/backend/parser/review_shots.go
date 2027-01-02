package parser

import (
	"iter"

	demo "github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs"
	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/common"
	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/constants"
	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/msg"
)

// RecordedShot is counting evidence only. Never manufacture a ShotEvent
// (eye position, aim or noise) from a transient bullet message.
type RecordedShot struct {
	Tick          int
	PlayerSteamID uint64
	Weapon        string
}

type fireKey struct {
	tick   int
	player uint64
}
type reviewFires map[fireKey]string

func (fires reviewFires) observe(tick int, roster demo.Participants, m *msg.CMsgTEFireBullets) {
	h := uint64(m.GetPlayer())
	gun := common.EquipmentIndexMapping[uint64(m.GetItemDefIndex())]
	if h == 0 || h >= constants.InvalidEntityHandleSource2 || !isShootingWeapon(&common.Equipment{Type: gun}) {
		return
	}
	u := roster.FindByPawnHandle(h)
	if u == nil || u.Entity == nil || u.SteamID64 == 0 || u.IsBot {
		return
	}
	// FindByPawnHandle matches only the entity index. Check the serial too.
	v, ok := u.Entity.PropertyValue("m_hPlayerPawn")
	full, valid := v.Any.(uint64)
	if !ok || !valid || full != h {
		return
	}
	k := fireKey{tick, u.SteamID64}
	if old, exists := fires[k]; exists && old != gun.String() {
		fires[k] = "" // contradictory evidence
		return
	}
	fires[k] = gun.String()
}

// RecordedShots selects one stream per player in the requested windows.
// LastShotTime can miss burst continuations and firing on the death tick.
// Only use FireBullets when it covers every original shot exactly. A missing
// anchor, shifted frame, duplicate original or conflicting gun keeps the baseline.
func (r *ReplayData) RecordedShots(inside func(int) bool) iter.Seq[RecordedShot] {
	return func(yield func(RecordedShot) bool) {
		covered := make(map[uint64]bool)
		seen := make(map[fireKey]bool)
		for _, s := range r.ShotEvents {
			if !inside(s.Tick) {
				continue
			}
			k := fireKey{s.Tick, s.PlayerSteamID}
			if len(r.reviewFires) > 0 {
				if _, known := covered[k.player]; !known {
					covered[k.player] = true
				}
				if seen[k] || s.Weapon == "" || r.reviewFires[k] != s.Weapon {
					covered[k.player] = false
				}
				seen[k] = true
			}
			if !yield(RecordedShot{s.Tick, k.player, s.Weapon}) {
				return
			}
		}
		for k, gun := range r.reviewFires {
			if gun == "" && inside(k.tick) {
				covered[k.player] = false
			}
		}
		for k, gun := range r.reviewFires {
			if covered[k.player] && !seen[k] && inside(k.tick) && !yield(RecordedShot{k.tick, k.player, gun}) {
				return
			}
		}
	}
}

// ReviewGlockSingle needs a live WeaponFire with an explicit selector state
// and independent bullet evidence for this player, weapon and exact frame.
func (r *ReplayData) ReviewGlockSingle(s ShotEvent) bool {
	return s.glockSingle && s.Weapon == "Glock-18" && s.PlayerSteamID != 0 && r.reviewFires[fireKey{s.Tick, s.PlayerSteamID}] == s.Weapon
}
