package main

import (
	"bytes"
	"encoding/binary"
	"encoding/json"
	"errors"
	"github.com/adrewgeroiv15888-dot/vod-coach-pro/tools/cs2-replay-viewer/backend/parser"
	"hash/crc32"
	"math"
	"sort"
	"strings"
)

type round struct{ Number, Start, Live, End, Winner int }
type sideTotal struct {
	Played, Contributed int
	HP                  *int
}
type row struct {
	Sides                        *[2]sideTotal `json:",omitempty"` // T, CT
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
	reported        int
	invalidReported bool
	sideHP          [2]int
	sideMismatch    bool
	Total           int
	Events          []hurtEvent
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
		rd := recordedRound(r, d.Tick)
		if rd == nil {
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
			if target == 0 {
				h.sideMismatch = true
			}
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
		if rd.Credits[d.AttackerSteamID].Side != d.AttackerTeam || rd.Credits[d.VictimSteamID].Side != d.VictimTeam {
			h.sideMismatch = true
		}
		h.sideHP[d.AttackerTeam-2] += d.DamageHealthTaken
		if d.ReportedTaken < 0 || d.ReportedTaken > 100 {
			h.invalidReported = true
		} else {
			h.reported += d.ReportedTaken
		}
		h.Events = append(h.Events, hurtEvent{d.Tick, target, d.Weapon, d.DamageHealthTaken})
		sums[by] += d.DamageHealthTaken
	}
	for id, h := range out {
		if len(seen) == 0 {
			h.sideMismatch = true
		}
		if sums[id] != h.Total {
			delete(out, id)
		}
	}
	return out
}

// Direct WeaponFire anchors only. Counting evidence from transient bullet
// messages cannot fill a missing timestamp. Round ownership is checked in UI.
func awpTimes(r *parser.ReplayData, ids map[uint64]byte, w *weaponReport) map[byte][]int {
	times := make(map[byte][]int)
	n := 0
	for _, s := range r.ShotEvents {
		if s.Weapon != "AWP" || !recorded(r, s.Tick) {
			continue
		}
		id := ids[s.PlayerSteamID]
		n++
		if n > 512 || id == 0 {
			return nil
		}
		times[id] = append(times[id], s.Tick)
	}
	for id, list := range times {
		if len(list) != w.Shots[id]["AWP"] {
			delete(times, id)
			continue
		}
		for i, t := range list {
			if t <= 0 || i > 0 && list[i-1] >= t {
				delete(times, id)
				break
			}
		}
	}
	return times
}

type weaponReport struct {
	AwpTimes map[byte][]int       `json:",omitempty"`
	Damage   map[byte]*hurtReport `json:",omitempty"`
	Events   []weaponEvent
	Shots    map[byte]map[string]int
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

// SmokeV1 is private to the direct import. PB cannot distinguish a real
// expiration from a timer estimate. EffectRadius is a parser constant.
type pointGroup struct {
	index  int
	round  int
	points []parser.FirePoint
}

func effectCenters(r *parser.ReplayData, kind string) ([][5]float64, []pointGroup) {
	var groups []pointGroup
	var centers [][5]float64
	for i := range r.Nades {
		n := &r.Nades[i]
		end := 0
		if kind == "smoke" && n.SmokeEndSource == "expired" {
			end = n.FadeTick
		} else if kind == "molotov" {
			end = n.ReviewFireEnd()
		}
		if n.NadeType != kind || n.Tick <= 0 ||
			n.DetonationTick != n.Tick || end <= n.Tick ||
			len(n.Trajectory) != 0 || len(n.Trajectory3D) != 0 {
			continue
		}
		rd := recordedRound(r, n.Tick)
		if rd == nil || end > rd.EndTick {
			continue
		}
		row := [5]float64{float64(n.Tick), float64(end), float64(n.EndX), float64(n.EndY), float64(n.EndZ)}
		// Missing event components also decode as zero. Omit ambiguous axes.
		valid := true
		for _, v := range row[2:] {
			if v == 0 || math.IsNaN(v) || math.Abs(v) > 1e6 {
				valid = false
			}
		}
		if !valid {
			continue
		}
		if len(centers) >= 256 {
			return nil, nil
		}
		if kind == "molotov" && end-n.Tick <= 65535 && n.Tick <= math.MaxInt32 {
			if pts := n.ReviewFirePoints(); len(pts) > 0 {
				groups = append(groups, pointGroup{len(centers), rd.StartTick, pts})
			}
		}
		centers = append(centers, row)
	}
	return centers, groups
}

// Last resort after all legacy choices (including restored layers and C4).
// Keep the whole confirmed list or none. LE count, start, exact duration,
// three original float32s per entry, then IEEE CRC32 over count and rows.
func withCompactSmoke(meta []byte, rows [][5]float64) []byte {
	const key = `,"SmokeV2":`
	if len(rows) == 0 || len(rows) > 256 || len(meta) < 2 || meta[len(meta)-1] != '}' ||
		bytes.Contains(meta, []byte(`"SmokeV1":`)) || bytes.Contains(meta, []byte(`"SmokeV2":`)) {
		return meta
	}
	size := 6 + 18*len(rows)
	if len(meta)+len(key)+2+4*(size/3) > 128<<10 {
		return meta
	}
	raw := binary.LittleEndian.AppendUint16(make([]byte, 0, size), uint16(len(rows)))
	seen := make(map[[4]float64]bool)
	for _, row := range rows {
		start, duration := row[0], row[1]-row[0]
		id := [4]float64{start, row[2], row[3], row[4]}
		if !(start > 0 && start == math.Trunc(start) && duration > 0 && duration <= 65535 && duration == math.Trunc(duration) && row[1] <= math.MaxUint32) || seen[id] {
			return meta
		}
		seen[id] = true
		raw = binary.LittleEndian.AppendUint32(raw, uint32(start))
		raw = binary.LittleEndian.AppendUint16(raw, uint16(duration))
		for _, v := range row[2:] {
			if v == 0 || math.Abs(v) > 1e6 || float64(float32(v)) != v {
				return meta
			}
			raw = binary.LittleEndian.AppendUint32(raw, math.Float32bits(float32(v)))
		}
	}
	raw = binary.LittleEndian.AppendUint32(raw, crc32.ChecksumIEEE(raw))
	body, err := json.Marshal(raw)
	if err != nil || len(meta)+len(key)+len(body) > 128<<10 {
		return meta
	}
	out := append(meta[:len(meta)-1], key...)
	return append(append(out, body...), '}')
}

// Fill only the remaining metadata space. Prefer one complete effect per
// round before taking a second. Header binds each group to its exact center.
// No quantization or interpolation of the recorded float32 coordinates.
func packFirePoints(centers [][5]float64, groups []pointGroup, budget int) []byte {
	limit := (budget - len(`,"FirePointsV1":""`)) / 4 * 3
	var out []byte
	for len(groups) > 0 {
		seen := map[int]bool{}
		rest := groups[:0]
		for _, g := range groups {
			if seen[g.round] {
				rest = append(rest, g)
				continue
			}
			if len(out)+22+16*len(g.points) > limit {
				continue
			}
			seen[g.round] = true
			c := centers[g.index]
			out = append(out, byte(g.index), byte(len(g.points)))
			for _, t := range c[:2] {
				out = binary.LittleEndian.AppendUint32(out, uint32(t))
			}
			for _, v := range c[2:] {
				out = binary.LittleEndian.AppendUint32(out, math.Float32bits(float32(v)))
			}
			for _, p := range g.points {
				out = binary.LittleEndian.AppendUint16(out, uint16(p.Start-int(c[0])))
				out = binary.LittleEndian.AppendUint16(out, uint16(p.End-int(c[0])))
				for _, v := range p.XYZ {
					out = binary.LittleEndian.AppendUint32(out, math.Float32bits(v))
				}
			}
		}
		groups = rest
	}
	return out
}

// Direct DEM only. Keep the controller snapshot separate from live totals.
// Do not derive late kills/deaths by subtracting two sources.
type boardSource struct {
	KDA         [3]int
	LateAssists *int    `json:",omitempty"`
	Damage      *[4]int `json:",omitempty"` // scoreboard, live HP, reported hits, post-score HP
}
type sources struct {
	Board  map[byte]boardSource
	Counts []int
}

func comparisonSources(r *parser.ReplayData, ids map[uint64]byte, w *weaponReport) *sources {
	if len(r.Rounds) == 0 || len(ids) != len(r.Players) || ids[0] != 0 {
		return nil
	}
	last := r.Rounds[len(r.Rounds)-1]
	src := &sources{Board: map[byte]boardSource{}}
	for i, rd := range r.Rounds {
		if rd.RoundNumber != i+1 || rd.StartTick >= rd.FreezetimeEndTick || rd.FreezetimeEndTick >= rd.EndTick ||
			(rd.WinnerTeam != 2 && rd.WinnerTeam != 3) || rd.KillCount < 0 || rd.KillCount > 64 {
			return nil
		}
		src.Counts = append(src.Counts, rd.KillCount)
	}
	for _, p := range r.Players {
		id := ids[p.SteamID]
		b, a := p.Board, p.DamageAudit
		if !p.StatsAvailable || p.RoundsPlayed != len(r.Rounds) || b == nil || b.Tick < last.FreezetimeEndTick || b.Tick > last.EndTick ||
			b.Kills < 0 || b.Deaths < 0 || b.Assists < 0 || b.Kills > 8192 || b.Deaths > 8192 || b.Assists > 8192 {
			continue
		}
		row := boardSource{KDA: [3]int{b.Kills, b.Deaths, b.Assists}}
		if a != nil && a.PostAssists > 0 && a.PostAssists <= 8192 && p.Assists+a.PostAssists == b.Assists {
			row.LateAssists = &a.PostAssists
		}
		if w != nil && a != nil && r.DamageMeasured && a.UnknownLive == 0 && a.UnknownPost == 0 &&
			a.Live >= 0 && a.Post >= 0 && a.Capped >= 0 && a.Live <= 1000000 && a.Post <= 1000000 && a.Capped <= 1000000 &&
			a.Live == p.TotalDamage && a.Live+a.Post == b.Damage && b.Damage <= 1000000 && p.ADR == float64(a.Live)/float64(p.RoundsPlayed) {
			if h := w.Damage[id]; h != nil && h.Total == a.Live && !h.invalidReported && h.reported == a.Capped {
				row.Damage = &[4]int{b.Damage, a.Live, a.Capped, a.Post}
			}
		}
		src.Board[id] = row
	}
	// A non-roster assistant becomes slot zero in both projections. Never
	// mistake that loss of attribution for a confirmed unassisted kill.
	for _, k := range r.Kills {
		if k.AssisterSteamID != 0 && ids[k.AssisterSteamID] == 0 && recorded(r, k.Tick) {
			src.Counts = nil
			break
		}
	}
	if len(src.Board) == 0 {
		return nil
	}
	return src
}

// Optional direct-import evidence, indexed by roster slot and round order.
type roundFacts struct {
	Side []int
	KAST []bool  `json:",omitempty"`
	HP   *[2]int `json:",omitempty"` // audited totals by side, independent of KAST
}

type report struct {
	Facts        map[byte]roundFacts `json:",omitempty"`
	Sources      *sources            `json:",omitempty"`
	StepsV3      []byte              `json:",omitempty"`
	StepsV2      []byte              `json:",omitempty"`
	GlockV1      []byte              `json:",omitempty"`
	FirePointsV1 []byte              `json:",omitempty"`
	FireV1       [][5]float64        `json:",omitempty"`
	SmokeV1      [][5]float64        `json:",omitempty"`
	Utility      *utilityReport      `json:",omitempty"`
	Weapons      *weaponReport       `json:",omitempty"`
	Map          string
	Rate         int
	Players      []row
	Rounds       []round
}

func recorded(r *parser.ReplayData, tick int) bool { return recordedRound(r, tick) != nil }
func recordedRound(r *parser.ReplayData, tick int) *parser.RoundData {
	i := sort.Search(len(r.Rounds), func(i int) bool { return r.Rounds[i].StartTick > tick })
	if i > 0 && tick <= r.Rounds[i-1].EndTick {
		return &r.Rounds[i-1]
	}
	return nil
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
	for s := range r.RecordedShots(func(tick int) bool { return recorded(r, tick) }) {
		id := ids[s.PlayerSteamID]
		if id == 0 {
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

// Only emit counts for complete participation. Frame sides corroborate the
// outcome roster, never survival. Missing damage evidence does not erase KAST.
func sideTotals(r *parser.ReplayData, p parser.PlayerInfo, h *hurtReport) *[2]sideTotal {
	if !p.StatsAvailable || p.RoundsPlayed != len(r.Rounds) {
		return nil
	}
	var totals [2]sideTotal
	for i, rd := range r.Rounds {
		credit := rd.Credits[p.SteamID]
		if rd.RoundNumber != i+1 || (rd.WinnerTeam != 2 && rd.WinnerTeam != 3) || (credit.Side != 2 && credit.Side != 3) {
			return nil
		}
		t := &totals[credit.Side-2]
		t.Played++
		if credit.Contributed {
			t.Contributed++
		}
	}
	// Require the scoring board and known post-score HP as an independent
	// cross-check. Neither post-score damage nor the board supplies live HP.
	a, b := p.DamageAudit, p.Board
	last := r.Rounds[len(r.Rounds)-1]
	if h != nil && !h.sideMismatch && a != nil && a.UnknownPost == 0 && b != nil &&
		b.Tick >= last.StartTick && b.Tick <= last.EndTick && a.Live+a.Post == b.Damage &&
		h.sideHP[0]+h.sideHP[1] == p.TotalDamage {
		for i := range totals {
			totals[i].HP = &h.sideHP[i]
		}
	}
	return &totals
}

// Use local roster indices, never Steam IDs.
func project(r *parser.ReplayData) ([]byte, []byte, error) {
	return projectWithUtility(r, true)
}
func projectWithUtility(r *parser.ReplayData, canInflate bool) ([]byte, []byte, error) {
	bad := errors.New("incomplete")
	if len(r.Players) == 0 || len(r.Players) > 64 || len(r.Rounds) == 0 || len(r.Rounds) > 100 || len(r.PlayerFrames) == 0 || len(r.PlayerFrames) > 800000 || r.Header.TickRate <= 0 {
		return nil, nil, bad
	}
	m := report{Map: r.Header.MapName, Rate: r.Header.TickRate}
	ids := map[uint64]byte{}
	for i, p := range r.Players {
		ids[p.SteamID] = byte(i + 1)
		a := row{nil, p.Name, p.Kills, p.Deaths, p.Assists, p.RoundsPlayed, p.KASTRounds, nil, p.StatsAvailable && p.RoundsPlayed > 0}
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
	conflicts := map[uint64]bool{}
	var rd *parser.RoundData
	for i, f := range r.PlayerFrames {
		if rd == nil || f.Tick < rd.StartTick || f.Tick > rd.EndTick {
			rd = recordedRound(r, f.Tick)
		}
		if rd != nil && f.Tick >= rd.FreezetimeEndTick && (f.Team == 2 || f.Team == 3) && rd.Credits[f.SteamID].Side != f.Team {
			conflicts[f.SteamID] = true
		}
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
	if m.Weapons != nil {
		m.Weapons.AwpTimes = awpTimes(r, ids, m.Weapons)
	}
	m.Utility = utility(r, ids)
	if len(ids) == len(r.Players) && ids[0] == 0 {
		for i, p := range r.Players {
			if conflicts[p.SteamID] {
				continue
			}
			var h *hurtReport
			if m.Weapons != nil {
				h = m.Weapons.Damage[byte(i+1)]
			}
			totals := sideTotals(r, p, h)
			if totals == nil {
				continue
			}
			validKAST := totals[0].Contributed+totals[1].Contributed == p.KASTRounds
			if validKAST {
				m.Players[i].Sides = totals
			}
			facts := roundFacts{}
			last := r.Rounds[len(r.Rounds)-1]
			if totals[0].HP != nil && p.Board.Tick >= last.FreezetimeEndTick && p.DamageAudit.Post >= 0 && p.ADR == float64(p.TotalDamage)/float64(p.RoundsPlayed) {
				facts.HP = &h.sideHP
			}
			if !validKAST && facts.HP == nil {
				continue
			}
			for _, rd := range r.Rounds {
				c := rd.Credits[p.SteamID]
				facts.Side = append(facts.Side, c.Side)
				if validKAST {
					facts.KAST = append(facts.KAST, c.Contributed)
				}
			}
			if m.Facts == nil {
				m.Facts = map[byte]roundFacts{}
			}
			m.Facts[byte(i+1)] = facts
		}
	}
	var fireGroups []pointGroup
	m.FireV1, fireGroups = effectCenters(r, "molotov")
	m.SmokeV1, _ = effectCenters(r, "smoke")
	m.StepsV2 = localSteps(r, ids)
	m.Sources = comparisonSources(r, ids, m.Weapons)
	full := m
	meta, err := json.Marshal(m)
	oversized := len(meta) > 128<<10
	if len(meta) > 128<<10 && m.FireV1 != nil {
		m.FireV1 = nil
		meta, err = json.Marshal(m)
	}
	if len(meta) > 128<<10 && m.Weapons != nil && len(m.Weapons.AwpTimes) > 0 {
		m.Weapons.AwpTimes = nil
		meta, err = json.Marshal(m)
	}
	if len(meta) > 128<<10 && m.Facts != nil {
		m.Facts = nil
		meta, err = json.Marshal(m)
	}
	if len(meta) > 128<<10 && m.Sources != nil {
		m.Sources = nil
		meta, err = json.Marshal(m)
	}
	if len(meta) > 128<<10 && m.StepsV2 != nil {
		m.StepsV2 = nil
		meta, err = json.Marshal(m)
	}
	// Do not displace any existing statistics to fit optional markers.
	if len(meta) > 128<<10 && m.SmokeV1 != nil {
		m.SmokeV1 = nil
		meta, err = json.Marshal(m)
	}
	if len(meta) > 128<<10 {
		for i := range m.Players {
			m.Players[i].Sides = nil
		}
		meta, err = json.Marshal(m)
	}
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
	if err == nil && len(m.FireV1) > 0 {
		m.FirePointsV1 = packFirePoints(m.FireV1, fireGroups, (128<<10)-len(meta))
		if len(m.FirePointsV1) > 0 {
			if extended, e := json.Marshal(m); e == nil && len(extended) <= 128<<10 {
				meta = extended
			}
		}
	}
	// Add audio last, after every existing layer including detailed fire.
	if err == nil {
		budget := (128 << 10) - len(meta)
		m.GlockV1 = localGlock(r, ids, budget)
		// Keep the original detailed fire selection. Change encoding only
		// when the space buys more complete, verified shot groups.
		if len(m.GlockV1) < 5120 && len(r.ShotEvents) > len(m.GlockV1)/5 {
			if packed := deltaSteps(m.StepsV2); packed != nil {
				// Equal-length JSON keys, standard padded base64.
				saved := 4 * ((len(m.StepsV2)+2)/3 - (len(packed)+2)/3)
				if more := localGlock(r, ids, budget+saved); len(more) > len(m.GlockV1) {
					m.StepsV3, m.StepsV2, m.GlockV1 = packed, nil, more
				}
			}
		}
		if len(m.GlockV1) > 0 {
			if extended, e := json.Marshal(m); e == nil && len(extended) <= 128<<10 {
				meta = extended
			}
		}
	}
	// Append only after the final encoding choice. A rejected optional
	// layer can still be present in m, so never re-marshal the full report.
	if err == nil {
		meta = withDefuseClocks(meta, r, ids)
		if canInflate && oversized && m.Utility != nil {
			meta = restoreLayers(meta, full)
			if !bytes.Contains(meta, []byte(`"DefuseV1":`)) {
				meta = withDefuseClocks(meta, r, ids)
			}
		}
		if m.SmokeV1 == nil && len(full.SmokeV1) > 0 {
			meta = withCompactSmoke(meta, full.SmokeV1)
		}
		meta = withLineup(meta, r, ids)
	}
	return meta, data, err
}

// Anonymous direct-only participation. A disconnected player can retain frames.
// Append last so even a full report keeps all previously admitted layers.
func withLineup(meta []byte, r *parser.ReplayData, ids map[uint64]byte) []byte {
	if len(ids) <= 10 || len(ids) > 64 || len(ids) != len(r.Players) || ids[0] != 0 ||
		len(r.Rounds) == 0 || len(r.Rounds) > 100 || len(meta) < 2 || meta[len(meta)-1] != '}' {
		return meta
	}
	type member struct {
		Sides string
		Bot   bool `json:",omitempty"`
	}
	rows := make([]member, len(ids))
	for i, p := range r.Players {
		if ids[p.SteamID] != byte(i+1) || !p.StatsAvailable || p.RoundsPlayed <= 0 {
			return meta
		}
		var sides []byte
		played := 0
		for _, rd := range r.Rounds {
			if len(rd.Credits) != 10 {
				return meta
			}
			side := 0
			if c, ok := rd.Credits[p.SteamID]; ok {
				if c.Side != 2 && c.Side != 3 {
					return meta
				}
				side = c.Side
				played++
			}
			sides = append(sides, '0'+byte(side))
		}
		if played != p.RoundsPlayed {
			return meta
		}
		rows[i] = member{string(sides), p.RecordedBot}
	}
	const key = `,"LineupV1":`
	body, err := json.Marshal(rows)
	if err != nil || len(meta)+len(key)+len(body) > 128<<10 {
		return meta
	}
	out := append(meta[:len(meta)-1], key...)
	return append(append(out, body...), '}')
}

// Private starts only. The server clock was sampled with an exact pawn and kit.
// Never serialize the entity handle, SteamID or raw server timestamps.
func withDefuseClocks(meta []byte, r *parser.ReplayData, ids map[uint64]byte) []byte {
	if len(r.Bombs) > 2048 || len(ids) != len(r.Players) || ids[0] != 0 || len(meta) < 2 || meta[len(meta)-1] != '}' {
		return meta
	}
	var rows [][6]int
	for _, b := range r.Bombs {
		c := b.Clock
		slot := ids[b.PlayerSteamID]
		if b.EventType != "defuse_start" || c == nil || c.Rate != r.Header.TickRate || slot == 0 || !recorded(r, b.Tick) {
			continue
		}
		if len(rows) >= 64 {
			return meta
		}
		kit := 0
		if b.HasKit {
			kit = 1
		}
		rows = append(rows, [6]int{b.Tick, int(slot), kit, c.TimerTicks, c.DurationTicks, c.MarginTicks})
	}
	if len(rows) < 2 {
		return meta
	}
	const key = `,"DefuseV1":`
	body, err := json.Marshal(rows)
	if err != nil || len(meta)+len(key)+len(body) > 128<<10 {
		return meta
	}
	out := append(meta[:len(meta)-1], key...)
	return append(append(out, body...), '}')
}

func localPoses(r *parser.ReplayData) []byte {
	// Local-only optional pose tags. Never add weapon metadata to the clean archive.
	poses := make([]byte, len(r.PlayerFrames))
	for i, frame := range r.PlayerFrames {
		if !frame.IsAlive || frame.ZoomLevel != 0 || frame.IsReloading {
			continue
		}
		switch frame.Weapon {
		case "AWP":
			poses[i] = 1
		case "Desert Eagle":
			poses[i] = 2
		case "Glock-18":
			poses[i] = 3
		case "USP-S":
			poses[i] = 4
		}
	}
	return poses
}

// Direct import only. The parser checks life at the footstep event itself.
// Its synthetic noise duration and proximity radius are not audio evidence.
func localSteps(r *parser.ReplayData, ids map[uint64]byte) []byte {
	if len(ids) != len(r.Players) {
		return nil
	}
	var steps []byte
	for _, n := range r.Noises {
		slot := ids[n.SteamID]
		if n.NoiseType != "footstep" || n.SteamID == 0 || slot == 0 || n.Tick <= 0 || !recorded(r, n.Tick) {
			continue
		}
		// Preserve event-time float32 coordinates, independent of sampled frames.
		if n.Tick > 0x7fffffff || (n.X == 0 && n.Y == 0 && n.Z == 0) ||
			!(math.Abs(float64(n.X)) <= 1e6 && math.Abs(float64(n.Y)) <= 1e6 && math.Abs(float64(n.Z)) <= 1e6) {
			continue
		}
		if len(steps) >= 8192*17 {
			return nil
		}
		steps = binary.LittleEndian.AppendUint32(steps, uint32(n.Tick))
		steps = append(steps, slot)
		for _, v := range [...]float32{n.X, n.Y, n.Z} {
			steps = binary.LittleEndian.AppendUint32(steps, math.Float32bits(v))
		}
	}
	return steps
}

// Chronological, partial by design. Drop a contradictory or duplicate
// owner/frame and never split a simultaneous group at the byte limit.
func localGlock(r *parser.ReplayData, ids map[uint64]byte, budget int) []byte {
	limit := min(1024, (budget-len(`,"GlockV1":""`))/4*3/5)
	if limit <= 0 || len(ids) != len(r.Players) {
		return nil
	}
	var out []byte
	var last int
	for i := 0; i < len(r.ShotEvents); {
		tick := r.ShotEvents[i].Tick
		if tick < last || tick > 0x7fffffff {
			return nil
		}
		last = tick
		var seen, valid uint64
		for i < len(r.ShotEvents) && r.ShotEvents[i].Tick == tick {
			s := r.ShotEvents[i]
			i++
			id := ids[s.PlayerSteamID]
			if id == 0 {
				continue
			}
			bit := uint64(1) << (id - 1)
			if seen&bit != 0 {
				valid &^= bit
			} else if r.ReviewGlockSingle(s) {
				valid |= bit
			}
			seen |= bit
		}
		if valid == 0 {
			continue
		}
		rd := recordedRound(r, tick)
		if rd == nil || rd.FreezetimeEndTick < rd.StartTick || rd.FreezetimeEndTick <= 0 || tick <= rd.FreezetimeEndTick || tick >= rd.EndTick {
			continue
		}
		before := len(out)
		for id := byte(1); valid != 0; id++ {
			if valid&1 != 0 {
				if len(out) >= limit*5 {
					return out[:before]
				}
				out = binary.LittleEndian.AppendUint32(out, uint32(tick))
				out = append(out, id)
			}
			valid >>= 1
		}
	}
	return out
}

// StepsV3: LE count, then uint16 deltas from zero and verbatim slot/XYZ,
// followed by IEEE CRC32. Any unrepresentable sequence stays entirely V2.
func deltaSteps(raw []byte) []byte {
	if len(raw)%17 != 0 || len(raw) <= 3*17 || len(raw) > 8192*17 {
		return nil
	}
	out := binary.LittleEndian.AppendUint16(make([]byte, 0, 6+15*(len(raw)/17)), uint16(len(raw)/17))
	var last uint32
	var seen uint64
	for len(raw) > 0 {
		t := binary.LittleEndian.Uint32(raw)
		if t == 0 || t < last || t-last > 65535 || raw[4] == 0 || raw[4] > 64 {
			return nil
		}
		if t != last {
			seen = 0
		}
		bit := uint64(1) << (raw[4] - 1)
		if seen&bit != 0 {
			return nil
		}
		seen |= bit
		out = binary.LittleEndian.AppendUint16(out, uint16(t-last))
		out = append(out, raw[4:17]...)
		raw = raw[17:]
		last = t
	}
	return binary.LittleEndian.AppendUint32(out, crc32.ChecksumIEEE(out))
}
