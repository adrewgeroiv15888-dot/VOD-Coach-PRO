package main

import (
	"encoding/binary"
	"encoding/json"
	"errors"
	"github.com/adrewgeroiv15888-dot/vod-coach-pro/tools/cs2-replay-viewer/backend/parser"
	"math"
)

type round struct{ Number, Start, Live, End, Winner int }
type row struct {
	Name                         string
	K, D, A, Played, Contributed int
	ADR                          *float64
	Available                    bool
}
type report struct {
	Map     string
	Rate    int
	Players []row
	Rounds  []round
}

// Only the 2D fields leave the worker. Use local roster indices, never Steam IDs.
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
	meta, err := json.Marshal(m)
	if len(meta) > 128<<10 {
		return nil, nil, bad
	}
	return meta, data, err
}
