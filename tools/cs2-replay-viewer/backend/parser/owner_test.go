package parser

import (
	"reflect"
	"testing"

	"github.com/golang/geo/r3"
	d "github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs"
	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/common"
	st "github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/sendtables"
)

type ownerEntity struct {
	st.Entity
	value   any
	missing bool
}

func (e *ownerEntity) PropertyValue(name string) (st.PropertyValue, bool) {
	if name != "m_hOwnerEntity" || e.missing {
		return st.PropertyValue{}, false
	}
	return st.PropertyValue{Any: e.value}, true
}
func (*ownerEntity) Position() r3.Vector { return r3.Vector{X: 1} }

type ownerRoster struct {
	d.Participants
	found map[uint64]*common.Player
	calls int
}

func (r *ownerRoster) FindByPawnHandle(h uint64) *common.Player { r.calls++; return r.found[h] }

type ownerState struct {
	d.GameState
	roster *ownerRoster
	items  map[int]*common.Equipment
}

func (s *ownerState) Participants() d.Participants       { return s.roster }
func (s *ownerState) Weapons() map[int]*common.Equipment { return s.items }

type ownerParser struct {
	d.Parser
	state *ownerState
}

func (p ownerParser) GameState() d.GameState { return p.state }
func (ownerParser) TickRate() float64        { return 64 }

func TestOwnerFrame(t *testing.T) {
	run := func(mode parseMode) (*frameRecorder, int) {
		roster := &ownerRoster{found: map[uint64]*common.Player{}}
		items := map[int]*common.Equipment{}
		for i := 1; i <= 2; i++ {
			items[i] = &common.Equipment{Type: common.EqAK47, Entity: &ownerEntity{value: uint64(9)}}
		}
		p := ownerParser{state: &ownerState{roster: roster, items: items}}
		r := &frameRecorder{mode: mode, currentRound: &RoundData{StartTick: 1},
			priorRoundDroppedEntities: map[int]struct{}{2: {}},
			activeDroppedEquipment:    map[int]activeDroppedEquipment{},
			pendingEquipmentDrops:     []pendingEquipmentDrop{{tick: 10, steamID: 1, category: "weapon"}}}
		for _, tick := range []int{10, 14, 18} {
			r.recordDroppedEquipment(p, tick)
		}
		// Same handle now resolves. Even a second call at the same tick must recheck.
		roster.found[9] = &common.Player{}
		r.recordDroppedEquipment(p, 18)
		if len(r.activeDroppedEquipment) != 0 || len(r.priorRoundDroppedEntities) != 0 ||
			len(r.droppedEquipment) != 1 || r.droppedEquipment[0].EndTick != 17 ||
			len(r.noises) != 1 || r.noises[0].Tick != 18 || r.noises[0].NoiseType != "weapon_drop" {
			t.Fatal("incorrect pickup, prior-round item or settled noise")
		}
		return r, roster.calls
	}
	original, before := run(reviewReference)
	if before != 8 {
		t.Fatalf("reference lookups %d", before)
	}
	for _, mode := range []parseMode{desktopParse, browserReview, browserParse} {
		got, calls := run(mode)
		if !reflect.DeepEqual(original.droppedEquipment, got.droppedEquipment) || !reflect.DeepEqual(original.noises, got.noises) {
			t.Fatalf("mode %d changed drop or noise", mode)
		}
		want := 4
		if mode == browserParse {
			want = before
		}
		if calls != want {
			t.Fatalf("mode %d: pawn lookups %d, want %d", mode, calls, want)
		}
	}
}

func TestDesktopFrameOwnerSerialAndRoundBoundary(t *testing.T) {
	const first, next uint64 = 7, 7 + (1 << 32)
	roster := &ownerRoster{found: map[uint64]*common.Player{first: {}}}
	items := map[int]*common.Equipment{}
	for id, h := range []uint64{first, first, next, next} {
		items[id+1] = &common.Equipment{Type: common.EqAK47, Entity: &ownerEntity{value: h}}
	}
	p := ownerParser{state: &ownerState{roster: roster, items: items}}
	r := &frameRecorder{mode: desktopParse, currentRound: &RoundData{StartTick: 10},
		activeDroppedEquipment: map[int]activeDroppedEquipment{}}
	r.recordDroppedEquipment(p, 10)
	if roster.calls != 2 || len(r.activeDroppedEquipment) != 2 {
		t.Fatalf("serials: lookups %d, drops %d", roster.calls, len(r.activeDroppedEquipment))
	}
	for _, id := range []int{3, 4} {
		if _, ok := r.activeDroppedEquipment[id]; !ok {
			t.Fatal("aliased full handles")
		}
	}
	delete(roster.found, first)
	roster.found[next] = &common.Player{}
	r.rememberCurrentlyDroppedEquipment(p)
	want := map[int]struct{}{1: {}, 2: {}}
	if roster.calls != 6 || !reflect.DeepEqual(r.priorRoundDroppedEntities, want) {
		t.Fatal("round boundary did not independently resolve all owners")
	}
	r.recordDroppedEquipment(p, 10)
	if roster.calls != 8 || len(r.activeDroppedEquipment) != 0 || !reflect.DeepEqual(r.priorRoundDroppedEntities, want) {
		t.Fatal("stale ownership after boundary at same tick")
	}
}

func TestReviewOwnerKeysAndFallback(t *testing.T) {
	owner := &common.Player{}
	roster := &ownerRoster{found: map[uint64]*common.Player{7: owner}}
	p := ownerParser{state: &ownerState{roster: roster}}
	var cache frameOwners
	e := &ownerEntity{}
	item := &common.Equipment{Entity: e}
	if isEquipmentDropped(nil, p, &cache) || isEquipmentDropped(&common.Equipment{}, p, &cache) {
		t.Fatal("nil equipment or entity")
	}
	for _, missing := range []bool{true, false} {
		e.missing = missing
		item.Owner = owner
		if isEquipmentDropped(item, p, &cache) {
			t.Fatal("ignored owner")
		}
		item.Owner = nil
		if !isEquipmentDropped(item, p, &cache) {
			t.Fatal("cached missing property")
		}
	}
	if roster.calls != 0 || cache.used != 0 {
		t.Fatal("fallback polluted cache")
	}
	for _, h := range []uint64{7, 7, 7 + (1 << 32), 7, 0, 0, ^uint64(0), ^uint64(0)} {
		e.value = h
		if isEquipmentDropped(item, p, &cache) != (h != 7) {
			t.Fatal("aliased full handles")
		}
	}
	if roster.calls != 4 {
		t.Fatal("repeated lookup")
	}
	for h := uint64(100); h < 112; h++ {
		e.value = h
		if !isEquipmentDropped(item, p, &cache) {
			t.Fatal("unexpected owner")
		}
	}
	e.value = uint64(999)
	for i := 0; i < 2; i++ {
		if !isEquipmentDropped(item, p, &cache) {
			t.Fatal("overflow")
		}
	}
	e.value = uint64(7)
	if isEquipmentDropped(item, p, &cache) || roster.calls != 18 {
		t.Fatal("overflow changed resolver or evicted owner")
	}
}

func TestReviewOwnerRepeatedInventory(t *testing.T) {
	roster := &ownerRoster{found: map[uint64]*common.Player{}}
	p := ownerParser{state: &ownerState{roster: roster}}
	entity := &ownerEntity{}
	item := &common.Equipment{Entity: entity}
	for frame := 0; frame < 32; frame++ {
		var cache frameOwners
		for n := uint64(1); n <= 10; n++ {
			if int(n)%2 == frame%2 {
				roster.found[n] = &common.Player{}
			} else {
				delete(roster.found, n)
			}
		}
		for j := 0; j < 55; j++ {
			entity.value = uint64(j % 11)
			if isEquipmentDropped(item, p, nil) != isEquipmentDropped(item, p, &cache) {
				t.Fatal("ownership mismatch")
			}
		}
	}
	if roster.calls != 32*(55+11) {
		t.Fatalf("unexpected resolution count %d", roster.calls)
	}
}
