package serialize

import (
	"bytes"
	"testing"

	"github.com/adrewgeroiv15888-dot/vod-coach-pro/tools/cs2-replay-viewer/backend/parser"
	pb "github.com/adrewgeroiv15888-dot/vod-coach-pro/tools/cs2-replay-viewer/backend/protobuf"
	"google.golang.org/protobuf/proto"
)

func TestLocalClean(t *testing.T) {
	r := &parser.ReplayData{
		Header:       parser.DemoHeader{ServerName: "private", MapName: "de_example"},
		VoicePackets: 100,
		Players:      []parser.PlayerInfo{{SteamID: 444444, Name: "private"}, {SteamID: 555555, Name: "private"}},
		Rounds:       []parser.RoundData{{RoundNumber: 1, WinReason: "private"}},
		Kills:        []parser.KillEvent{{KillerSteamID: 444444, VictimSteamID: 555555, Weapon: "private", AssisterSteamID: 666666}},
		Bombs:        []parser.BombEvent{{EventType: "planted", PlayerSteamID: 444444, Site: "private"}},
		PlayerFrames: []parser.PlayerFrame{{SteamID: 555555, Tick: 4, X: 7, Money: 800, Weapon: "private", Utilities: []string{"private"}}, {SteamID: 444444, Tick: 4}},
	}
	b, e := Clean(r)
	if e != nil {
		t.Fatal(e)
	}
	var v pb.ReplayData
	if proto.Unmarshal(b, &v) != nil || bytes.Contains(b, []byte("private")) || v.Map != nil ||
		len(v.Frames) != 2 || v.Frames[0].SteamId != 1 || v.Frames[1].SteamId != 2 || v.Frames[1].X != 7 || v.Frames[1].Money != 0 ||
		v.Players[1].Name != "Игрок 2" || v.Kills[0].AssisterSteamId != 0 || v.Kills[0].VictimSteamId != 2 || v.Bombs[0].PlayerSteamId != 1 {
		t.Fatal("wrong public projection")
	}
	if r.PlayerFrames[0].Weapon != "private" || r.Players[0].SteamID != 444444 {
		t.Fatal("modified original")
	}
	r.PlayerFrames[1].SteamID = 666666
	if _, e = Clean(r); e == nil {
		t.Fatal("unknown participant")
	}
	r.Players[0].SteamID = 555555
	if _, e = Clean(r); e == nil {
		t.Fatal("duplicate roster")
	}
}
