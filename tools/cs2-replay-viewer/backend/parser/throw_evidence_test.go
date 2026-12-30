package parser

import (
	"testing"

	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/common"
	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/events"
)

func TestThrowEvidenceUsesFirstFrameAndDeduplicates(t *testing.T) {
	r := frameRecorder{playerStats: map[uint64]*playerStatTracker{}}
	projectile := &common.GrenadeProjectile{
		Thrower:        &common.Player{SteamID64: 1},
		WeaponInstance: &common.Equipment{Type: common.EqSmoke},
		Trajectory:     []common.TrajectoryEntry{{FrameID: 21, Tick: 3100}, {FrameID: 24, Tick: 3103}},
	}
	projectile.Trajectory[0].Position.X = 42
	e := events.GrenadeProjectileThrow{Projectile: projectile}
	r.recordGrenadeProjectileThrow(e)
	if len(r.throws) != 0 {
		t.Fatal("pre-match")
	}
	r.currentRound = &RoundData{RoundNumber: 1}
	r.recordGrenadeProjectileThrow(e)
	r.recordGrenadeProjectileThrow(e)
	if len(r.throws) != 1 || r.throws[0].Kind != "smoke" || r.throws[0].Tick != 21 || r.throws[0].Position[0] != 42 || r.playerStats[1].utilityThrows != 1 {
		t.Fatal("throw callback did not match evidence")
	}
	r.resetPreMatchStats()
	if len(r.throws) != 0 {
		t.Fatal("stale throw")
	}
}
