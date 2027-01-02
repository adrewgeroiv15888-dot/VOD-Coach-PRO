package serialize

import (
	"testing"

	"github.com/adrewgeroiv15888-dot/vod-coach-pro/tools/cs2-replay-viewer/backend/parser"
	pb "github.com/adrewgeroiv15888-dot/vod-coach-pro/tools/cs2-replay-viewer/backend/protobuf"
	"google.golang.org/protobuf/proto"
)

func TestReplayDataToProtoRoundTrip(t *testing.T) {
	input := &parser.ReplayData{
		Header:           parser.DemoHeader{MapName: "de_mirage", TickRate: 64, TotalTicks: 4096, ServerName: "server", PlaybackTime: 64.5, BombTimeSeconds: 40},
		Map:              parser.MapData{Name: "de_mirage", PosX: 10, PosY: 20, Scale: 5.5, Rotate: 1, Zoom: 1.2, Width: 1024, Height: 1024},
		Players:          []parser.PlayerInfo{{SteamID: 76561198000000001, Name: "Player", Team: 2, Kills: 10, Deaths: 4, Assists: 3, ADR: 91.25, KAST: 72, Score: 18, TotalDamage: 1450}},
		Rounds:           []parser.RoundData{{RoundNumber: 1, StartTick: 64, EndTick: 900, WinnerTeam: 2, WinReason: "bomb", KillCount: 3, FreezetimeEndTick: 120}},
		Kills:            []parser.KillEvent{{Tick: 300, KillerSteamID: 76561198000000001, VictimSteamID: 76561198000000002, AssisterSteamID: 76561198000000003, Weapon: "ak47", IsHeadshot: true, AssistedByFlash: true, AttackerBlind: false, KillerAirborne: true, NoScope: false, ThroughSmoke: true, PenetratedObjects: 1, KillerX: 1.5, KillerY: 2.5, VictimX: 3.5, VictimY: 4.5}},
		Nades:            []parser.NadeEvent{{Tick: 200, ThrowerSteamID: 76561198000000001, NadeType: "smoke", StartX: 1, StartY: 2, StartZ: 3, EndX: 4, EndY: 5, EndZ: 6, Trajectory: []parser.TrajectoryPoint{{Tick: 201, X: 2, Y: 3, Z: 4}}, Trajectory3D: []parser.TrajectoryPoint{{Tick: 202, X: 3, Y: 4, Z: 5}}, DetonationTick: 240, FadeTick: 1400, EffectRadius: 144, ThrowerTeam: 2}},
		Flashes:          []parser.FlashEvent{{Tick: 310, PlayerSteamID: 76561198000000002, AttackerSteamID: 76561198000000001, DurationSeconds: 2.4, EndTick: 460, MaxAlpha: 255}},
		Noises:           []parser.NoiseEvent{{Tick: 320, EndTick: 325, SteamID: 76561198000000001, X: 1, Y: 2, Z: 3, Radius: 500, NoiseType: "shooting"}},
		Bombs:            []parser.BombEvent{{Tick: 400, EventType: "plant", PlayerSteamID: 76561198000000001, Site: "A", HasKit: true, X: 10, Y: 20, Z: 30}},
		DroppedEquipment: []parser.DroppedEquipment{{StartTick: 410, EndTick: 500, EquipmentName: "ak47", Category: "weapon", X: 5, Y: 6, Z: 7}},
		PlayerFrames:     []parser.PlayerFrame{{Tick: 300, SteamID: 76561198000000001, X: 1, Y: 2, Z: 3, Yaw: 90, Pitch: -5, Health: 100, Armor: 100, Weapon: "ak47", IsAlive: true, Utilities: []string{"smoke", "flash"}, HasBomb: true, IsReloading: true, ZoomLevel: 1, Magazine: new(int32), Reserve: nil, EyeX: 1.1, EyeY: 2.1, EyeZ: 3.1, HasEyePosition: true, IsDucking: true, OnGround: true, VelocityX: 100, VelocityY: 20, VelocityZ: 0, Team: 2, HasDefuseKit: true, Money: 4200}},
	}

	encoded, err := ReplayDataToProto(input)
	if err != nil {
		t.Fatalf("ReplayDataToProto returned error: %v", err)
	}
	var got pb.ReplayData
	if err := proto.Unmarshal(encoded, &got); err != nil {
		t.Fatalf("could not unmarshal protobuf: %v", err)
	}

	if got.GetHeader().GetMapName() != "de_mirage" || got.GetHeader().GetTickRate() != 64 {
		t.Fatalf("header was not preserved: %+v", got.GetHeader())
	}
	if got.GetMap().GetName() != "de_mirage" || got.GetMap().GetWidth() != 1024 {
		t.Fatalf("map was not preserved: %+v", got.GetMap())
	}
	if len(got.GetPlayers()) != 1 || got.GetPlayers()[0].GetSteamId() != 76561198000000001 || got.GetPlayers()[0].GetTotalDamage() != 1450 {
		t.Fatalf("player fields were not preserved: %+v", got.GetPlayers())
	}
	if len(got.GetRounds()) != 1 || got.GetRounds()[0].GetFreezetimeEndTick() != 120 {
		t.Fatalf("round fields were not preserved: %+v", got.GetRounds())
	}
	if len(got.GetKills()) != 1 || !got.GetKills()[0].GetIsHeadshot() || !got.GetKills()[0].GetThroughSmoke() {
		t.Fatalf("kill fields were not preserved: %+v", got.GetKills())
	}
	if len(got.GetNades()) != 1 || len(got.GetNades()[0].GetTrajectory_3D()) != 1 || got.GetNades()[0].GetDetonationTick() != 240 {
		t.Fatalf("nade fields were not preserved: %+v", got.GetNades())
	}
	if len(got.GetFlashes()) != 1 || got.GetFlashes()[0].GetEndTick() != 460 {
		t.Fatalf("flash fields were not preserved: %+v", got.GetFlashes())
	}
	if len(got.GetNoises()) != 1 || got.GetNoises()[0].GetNoiseType() != "shooting" {
		t.Fatalf("noise fields were not preserved: %+v", got.GetNoises())
	}
	if len(got.GetBombs()) != 1 || got.GetBombs()[0].GetEventType() != "plant" {
		t.Fatalf("bomb fields were not preserved: %+v", got.GetBombs())
	}
	if len(got.GetDroppedEquipment()) != 1 || got.GetDroppedEquipment()[0].GetEquipmentName() != "ak47" {
		t.Fatalf("dropped equipment was not preserved: %+v", got.GetDroppedEquipment())
	}
	if len(got.GetFrames()) != 1 || !got.GetFrames()[0].GetIsReloading() || got.GetFrames()[0].GetZoomLevel() != 1 || got.GetFrames()[0].GetVelocityX() != 100 || !got.GetFrames()[0].GetHasEyePosition() {
		t.Fatalf("player frame fields were not preserved: %+v", got.GetFrames())
	}
	if f := got.GetFrames()[0]; f.Magazine == nil || *f.Magazine != 0 || f.Reserve != nil {
		t.Fatal("empty magazine must remain distinct from unknown reserve")
	}
}

func TestReplayDataToProtoRejectsNil(t *testing.T) {
	if _, err := ReplayDataToProto(nil); err == nil {
		t.Fatal("expected an error for nil replay data")
	}
}
