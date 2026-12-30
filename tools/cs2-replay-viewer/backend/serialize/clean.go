package serialize

import (
	"errors"
	"sort"
	"strconv"

	"github.com/adrewgeroiv15888-dot/vod-coach-pro/tools/cs2-replay-viewer/backend/parser"
	pb "github.com/adrewgeroiv15888-dot/vod-coach-pro/tools/cs2-replay-viewer/backend/protobuf"
	"google.golang.org/protobuf/proto"
)

// Local build only. Same allow-list as share/sanitize.mjs. Never construct a
// full PB containing the original identities in the browser.
func Clean(r *parser.ReplayData) ([]byte, error) {
	invalid := errors.New("unsupported v2")
	if len(r.Kills) > 8192 || len(r.Bombs) > 2048 {
		return nil, invalid
	}
	h := convertHeader(&r.Header)
	h.ServerName = ""
	m := &pb.ReplayData{Header: h}
	ids := map[uint64]uint64{}
	for i, p := range r.Players {
		if p.SteamID == 0 || ids[p.SteamID] != 0 {
			return nil, invalid
		}
		ids[p.SteamID] = uint64(i + 1)
		row := convertPlayer(&p)
		row.SteamId = uint64(i + 1)
		row.Name = "Игрок " + strconv.Itoa(i+1)
		m.Players = append(m.Players, row)
	}
	for _, v := range r.Rounds {
		x := convertRound(&v)
		x.WinReason = ""
		m.Rounds = append(m.Rounds, x)
	}
	for _, v := range r.Kills {
		x := convertKill(&v)
		x.KillerSteamId = ids[x.KillerSteamId]
		x.VictimSteamId = ids[x.VictimSteamId]
		x.AssisterSteamId = ids[x.AssisterSteamId]
		x.Weapon = ""
		m.Kills = append(m.Kills, x)
	}
	tail := &pb.ReplayData{}
	for _, v := range r.Bombs {
		x := convertBomb(&v)
		x.PlayerSteamId = ids[x.PlayerSteamId]
		x.Site = ""
		switch x.EventType {
		case "plant_begin", "plant_aborted", "planted", "defuse_start", "defuse_aborted", "defused", "exploded":
		default:
			x.EventType = ""
		}
		tail.Bombs = append(tail.Bombs, x)
	}
	if proto.Size(m)+proto.Size(tail) > 131072 {
		return nil, invalid
	}
	tailSize := proto.Size(tail)
	enc := proto.MarshalOptions{}
	out, err := enc.MarshalAppend(make([]byte, 0, len(r.PlayerFrames)*80), m)
	if err != nil {
		return nil, err
	}
	// Native participant iteration order varies. Canonicalize only inside each tick.
	batch := &pb.ReplayData{}
	for i, f := range r.PlayerFrames {
		f.Weapon = ""
		f.Utilities = nil
		f.Money = 0
		f.SteamID = ids[f.SteamID]
		if f.SteamID == 0 {
			return nil, invalid
		}
		batch.Frames = append(batch.Frames, convertFrame(&f))
		if i+1 < len(r.PlayerFrames) && r.PlayerFrames[i+1].Tick == f.Tick {
			if len(batch.Frames) >= 64 {
				return nil, invalid
			}
			continue
		}
		sort.SliceStable(batch.Frames, func(i, j int) bool { return batch.Frames[i].SteamId < batch.Frames[j].SteamId })
		out, err = enc.MarshalAppend(out, batch)
		if err != nil || len(out)+tailSize > 64<<20 {
			return nil, invalid
		}
		batch.Frames = batch.Frames[:0]
	}
	return enc.MarshalAppend(out, tail)
}
