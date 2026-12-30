package main

import (
	"encoding/binary"
	"encoding/json"
	"errors"
	"github.com/adrewgeroiv15888-dot/vod-coach-pro/tools/cs2-replay-viewer/backend/parser"
	"math"
	"sort"
	"strings"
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
type hurtEvent struct {
	Tick   int
	Target byte
	Weapon string
	HP     int
}

type hurtReport struct {
	Total  int
	Events []hurtEvent
}

// Reconcile the parser's live enemy HP audit per player. A missing channel
// must not turn into zeroes or silently discard unattributed damage.
func weaponDamage(r *parser.ReplayData, ids map[uint64]byte) map[byte]*hurtReport {
	if !r.DamageMeasured || len(r.DamageEvents) == 0 || len(r.DamageEvents) > 8192 {
		return nil
	}
	out := map[byte]*hurtReport{}
	sums := map[byte]int{}
	seen := map[[3]int]byte{}
	for _, p := range r.Players {
		if !p.StatsAvailable || p.RoundsPlayed <= 0 || p.DamageAudit == nil || p.DamageAudit.UnknownLive != 0 || p.DamageAudit.Live != p.TotalDamage {
			continue
		}
		if p.TotalDamage > 0 || (p.Board != nil && p.Board.Damage == p.DamageAudit.Post) {
			out[ids[p.SteamID]] = &hurtReport{Total: p.TotalDamage, Events: []hurtEvent{}}
		}
	}
	for _, d := range r.DamageEvents {
		by, target := ids[d.AttackerSteamID], ids[d.VictimSteamID]
		h := out[by]
		if !recorded(r, d.Tick) {
			continue
		}
		if by == 0 {
			return nil
		}
		if h == nil {
			continue
		}
		if (d.AttackerTeam != 2 && d.AttackerTeam != 3) || (d.VictimTeam != 2 && d.VictimTeam != 3) {
			delete(out, by)
			continue
		}
		if d.AttackerTeam == d.VictimTeam {
			continue
		}
		if target == 0 || by == target || len(d.Weapon) > 80 || strings.TrimSpace(d.Weapon) == "" ||
			d.HealthBefore == nil || *d.HealthBefore > 100 || d.HealthAfter < 0 || d.DamageHealthTaken <= 0 ||
			*d.HealthBefore-d.HealthAfter != d.DamageHealthTaken {
			delete(out, by)
			continue
		}
		// The parser distinguishes pellets by remaining HP, even on the same tick.
		key := [3]int{d.Tick, int(target), d.HealthAfter}
		if previous := seen[key]; previous != 0 {
			delete(out, previous)
			delete(out, by)
			continue
		}
		seen[key] = by
		h.Events = append(h.Events, hurtEvent{d.Tick, target, d.Weapon, d.DamageHealthTaken})
		sums[by] += d.DamageHealthTaken
	}
	for id, h := range out {
		if sums[id] != h.Total {
			delete(out, id)
		}
	}
	return out
}

type weaponReport struct {
	Damage map[byte]*hurtReport `json:",omitempty"`
	Events []weaponEvent
	Shots  map[byte]map[string]int
}
type utilityEvent struct {
	Tick    int
	By      byte
	Kind    string
	Target  byte        `json:",omitempty"`
	HP      int         `json:",omitempty"`
	Seconds float32     `json:",omitempty"`
	XYZ     *[3]float32 `json:",omitempty"`
}
type utilityTotals struct{ Throws, Damage, Blinds, FlashAssists int }
type utilityReport struct {
	Events []utilityEvent
	Totals map[byte]utilityTotals
}
type report struct {
	Utility *utilityReport `json:",omitempty"`
	Weapons *weaponReport  `json:",omitempty"`
	Map     string
	Rate    int
	Players []row
	Rounds  []round
}

func recorded(r *parser.ReplayData, tick int) bool {
	i := sort.Search(len(r.Rounds), func(i int) bool { return r.Rounds[i].StartTick > tick })
	return i > 0 && tick <= r.Rounds[i-1].EndTick
}

func utility(r *parser.ReplayData, ids map[uint64]byte) *utilityReport {
	if len(ids) != len(r.Players) || ids[0] != 0 || len(r.Throws) > 4096 || len(r.Flashes) > 4096 {
		return nil
	}
	u := &utilityReport{Events: []utilityEvent{}, Totals: map[byte]utilityTotals{}}
	for _, p := range r.Players {
		if p.StatsAvailable && p.RoundsPlayed > 0 {
			u.Totals[ids[p.SteamID]] = utilityTotals{p.UtilityThrows, p.UtilityDamage, p.EnemiesFlashed, p.FlashAssists}
		}
	}
	for _, a := range r.Throws {
		if !recorded(r, a.Tick) || ids[a.SteamID] == 0 {
			continue
		}
		pos := a.Position
		if pos != nil {
			for _, v := range *pos {
				if math.IsNaN(float64(v)) || math.Abs(float64(v)) > 1e6 {
					pos = nil
					break
				}
			}
		}
		u.Events = append(u.Events, utilityEvent{Tick: a.Tick, By: ids[a.SteamID], Kind: a.Kind, XYZ: pos})
	}
	for _, d := range r.DamageEvents {
		if !recorded(r, d.Tick) || ids[d.AttackerSteamID] == 0 {
			continue
		}
		// Same three weapon types as recordPlayerHurt's utilityDamage.
		switch d.Weapon {
		case "HE Grenade", "Molotov", "Incendiary Grenade":
		default:
			continue
		}
		e := utilityEvent{Tick: d.Tick, By: ids[d.AttackerSteamID], Target: ids[d.VictimSteamID], Kind: d.Weapon}
		if d.HealthBefore != nil && *d.HealthBefore-d.HealthAfter == d.DamageHealthTaken && d.DamageHealthTaken > 0 && d.DamageHealthTaken <= 100 {
			e.HP = d.DamageHealthTaken
		}
		if len(u.Events) >= 4096 {
			return nil
		}
		u.Events = append(u.Events, e)
	}
	for _, f := range r.Flashes {
		if !recorded(r, f.Tick) || ids[f.AttackerSteamID] == 0 {
			continue
		}
		if !(f.DurationSeconds > 0 && f.DurationSeconds <= 60) || len(u.Events) >= 4096 {
			return nil
		}
		u.Events = append(u.Events, utilityEvent{Tick: f.Tick, By: ids[f.AttackerSteamID], Target: ids[f.PlayerSteamID], Kind: "blind", Seconds: f.DurationSeconds})
	}
	if len(u.Events) == 0 {
		return nil
	}
	sort.SliceStable(u.Events, func(i, j int) bool { return u.Events[i].Tick < u.Events[j].Tick })
	return u
}
func weapons(r *parser.ReplayData, ids map[uint64]byte) *weaponReport {
	if len(r.Kills) > 8192 || len(ids) != len(r.Players) || ids[0] != 0 {
		return nil
	}
	// Match the stored round windows, including the recorded tail after the outcome.
	out := &weaponReport{Events: []weaponEvent{}, Damage: weaponDamage(r, ids)}
	for _, k := range r.Kills {
		if !recorded(r, k.Tick) {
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
		if id == 0 || !recorded(r, s.Tick) {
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
	m.Utility = utility(r, ids)
	meta, err := json.Marshal(m)
	if len(meta) > 128<<10 && m.Weapons != nil && m.Weapons.Damage != nil {
		m.Weapons.Damage = nil
		meta, err = json.Marshal(m)
	}
	if len(meta) > 128<<10 && m.Utility != nil {
		m.Utility = nil
		meta, err = json.Marshal(m)
	}
	if len(meta) > 128<<10 && m.Weapons != nil {
		m.Weapons = nil
		meta, err = json.Marshal(m)
	}
	if len(meta) > 128<<10 {
		return nil, nil, bad
	}
	return meta, data, err
}
