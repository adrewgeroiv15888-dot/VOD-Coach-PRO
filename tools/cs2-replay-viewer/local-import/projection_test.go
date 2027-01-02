package main

import (
	"bytes"
	"encoding/binary"
	"encoding/json"
	"hash/crc32"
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

func TestUtilityPrivateEvidence(t *testing.T) {
	const id = 76561198000000042
	hp := 20
	r := &parser.ReplayData{
		Header:       parser.DemoHeader{TickRate: 64, MapName: "de_test"},
		Players:      []parser.PlayerInfo{{SteamID: id, StatsAvailable: true, RoundsPlayed: 1, UtilityThrows: 1, UtilityDamage: 8, EnemiesFlashed: 1}, {SteamID: 2}},
		PlayerFrames: []parser.PlayerFrame{{Tick: 20, SteamID: id, Team: 3, IsAlive: true}},
		Rounds:       []parser.RoundData{{RoundNumber: 1, StartTick: 10, EndTick: 30}},
		Nades:        []parser.NadeEvent{{Tick: 14, ThrowerSteamID: id, NadeType: "molotov", DetonationTick: 18}},
		Throws:       []parser.ThrowEvidence{{Tick: 9, SteamID: id, Kind: "decoy"}, {Tick: 12, SteamID: id, Kind: "hegrenade", Position: &[3]float32{1, 2, 3}}},
		DamageEvents: []parser.DamageEvent{{Tick: 17, AttackerSteamID: id, VictimSteamID: 2, Weapon: "HE Grenade", HealthBefore: &hp, HealthAfter: 12, DamageHealthTaken: 8}, {Tick: 17, AttackerSteamID: id, VictimSteamID: 2, Weapon: "Molotov", DamageHealthTaken: 9}, {Tick: 17, AttackerSteamID: id, VictimSteamID: 2, Weapon: "Smoke Grenade", DamageHealthTaken: 2}},
		Flashes:      []parser.FlashEvent{{Tick: 17, AttackerSteamID: id, PlayerSteamID: 2, DurationSeconds: 1.5}, {Tick: 31, AttackerSteamID: id, PlayerSteamID: 2, DurationSeconds: 1}},
	}
	b, _, err := project(r)
	var m report
	if err != nil || json.Unmarshal(b, &m) != nil || m.Utility == nil || bytes.Contains(b, []byte("76561198000000042")) {
		t.Fatal("missing or unsafe report")
	}
	a := m.Utility.Events
	if len(a) != 4 || a[0].Tick != 12 || a[0].XYZ[2] != 3 || a[1].HP != 8 || a[2].HP != 0 || a[3].Seconds != 1.5 || a[3].Target != 2 || m.Utility.Totals[1].Throws != 1 {
		t.Fatal("incorrect projection")
	}
	before, err := serialize.Clean(r)
	r.Throws = nil
	after, err2 := serialize.Clean(r)
	if err != nil || err2 != nil || !bytes.Equal(before, after) {
		t.Fatal("Clean changed with private throws")
	}
	r.Throws = make([]parser.ThrowEvidence, 4097)
	b, _, err = project(r)
	if err != nil || bytes.Contains(b, []byte("Utility")) || !bytes.Contains(b, []byte("Weapons")) {
		t.Fatal("overflow displaced report")
	}
}

func TestPrivateWeaponDamage(t *testing.T) {
	var p parser.PlayerInfo
	if err := json.Unmarshal([]byte(`{"SteamID":76561198000000042,"RoundsPlayed":1,"StatsAvailable":true,"TotalDamage":43,"DamageAudit":{"Live":43}}`), &p); err != nil {
		t.Fatal(err)
	}
	before, second := 100, 80
	a := parser.DamageEvent{Tick: 15, AttackerSteamID: p.SteamID, VictimSteamID: 2, AttackerTeam: 2, VictimTeam: 3, Weapon: "Shotgun", HealthBefore: &before, HealthAfter: 80, DamageHealthTaken: 20}
	b, c, team, warm := a, a, a, a
	b.HealthBefore = &second
	b.HealthAfter = 77
	b.DamageHealthTaken = 3
	c.VictimSteamID = 3
	team.VictimTeam = 2
	warm.Tick = 9
	r := &parser.ReplayData{Header: parser.DemoHeader{TickRate: 64}, DamageMeasured: true, Players: []parser.PlayerInfo{p, {SteamID: 2}, {SteamID: 3}}, Rounds: []parser.RoundData{{RoundNumber: 1, StartTick: 10, EndTick: 30}}, PlayerFrames: []parser.PlayerFrame{{SteamID: p.SteamID, Tick: 15, Team: 2}}, DamageEvents: []parser.DamageEvent{warm, a, b, c, team}}
	read := func() *weaponReport {
		meta, _, err := project(r)
		var out report
		if err != nil || json.Unmarshal(meta, &out) != nil || out.Weapons == nil || bytes.Contains(meta, []byte("76561198000000042")) {
			t.Fatal("invalid projection")
		}
		return out.Weapons
	}
	h := read().Damage[1]
	if h == nil || h.Total != 43 || len(h.Events) != 3 || h.Events[1].HP != 3 || h.Events[2].Target != 3 {
		t.Fatal("lost multi-hit or misattributed HP")
	}
	clean, err := serialize.Clean(r)
	if err != nil || bytes.Contains(clean, []byte("Shotgun")) {
		t.Fatal("private damage leaked")
	}
	for _, bad := range []func(*parser.DamageEvent){
		func(d *parser.DamageEvent) { d.HealthBefore = nil }, func(d *parser.DamageEvent) { d.Weapon = "" }, func(d *parser.DamageEvent) { d.VictimSteamID = 99 }, func(d *parser.DamageEvent) { d.HealthAfter = 79 }, func(d *parser.DamageEvent) { d.AttackerTeam = 0 },
	} {
		r.DamageEvents[1] = a
		bad(&r.DamageEvents[1])
		if read().Damage[1] != nil {
			t.Fatal("invalid event accepted")
		}
	}
	r.DamageEvents[1] = a
	r.Players[0].TotalDamage++
	if read().Damage[1] != nil {
		t.Fatal("bad audit")
	}
	r.Players[0] = p
	r.DamageMeasured = false
	if read().Damage[1] != nil {
		t.Fatal("missing channel")
	}
	r.DamageMeasured = true
	r.DamageEvents = []parser.DamageEvent{a, a}
	r.Players[0].TotalDamage = 40
	r.Players[0].DamageAudit.Live = 40
	if read().Damage[1] != nil {
		t.Fatal("duplicate damage")
	}
	r.Rounds[0].EndTick = 4000
	r.DamageEvents = make([]parser.DamageEvent, 3000)
	for i := range r.DamageEvents {
		r.DamageEvents[i] = a
		r.DamageEvents[i].Tick += i
	}
	r.Players[0].TotalDamage = 60000
	r.Players[0].DamageAudit.Live = 60000
	if read().Damage != nil {
		t.Fatal("oversized damage displaced core report")
	}
}

func TestReviewFrameBoundary(t *testing.T) {
	r := &parser.ReplayData{Header: parser.DemoHeader{TickRate: 64, MapName: "de_test"},
		Players: []parser.PlayerInfo{{SteamID: 1}, {SteamID: 2}},
		Rounds:  []parser.RoundData{{RoundNumber: 1, StartTick: 1, EndTick: 100}},
		PlayerFrames: []parser.PlayerFrame{{Tick: 10, SteamID: 1, Team: 2, IsAlive: true,
			Weapon: "AWP", HasBomb: true, Utilities: []string{"example"}, SpottedBy: []uint64{2}, FlashActive: true}},
	}
	snapshot := func() [][]byte {
		m, f, e := project(r)
		if e != nil {
			t.Fatal(e)
		}
		c, e := serialize.Clean(r)
		if e != nil {
			t.Fatal(e)
		}
		return [][]byte{m, f, c}
	}
	full := snapshot()
	f := &r.PlayerFrames[0]
	f.Utilities, f.SpottedBy, f.FlashActive = nil, nil, false
	for i, b := range snapshot() {
		if !bytes.Equal(b, full[i]) {
			t.Fatalf("review projection %d needs a desktop field", i)
		}
	}
	f.HasBomb = false
	if bytes.Equal(snapshot()[2], full[2]) {
		t.Fatal("C4 evidence lost")
	}
}

// Desktop rejects event ADR when live + post does not match the final board.
// Without outcome credits this still produces indistinguishable legacy reports.
func TestSideCoverageNeedsOutcomeAndBoard(t *testing.T) {
	var p parser.PlayerInfo
	if err := json.Unmarshal([]byte(`{"SteamID":1,"RoundsPlayed":2,"StatsAvailable":true,"ADR":10,"TotalDamage":20,"DamageAudit":{"Live":20,"Capped":20,"Post":5},"Board":{"Tick":57,"Damage":25}}`), &p); err != nil {
		t.Fatal(err)
	}
	hp := 100
	r := &parser.ReplayData{
		Header: parser.DemoHeader{TickRate: 64}, DamageMeasured: true,
		Players:      []parser.PlayerInfo{p, {SteamID: 2}},
		Rounds:       []parser.RoundData{{RoundNumber: 1, StartTick: 10, EndTick: 30}, {RoundNumber: 2, StartTick: 31, EndTick: 60}},
		PlayerFrames: []parser.PlayerFrame{{Tick: 15, SteamID: 1, Team: 3, IsAlive: true}, {Tick: 15, SteamID: 2, Team: 2, IsAlive: true}, {Tick: 40, SteamID: 1, Team: 2, IsAlive: true}, {Tick: 40, SteamID: 2, Team: 3, IsAlive: true}},
		DamageEvents: []parser.DamageEvent{{Tick: 15, AttackerSteamID: 1, VictimSteamID: 2, AttackerTeam: 3, VictimTeam: 2, Weapon: "AK", HealthBefore: &hp, HealthAfter: 80, DamageHealthTaken: 20}},
	}
	valid, frames, err := project(r)
	var m report
	if err != nil || json.Unmarshal(valid, &m) != nil || m.Weapons == nil || m.Weapons.Damage[1] == nil || m.Weapons.Damage[1].Total != 20 {
		t.Fatal("missing enemy HP evidence")
	}
	r.Players[0].Board.Damage++
	partial, other, err := project(r)
	if err != nil || !bytes.Equal(valid, partial) || !bytes.Equal(frames, other) {
		t.Fatal("projection changed, re-evaluate side ADR coverage")
	}

	r.Players[0].Board.Damage--
	r.Players[0].KASTRounds = 1
	r.Rounds[0].WinnerTeam = 3
	r.Rounds[1].WinnerTeam = 2
	before, err := serialize.Clean(r)
	if err != nil {
		t.Fatal(err)
	}
	r.Rounds[0].Credits = map[uint64]parser.RoundCredit{1: {Side: 3, Contributed: true}, 2: {Side: 2}}
	r.Rounds[1].Credits = map[uint64]parser.RoundCredit{1: {Side: 2}, 2: {Side: 3}}
	after, err := serialize.Clean(r)
	raw, _ := json.Marshal(r)
	if err != nil || !bytes.Equal(before, after) || bytes.Contains(raw, []byte("Credits")) {
		t.Fatal("private credits leaked")
	}
	read := func() *[2]sideTotal {
		b, _, err := project(r)
		var got report
		if err != nil || json.Unmarshal(b, &got) != nil || bytes.Contains(b, []byte("Credits")) || bytes.Contains(b, []byte("Board")) || *got.Players[0].ADR != 10 || got.Players[0].Contributed != 1 {
			t.Fatal("unexpected match metadata")
		}
		return got.Players[0].Sides
	}
	a := read()
	if a == nil || a[0].Played != 1 || a[1].Played != 1 || a[0].Contributed != 0 || a[1].Contributed != 1 || *a[0].HP != 0 || *a[1].HP != 20 {
		t.Fatal("side switch or post-score damage counted incorrectly")
	}
	r.Players[0].Board.Damage++
	if a = read(); a == nil || a[0].HP != nil || a[1].HP != nil || a[1].Contributed != 1 {
		t.Fatal("board mismatch must only block ADR")
	}
	r.Players[0].Board.Damage--
	r.Players[0].DamageAudit.UnknownPost++
	if read()[1].HP != nil {
		t.Fatal("unknown tail accepted")
	}
	r.Players[0].DamageAudit.UnknownPost--
	r.DamageEvents[0].AttackerTeam = 2
	r.DamageEvents[0].VictimTeam = 3
	if read()[1].HP != nil {
		t.Fatal("event contradicts roster")
	}
	r.PlayerFrames[0].Team = 2
	if read() != nil {
		t.Fatal("frame contradicts outcome")
	}
	r.PlayerFrames[0].Team = 3
	delete(r.Rounds[1].Credits, 1)
	if read() != nil {
		t.Fatal("missing outcome accepted")
	}
}

func TestLocalSmokeNeedsAnObservedEnd(t *testing.T) {
	const id = 76561198000000042
	n := parser.NadeEvent{Tick: 20, DetonationTick: 20, FadeTick: 28, NadeType: "smoke", SmokeEndSource: "expired", ThrowerSteamID: id, EffectRadius: 200, EndX: -1, EndY: 2, EndZ: 3}
	r := &parser.ReplayData{Header: parser.DemoHeader{TickRate: 64, MapName: "de_test"},
		Players: []parser.PlayerInfo{{SteamID: id}}, PlayerFrames: []parser.PlayerFrame{{Tick: 20, SteamID: id, Team: 3, IsAlive: true}},
		Rounds: []parser.RoundData{{RoundNumber: 1, StartTick: 10, EndTick: 30}}, Nades: []parser.NadeEvent{n}}
	for _, change := range []func(*parser.NadeEvent){
		func(v *parser.NadeEvent) { v.SmokeEndSource = "estimate" },
		func(v *parser.NadeEvent) { v.SmokeEndSource = "round_reset" },
		func(v *parser.NadeEvent) { v.SmokeEndSource = "" },
		func(v *parser.NadeEvent) { v.EndZ = 0 },
		func(v *parser.NadeEvent) { v.Tick-- },
		func(v *parser.NadeEvent) { v.FadeTick = 31 },
		func(v *parser.NadeEvent) { v.Trajectory = []parser.TrajectoryPoint{{Tick: 20}} },
	} {
		bad := n
		change(&bad)
		r.Nades = append(r.Nades, bad)
	}
	b, frames, err := project(r)
	if err != nil || !bytes.Contains(b, []byte(`"SmokeV1":[[20,28,-1,2,3]]`)) || bytes.Contains(b, []byte("76561198000000042")) {
		t.Fatal("unexpected smoke projection")
	}
	r.Nades = nil
	base, original, err := project(r)
	if err != nil || !bytes.Equal(original, frames) {
		t.Fatal("frames changed")
	}
	for i := 0; i < 257; i++ {
		r.Nades = append(r.Nades, n)
	}
	limited, _, err := project(r)
	if err != nil || !bytes.Equal(limited, base) {
		t.Fatal("optional layer displaced existing fields")
	}
}

func TestLocalPoseTagsExactActiveNames(t *testing.T) {
	r := &parser.ReplayData{}
	for _, name := range []string{"AWP", "Desert Eagle", "Glock-18", "USP-S", "USP", "USP-Silencer", "Glock", "P2000", ""} {
		r.PlayerFrames = append(r.PlayerFrames, parser.PlayerFrame{Weapon: name, IsAlive: true})
	}
	r.PlayerFrames = append(r.PlayerFrames, parser.PlayerFrame{Weapon: "Glock-18"}, parser.PlayerFrame{Weapon: "USP-S", IsAlive: true, IsReloading: true}, parser.PlayerFrame{Weapon: "Glock-18", IsAlive: true, ZoomLevel: 1})
	if tags := localPoses(r); !bytes.Equal(tags, []byte{1, 2, 3, 4, 0, 0, 0, 0, 0, 0, 0, 0}) {
		t.Fatal(tags)
	}
}

func TestOnlyRecordedSteps(t *testing.T) {
	r := &parser.ReplayData{Players: []parser.PlayerInfo{{SteamID: 42}}, Rounds: []parser.RoundData{{StartTick: 10, EndTick: 20}},
		Noises: []parser.NoiseEvent{{Tick: 11, SteamID: 42, NoiseType: "running"}, {Tick: 12, SteamID: 42, NoiseType: "footstep", Y: -12.5}, {Tick: 13, SteamID: 3, NoiseType: "footstep"}, {Tick: 21, SteamID: 42, NoiseType: "footstep"}}}
	ids := map[uint64]byte{42: 1}
	if got := localSteps(r, ids); !bytes.Equal(got, []byte{12, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 72, 193, 0, 0, 0, 0}) {
		t.Fatal(got)
	}
	for i := 0; i < 8192; i++ {
		r.Noises = append(r.Noises, r.Noises[1])
	}
	if localSteps(r, ids) != nil {
		t.Fatal("partial steps")
	}
}

func TestComparisonRequiresFinalBoardAndReconciledDamage(t *testing.T) {
	var p parser.PlayerInfo
	if err := json.Unmarshal([]byte(`{"SteamID":1,"RoundsPlayed":1,"StatsAvailable":true,"Kills":1,"ADR":25,"TotalDamage":25,"DamageAudit":{"Live":25,"Capped":24,"Post":10,"PostAssists":1},"Board":{"Tick":40,"Kills":2,"Assists":1,"Damage":35}}`), &p); err != nil {
		t.Fatal(err)
	}
	hp := 100
	r := &parser.ReplayData{Header: parser.DemoHeader{TickRate: 64}, Players: []parser.PlayerInfo{p, {SteamID: 2}},
		Rounds:         []parser.RoundData{{RoundNumber: 1, StartTick: 10, FreezetimeEndTick: 20, EndTick: 50, WinnerTeam: 3, KillCount: 1}},
		PlayerFrames:   []parser.PlayerFrame{{Tick: 22, SteamID: 1, Team: 3, IsAlive: true}},
		DamageMeasured: true, DamageEvents: []parser.DamageEvent{{Tick: 24, AttackerSteamID: 1, VictimSteamID: 2, Weapon: "test", AttackerTeam: 3, VictimTeam: 2, HealthBefore: &hp, HealthAfter: 75, DamageHealthTaken: 25, ReportedTaken: 24}}}
	read := func() *sources {
		b, _, err := project(r)
		var v report
		if err != nil || json.Unmarshal(b, &v) != nil || v.Players[0].K != 1 || v.Players[0].A != 0 || *v.Players[0].ADR != 25 {
			t.Fatal("changed primary row")
		}
		return v.Sources
	}
	s := read()
	if s == nil || s.Board[1].KDA != [3]int{2, 0, 1} || *s.Board[1].LateAssists != 1 || *s.Board[1].Damage != [4]int{35, 25, 24, 10} {
		t.Fatal("sources")
	}
	r.DamageEvents[0].ReportedTaken++
	if read().Board[1].Damage != nil {
		t.Fatal("unreconciled event field")
	}
	r.DamageEvents[0].ReportedTaken--
	p.DamageAudit.UnknownPost++
	if read().Board[1].Damage != nil {
		t.Fatal("incomplete post HP")
	}
	p.DamageAudit.UnknownPost--
	p.Board.Damage++
	if read().Board[1].Damage != nil {
		t.Fatal("unreconciled board")
	}
	p.Board.Tick = 9
	if read() != nil {
		t.Fatal("stale board")
	}
	p.Board.Tick = 40
	r.Players[1].SteamID = 1
	if read() != nil {
		t.Fatal("duplicate participant")
	}
}

func TestRoundFactsIndependentAndOptional(t *testing.T) {
	var p parser.PlayerInfo
	if err := json.Unmarshal([]byte(`{"SteamID":1,"RoundsPlayed":2,"StatsAvailable":true,"KASTRounds":1,"ADR":10,"TotalDamage":20,"DamageAudit":{"Live":20,"Post":5},"Board":{"Tick":57,"Damage":25}}`), &p); err != nil {
		t.Fatal(err)
	}
	hp := 100
	r := &parser.ReplayData{Header: parser.DemoHeader{TickRate: 64}, DamageMeasured: true,
		Players: []parser.PlayerInfo{p, {SteamID: 2}},
		Rounds: []parser.RoundData{
			{RoundNumber: 1, StartTick: 10, FreezetimeEndTick: 12, EndTick: 30, WinnerTeam: 3, Credits: map[uint64]parser.RoundCredit{1: {Side: 3, Contributed: true}, 2: {Side: 2}}},
			{RoundNumber: 2, StartTick: 31, FreezetimeEndTick: 35, EndTick: 60, WinnerTeam: 2, Credits: map[uint64]parser.RoundCredit{1: {Side: 2}, 2: {Side: 3}}}},
		PlayerFrames: []parser.PlayerFrame{{Tick: 15, SteamID: 1, Team: 3}, {Tick: 40, SteamID: 1, Team: 2}},
		DamageEvents: []parser.DamageEvent{{Tick: 15, AttackerSteamID: 1, VictimSteamID: 2, AttackerTeam: 3, VictimTeam: 2, Weapon: "AK", HealthBefore: &hp, HealthAfter: 80, DamageHealthTaken: 20}}}
	read := func() roundFacts {
		b, _, err := project(r)
		var got report
		if err != nil || len(b) > 128<<10 || json.Unmarshal(b, &got) != nil {
			t.Fatal("projection")
		}
		return got.Facts[1]
	}
	if a := read(); a.HP == nil || *a.HP != [2]int{0, 20} || len(a.KAST) != 2 || !a.KAST[0] || a.KAST[1] {
		t.Fatal(a)
	}
	// At the budget boundary, discard shot times before any earlier evidence.
	r.ShotEvents = []parser.ShotEvent{{Tick: 15, PlayerSteamID: 1, Weapon: "AWP"}}
	withTime, _, _ := project(r)
	if !bytes.Contains(withTime, []byte("AwpTimes")) {
		t.Fatal("missing timeline")
	}
	r.Players[0].Name = string(bytes.Repeat([]byte("x"), (128<<10)-len(withTime)+1))
	trimmed, _, errTrim := project(r)
	var check report
	if errTrim != nil || len(trimmed) > 128<<10 || json.Unmarshal(trimmed, &check) != nil || check.Weapons == nil || check.Weapons.AwpTimes != nil || check.Weapons.Shots[1]["AWP"] != 1 || check.Facts == nil || check.Sources == nil {
		t.Fatal("timeline displaced prior evidence")
	}
	r.ShotEvents = nil
	r.Players[0].Name = ""
	// Make only the new evidence exceed the limit. All prior fields survive.
	raw, _, _ := project(r)
	r.Players[0].Name = string(bytes.Repeat([]byte("x"), (128<<10)-len(raw)+1))
	packed, _, err := project(r)
	var prior report
	if err != nil || len(packed) > 128<<10 || json.Unmarshal(packed, &prior) != nil || prior.Facts != nil || prior.Sources == nil || prior.Players[0].Sides == nil || prior.Weapons == nil {
		t.Fatal("optional rounds displaced existing fields")
	}
	r.Players[0].Name = ""
	p.Board.Damage++
	if a := read(); a.HP != nil || len(a.KAST) != 2 {
		t.Fatal(a)
	}
	p.Board.Damage--
	r.Players[0].KASTRounds = 0
	if a := read(); a.HP == nil || a.KAST != nil {
		t.Fatal(a)
	}
	delete(r.Rounds[1].Credits, 1)
	if read().Side != nil {
		t.Fatal("partial credit accepted")
	}
}

func TestAwpTimes(t *testing.T) {
	const owner = 76561198000000042
	s := parser.ShotEvent{PlayerSteamID: owner, Tick: 12, Weapon: "AWP"}
	r := &parser.ReplayData{Rounds: []parser.RoundData{{StartTick: 10, EndTick: 100}}, ShotEvents: []parser.ShotEvent{s}}
	ids := map[uint64]byte{owner: 1}
	w := &weaponReport{Shots: map[byte]map[string]int{1: {"AWP": 1}}}
	b, _ := json.Marshal(awpTimes(r, ids, w))
	if string(b) != `{"1":[12]}` {
		t.Fatal("unexpected private fields")
	}
	w.Shots[1]["AWP"] = 2
	if len(awpTimes(r, ids, w)) != 0 {
		t.Fatal("count-only event supplied a timestamp")
	}
	r.ShotEvents = append(r.ShotEvents, s)
	if len(awpTimes(r, ids, w)) != 0 {
		t.Fatal("duplicate")
	}
	r.Rounds[0].EndTick = 999
	r.ShotEvents = nil
	for i := 0; i < 513; i++ {
		s.Tick++
		r.ShotEvents = append(r.ShotEvents, s)
	}
	w.Shots[1]["AWP"] = 513
	if len(awpTimes(r, ids, w)) != 0 {
		t.Fatal("cap")
	}
}

func TestNoFireFromLegacyFade(t *testing.T) {
	r := &parser.ReplayData{Rounds: []parser.RoundData{{StartTick: 1, EndTick: 2000}}, Nades: []parser.NadeEvent{
		{Tick: 20, DetonationTick: 20, FadeTick: 1310, NadeType: "molotov", EndX: -2, EndY: 3, EndZ: 4, SmokeEndSource: "expired"},
	}}
	if centers, _ := effectCenters(r, "molotov"); centers != nil {
		t.Fatal("unverified fire")
	}
}

func TestPointBudgetPreservesWholeGroupsAcrossRounds(t *testing.T) {
	centers := make([][5]float64, 3)
	pts := []parser.FirePoint{{Start: 1, End: 3, XYZ: [3]float32{1, 2, 3}}}
	groups := []pointGroup{{0, 10, pts}, {1, 10, pts}, {2, 20, pts}}
	for budget := 0; budget < 200; budget++ {
		b := packFirePoints(centers, append([]pointGroup(nil), groups...), budget)
		if len(b) == 0 {
			continue
		}
		encoded, _ := json.Marshal(b)
		if len(encoded)+len(`,"FirePointsV1":`) > budget || len(b)%38 != 0 || len(b) >= 76 && b[38] != 2 {
			t.Fatal(budget, len(b))
		}
	}
}

func TestDeltaSteps(t *testing.T) {
	raw := make([]byte, 4*17)
	for i, tick := range []uint32{65535, 65535, 65536, 131071} {
		b := raw[i*17:]
		binary.LittleEndian.PutUint32(b, tick)
		b[4] = byte(i + 1)
		copy(b[5:], []byte{0, 0, 0, 128, 1, 0, 0, 0, 0, 0, 128, 63})
	}
	got := deltaSteps(raw)
	if len(got) != 66 || binary.LittleEndian.Uint16(got) != 4 || binary.LittleEndian.Uint32(got[62:]) != crc32.ChecksumIEEE(got[:62]) {
		t.Fatal("invalid envelope")
	}
	for i, d := range []uint16{65535, 0, 1, 65535} {
		if binary.LittleEndian.Uint16(got[2+15*i:]) != d || !bytes.Equal(got[4+i*15:17+i*15], raw[4+i*17:17+i*17]) {
			t.Fatal(i)
		}
	}
	for _, bad := range [][]byte{raw[:67], raw[:51], make([]byte, 8193*17)} {
		if deltaSteps(bad) != nil {
			t.Fatal("invalid length")
		}
	}
	for _, tick := range []uint32{0, 65534, 131071, 0xffffffff} {
		binary.LittleEndian.PutUint32(raw[17:], tick)
		if deltaSteps(raw) != nil {
			t.Fatal("delta must fall back to V2")
		}
	}
	binary.LittleEndian.PutUint32(raw[17:], 65535)
	raw[21] = 1
	if deltaSteps(raw) != nil {
		t.Fatal("ambiguous slot")
	}
}

func TestDefuseClocksOnlyUseRemainingPrivateBudget(t *testing.T) {
	const id = 76561198000000042
	r := &parser.ReplayData{Header: parser.DemoHeader{TickRate: 64, MapName: "de_test"},
		Players: []parser.PlayerInfo{{SteamID: id}},
		Rounds:  []parser.RoundData{{RoundNumber: 1, StartTick: 1, EndTick: 200}},
		Bombs: []parser.BombEvent{{Tick: 40, PlayerSteamID: id, EventType: "defuse_start", HasKit: true},
			{Tick: 70, PlayerSteamID: id, EventType: "defuse_start", HasKit: true}}}
	ids := map[uint64]byte{id: 1}
	before, err := serialize.Clean(r)
	base := []byte(`{"GlockV1":"abc"}`)
	if !bytes.Equal(withDefuseClocks(base, r, ids), base) {
		t.Fatal("missing clocks")
	}
	for i := range r.Bombs {
		r.Bombs[i].Clock = &parser.DefuseClock{Rate: 64, TimerTicks: 500, DurationTicks: 120, MarginTicks: 350 - i*30}
	}
	after, e := serialize.Clean(r)
	if err != nil || e != nil || !bytes.Equal(before, after) {
		t.Fatal("clock leaked to ZQ2")
	}
	out := withDefuseClocks(base, r, ids)
	if string(out) != `{"GlockV1":"abc","DefuseV1":[[40,1,1,500,120,350],[70,1,1,500,120,320]]}` {
		t.Fatal("unexpected evidence")
	}
	for _, extra := range []int{0, 1} {
		original := append(bytes.Repeat([]byte(" "), (128<<10)-len(out)+extra), base...)
		got := withDefuseClocks(bytes.Clone(original), r, ids)
		if !json.Valid(got) || len(got) > 128<<10 || bytes.Equal(got, original) != (extra == 1) {
			t.Fatal("budget")
		}
	}
	r.Bombs[0].Clock.Rate = 128
	if !bytes.Equal(withDefuseClocks(base, r, ids), base) {
		t.Fatal("rate mismatch")
	}
}

func TestCompactSmokeExactBudget(t *testing.T) {
	rows := [][5]float64{{10, 65545, -1.125, 2, 3}}
	const room = 13 + 32 // field plus Base64 of count, 18-byte record and checksum
	fill := func(n int) []byte { return []byte(`{"x":"` + string(bytes.Repeat([]byte{'x'}, n-8)) + `"}`) }
	before := fill((128 << 10) - room)
	packed := withCompactSmoke(before, rows)
	var result struct{ SmokeV2 []byte }
	if len(packed) != 128<<10 || json.Unmarshal(packed, &result) != nil || len(result.SmokeV2) != 24 {
		t.Fatal("exact fit")
	}
	b := result.SmokeV2
	if binary.LittleEndian.Uint16(b) != 1 || binary.LittleEndian.Uint32(b[2:]) != 10 ||
		binary.LittleEndian.Uint16(b[6:]) != 65535 || binary.LittleEndian.Uint32(b[8:]) != 0xbf900000 ||
		binary.LittleEndian.Uint32(b[20:]) != crc32.ChecksumIEEE(b[:20]) {
		t.Fatal("layout")
	}
	for _, meta := range [][]byte{fill(len(before) + 1), []byte(`{"SmokeV1":[]}`), []byte(`{"SmokeV2":""}`)} {
		if !bytes.Equal(meta, withCompactSmoke(meta, rows)) {
			t.Fatal("displaced layer")
		}
	}
	for _, bad := range [][][5]float64{
		nil, make([][5]float64, 257), {rows[0], rows[0]},
		{{10, 65546, 1, 2, 3}}, {{10, 11, 0, 2, 3}},
		{{10, 11, 0.1, 2, 3}}, {{10, 11, 1000001, 2, 3}},
		{{10, 10, 1, 2, 3}}, {{1.5, 2.5, 1, 2, 3}},
		{{4294967295, 4294967296, 1, 2, 3}},
	} {
		if !bytes.Equal(before, withCompactSmoke(before, bad)) {
			t.Fatal("invalid rows")
		}
	}
}

func TestLineupOnlyAddsAnonymousConfirmedParticipation(t *testing.T) {
	r := &parser.ReplayData{Rounds: make([]parser.RoundData, 2)}
	ids := map[uint64]byte{}
	for i := 1; i <= 11; i++ {
		id := uint64(70000000000000000 + i)
		ids[id] = byte(i)
		played := 2
		if i == 1 || i == 11 {
			played = 1
		}
		r.Players = append(r.Players, parser.PlayerInfo{SteamID: id, Name: "private", RoundsPlayed: played, StatsAvailable: true, RecordedBot: i == 11})
		for j := range r.Rounds {
			if j == 0 && i == 11 || j == 1 && i == 1 {
				continue
			}
			if r.Rounds[j].Credits == nil {
				r.Rounds[j].Credits = map[uint64]parser.RoundCredit{}
			}
			side := 2
			if i >= 6 && i <= 10 {
				side = 3
			}
			r.Rounds[j].Credits[id] = parser.RoundCredit{Side: side}
		}
	}
	base := []byte(`{"old":true}`)
	got := withLineup(base, r, ids)
	if !json.Valid(got) || !bytes.Contains(got, []byte(`"Sides":"02","Bot":true`)) || bytes.Contains(got, []byte("private")) || bytes.Contains(got, []byte("7000000")) {
		t.Fatal("missing or unsafe lineup")
	}
	r.Players[10].RecordedBot = false
	if bytes.Contains(withLineup(base, r, ids), []byte("Bot")) {
		t.Fatal("guessed bot")
	}
	full := append(bytes.Repeat([]byte(" "), (128<<10)-len(base)), base...)
	if !bytes.Equal(withLineup(full, r, ids), full) {
		t.Fatal("over budget")
	}
	r.Players[10].RoundsPlayed++
	if !bytes.Equal(withLineup(base, r, ids), base) {
		t.Fatal("inconsistent participation")
	}
}
