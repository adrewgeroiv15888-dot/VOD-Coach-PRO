package main

import (
	"bytes"
	"encoding/json"
	"testing"

	"github.com/adrewgeroiv15888-dot/vod-coach-pro/tools/cs2-replay-viewer/backend/parser"
	"github.com/adrewgeroiv15888-dot/vod-coach-pro/tools/cs2-replay-viewer/backend/serialize"
)

func TestPrivateWeapons(t *testing.T) {
	const id = 76561198000000042
	r := &parser.ReplayData{Header: parser.DemoHeader{TickRate: 64, MapName: "de_test"},
		Players:      []parser.PlayerInfo{{SteamID: id}, {SteamID: 2}, {SteamID: 3}, {SteamID: 4}},
		PlayerFrames: []parser.PlayerFrame{{Tick: 20, SteamID: id, Team: 3, IsAlive: true}},
		Rounds:       []parser.RoundData{{RoundNumber: 1, StartTick: 10, EndTick: 30}},
		Kills:        []parser.KillEvent{{Tick: 9, VictimSteamID: 2}, {Tick: 20, KillerSteamID: id, VictimSteamID: 2, AssisterSteamID: 4, Weapon: "Example", AssistedByFlash: true}, {Tick: 20, KillerSteamID: id, VictimSteamID: 3, Weapon: "Example", IsHeadshot: true}},
		ShotEvents:   []parser.ShotEvent{{Tick: 9, PlayerSteamID: id, Weapon: "Example"}, {Tick: 20, PlayerSteamID: id, Weapon: "Example"}, {Tick: 31, PlayerSteamID: id, Weapon: "Example"}}}
	data, _, err := project(r)
	var m report
	if err != nil || json.Unmarshal(data, &m) != nil || m.Weapons == nil || bytes.Contains(data, []byte("76561198000000042")) {
		t.Fatal("bad local report")
	}
	w := m.Weapons
	if len(w.Events) != 2 || w.Events[0].By != 1 || !w.Events[0].Flash || w.Events[0].Assist != 4 || !w.Events[1].HS || w.Shots[1]["Example"] != 1 {
		t.Fatal("incorrect attribution")
	}
	clean, err := serialize.Clean(r)
	if err != nil || bytes.Contains(clean, []byte("Example")) {
		t.Fatal("weapon disclosed")
	}
	r.Kills = make([]parser.KillEvent, 3000)
	for i := range r.Kills {
		r.Kills[i] = parser.KillEvent{Tick: 20, VictimSteamID: 2, Weapon: "Example"}
	}
	data, _, err = project(r)
	if err != nil || bytes.Contains(data, []byte("Weapons")) || len(data) > 128<<10 {
		t.Fatal("oversized optional data displaced core report")
	}
}
