package main

import (
	"encoding/binary"
	"encoding/json"
	"errors"
	"github.com/adrewgeroiv15888-dot/vod-coach-pro/tools/cs2-replay-viewer/backend/parser"
	"math"
	"sort"
)

type round struct{ Number, Start, Live, End, Winner int }
type row struct {
	Name                         string
	K, D, A, Played, Contributed int
	ADR                          *float64
	Available                    bool
}

// Private metadata only. Never add this to Clean or the v2 packets.
type weaponEvent struct {
	Tick               int
	By, Victim, Assist byte
	Weapon             string
	HS, Flash          bool
}
type weaponReport struct {
	Events []weaponEvent
	Shots  map[byte]map[string]int
}
type report struct {
	Weapons *weaponReport `json:",omitempty"`
	Map     string
	Rate    int
	Players []row
	Rounds  []round
}

func weapons(r *parser.ReplayData, ids map[uint64]byte) *weaponReport {
	if len(r.Kills) > 8192 || len(ids) != len(r.Players) || ids[0] != 0 {
		return nil
	}
	// Match the stored round windows, including the recorded tail after the outcome.
	inRound := func(tick int) bool {
		i := sort.Search(len(r.Rounds), func(i int) bool { return r.Rounds[i].StartTick > tick })
		return i > 0 && tick <= r.Rounds[i-1].EndTick
	}
	out := &weaponReport{Events: []weaponEvent{}}
	for _, k := range r.Kills {
		if !inRound(k.Tick) {
			continue
		}
		if len(k.Weapon) > 80 || ids[k.VictimSteamID] == 0 {
			return nil
		}
		a := ids[k.AssisterSteamID]
		out.Events = append(out.Events, weaponEvent{k.Tick, ids[k.KillerSteamID], ids[k.VictimSteamID], a, k.Weapon, k.IsHeadshot, a != 0 && k.AssistedByFlash})
	}
	groups := 0
	for _, s := range r.ShotEvents {
		id := ids[s.PlayerSteamID]
		if id == 0 || !inRound(s.Tick) {
			continue
		}
		if len(s.Weapon) > 80 {
			return nil
		}
		if out.Shots == nil {
			out.Shots = make(map[byte]map[string]int)
		}
		if out.Shots[id] == nil {
			out.Shots[id] = make(map[string]int)
		}
		if out.Shots[id][s.Weapon] == 0 {
			groups++
			if groups > 2048 {
				return nil
			}
		}
		out.Shots[id][s.Weapon]++
	}
	return out
}

// Use local roster indices, never Steam IDs.
func project(r *parser.ReplayData) ([]byte, []byte, error) {
	bad := errors.New("incomplete")
	if len(r.Players) == 0 || len(r.Players) > 64 || len(r.Rounds) == 0 || len(r.Rounds) > 100 || len(r.PlayerFrames) == 0 || len(r.PlayerFrames) > 800000 || r.Header.TickRate <= 0 {
		return nil, nil, bad
	}
	m := report{Map: r.Header.MapName, Rate: r.Header.TickRate}
	ids := map[uint64]byte{}
	for i, p := range r.Players {
		ids[p.SteamID] = byte(i + 1)
		a := row{p.Name, p.Kills, p.Deaths, p.Assists, p.RoundsPlayed, p.KASTRounds, nil, p.StatsAvailable && p.RoundsPlayed > 0}
		if a.Available && r.DamageMeasured && p.DamageAudit != nil && p.DamageAudit.UnknownLive == 0 {
			v := p.ADR
			a.ADR = &v
		}
		m.Players = append(m.Players, a)
	}
	for _, v := range r.Rounds {
		m.Rounds = append(m.Rounds, round{v.RoundNumber, v.StartTick, v.FreezetimeEndTick, v.EndTick, v.WinnerTeam})
	}
	data := make([]byte, len(r.PlayerFrames)*20)
	for i, f := range r.PlayerFrames {
		b := data[i*20:]
		binary.LittleEndian.PutUint32(b, uint32(f.Tick))
		for j, x := range [3]float32{f.X, f.Y, f.Z} {
			if math.IsNaN(float64(x)) || math.Abs(float64(x)) > 1e6 {
				return nil, nil, bad
			}
			binary.LittleEndian.PutUint32(b[4+j*4:], math.Float32bits(x))
		}
		b[16] = ids[f.SteamID]
		b[17] = byte(f.Team)
		if f.IsAlive {
			b[18] = 1
		}
	}
	m.Weapons = weapons(r, ids)
	meta, err := json.Marshal(m)
	if len(meta) > 128<<10 && m.Weapons != nil {
		m.Weapons = nil
		meta, err = json.Marshal(m)
	}
	if len(meta) > 128<<10 {
		return nil, nil, bad
	}
	return meta, data, err
}
