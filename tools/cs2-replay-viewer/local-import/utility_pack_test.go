package main

import (
	"bytes"
	"compress/gzip"
	"encoding/json"
	"github.com/adrewgeroiv15888-dot/vod-coach-pro/tools/cs2-replay-viewer/backend/parser"
	"io"
	"testing"
)

func TestRestoreUtilityBudget(t *testing.T) {
	u := &utilityReport{Totals: map[byte]utilityTotals{1: {Throws: 943}}}
	for i := 0; i < 943; i++ {
		u.Events = append(u.Events, utilityEvent{Tick: i + 1, By: 1, Kind: "smoke", XYZ: &[3]float32{float32(i) / 3, -1.0625, 100}})
	}
	baseline := map[string]any{"Utility": u, "GlockV1": make([]byte, 51*5), "FirePointsV1": []byte{1, 2, 3}, "DefuseV1": []int{1}, "Weapons": map[string]int{"Shots": 88}}
	meta, _ := json.Marshal(baseline)
	baseline["padding"] = string(bytes.Repeat([]byte{'x'}, (128<<10)-len(meta)-20))
	meta, _ = json.Marshal(baseline)
	full := report{Utility: u}
	if !bytes.Equal(meta, restoreLayers(meta, full)) {
		t.Fatal("no gain")
	}
	full.StepsV2 = make([]byte, 8192*17)
	if !bytes.Equal(meta, restoreLayers(meta, full)) {
		t.Fatal("partial steps")
	}
	full.SmokeV1 = [][5]float64{{11, 22, 33, 44, 55}}
	out := restoreLayers(meta, full)
	var after map[string]json.RawMessage
	if len(out) > 128<<10 || json.Unmarshal(out, &after) != nil || after["StepsV2"] != nil || after["SmokeV1"] == nil {
		t.Fatal("budget")
	}
	for k, v := range baseline {
		b, _ := json.Marshal(v)
		if k != "Utility" && !bytes.Equal(b, after[k]) {
			t.Fatal(k)
		}
	}
	var encoded struct {
		EventsGzipV1 []byte
		Totals       map[byte]utilityTotals
	}
	if json.Unmarshal(after["Utility"], &encoded) != nil || encoded.Totals[1] != u.Totals[1] {
		t.Fatal("totals")
	}
	z, err := gzip.NewReader(bytes.NewReader(encoded.EventsGzipV1))
	if err != nil {
		t.Fatal(err)
	}
	defer z.Close()
	b, err := io.ReadAll(z)
	expected, _ := json.Marshal(u.Events)
	if err != nil || !bytes.Equal(b, expected) {
		t.Fatal("events")
	}
	duplicate := u.Events[0]
	xyz := *duplicate.XYZ
	duplicate.XYZ = &xyz
	u.Events = append(u.Events, duplicate)
	if packUtility(u) != nil {
		t.Fatal("duplicate")
	}
}

func TestRestoredStepsFromDirectProjection(t *testing.T) {
	r := &parser.ReplayData{
		Header:       parser.DemoHeader{TickRate: 64, MapName: "de_test"},
		Players:      []parser.PlayerInfo{{SteamID: 42, StatsAvailable: true, RoundsPlayed: 1, UtilityThrows: 1300}},
		PlayerFrames: []parser.PlayerFrame{{Tick: 20, SteamID: 42, Team: 3, IsAlive: true}},
		Rounds:       []parser.RoundData{{RoundNumber: 1, StartTick: 10, EndTick: 6000}},
	}
	for i := 0; i < 1300; i++ {
		r.Throws = append(r.Throws, parser.ThrowEvidence{Tick: 11 + i, SteamID: 42, Kind: "smoke", Position: &[3]float32{1, 2, 3}})
	}
	for i := 0; i < 3200; i++ {
		r.Noises = append(r.Noises, parser.NoiseEvent{Tick: 11 + i, SteamID: 42, NoiseType: "footstep", X: 1})
	}
	old, frames, e := projectWithUtility(r, false)
	if e != nil || bytes.Contains(old, []byte("StepsV")) || !bytes.Contains(old, []byte(`"Events":[`)) {
		t.Fatal("legacy selection")
	}
	out, other, e := project(r)
	var m report
	if e != nil || len(out) > 128<<10 || !bytes.Equal(frames, other) || !bytes.Contains(out, []byte("EventsGzipV1")) || json.Unmarshal(out, &m) != nil || len(m.StepsV3) != 6+3200*15 {
		t.Fatal("missing steps")
	}
}
