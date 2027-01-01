package parser

import (
	"bytes"
	"encoding/json"
	"math"
	"reflect"
	"testing"

	"github.com/golang/geo/r3"
	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/constants"
	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/events"
	st "github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/sendtables"
)

type objectClass struct {
	st.ServerClass
	name string
}

func (c objectClass) Name() string { return c.name }

type testObject struct {
	st.Entity
	id, serial int
	class      string
	removed    func()
	model      any
	fields     map[string]any
	pos        r3.Vector
}

func (e *testObject) PropertyValue(name string) (st.PropertyValue, bool) {
	if name != "CBodyComponent.m_hModel" {
		v, ok := e.fields[name]
		return st.PropertyValue{Any: v}, ok
	}
	return st.PropertyValue{Any: e.model}, name == "CBodyComponent.m_hModel" && e.model != nil
}
func (e *testObject) Position() r3.Vector         { return e.pos }
func (e *testObject) ID() int                     { return e.id }
func (e *testObject) SerialNum() int              { return e.serial }
func (e *testObject) ServerClass() st.ServerClass { return objectClass{name: e.class} }
func (e *testObject) OnDestroy(fn func()) {
	if e.removed != nil {
		panic("duplicate removal callback")
	}
	e.removed = fn
}
func (e *testObject) remove() {
	if e.removed != nil {
		e.removed()
	}
}

func TestObjectDeathSeekAndReopen(t *testing.T) {
	rounds := []RoundData{{RoundNumber: 1, StartTick: 10, EndTick: 89}, {RoundNumber: 2, StartTick: 90, EndTick: 180}}
	o := objectRecorder{slots: make(map[int]*objectLife)}
	clock := 40
	now := func() int { return clock }
	e := &testObject{id: 7, serial: 1029, class: "CBreakable"}
	o.created(9, e)
	o.startRound(10)
	death := events.OtherDeath{OtherID: 7, OtherType: "func_breakable"}
	o.observe(34, death, e, now)
	o.observe(34, death, e, now)
	e.remove()
	// Same index and low serial bits. An unrelated class later takes the slot.
	next := &testObject{id: 7, serial: 5, class: "CBreakable"}
	o.created(52, next)
	clock = 69
	o.observe(69, death, next, now)
	next.remove()
	o.created(81, &testObject{id: 7, serial: 6, class: "CChicken"})
	reused := &testObject{id: 7, serial: 5, class: "CBreakable"}
	o.created(90, reused)
	o.startRound(90)
	clock = 150
	o.observe(150, death, reused, now)
	reused.remove()
	first := ObjectGeneration{"CBreakable", 7, 1029, 9}
	second := ObjectGeneration{"CBreakable", 7, 5, 52}
	third := ObjectGeneration{"CBreakable", 7, 5, 90}
	want := []MapObjectDeath{{first, 1, 34, 40, 51, nil, nil}, {second, 1, 69, 69, 80, nil, nil}, {third, 2, 150, 150, 180, nil, nil}}
	got := o.timeline(rounds)
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("got %+v", got)
	}
	data, err := json.Marshal(ReplayData{ObjectDeaths: got})
	if err != nil {
		t.Fatal(err)
	}
	var replay ReplayData
	if err = json.Unmarshal(data, &replay); err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(replay.ObjectDeaths, want) {
		t.Fatal("lost lifetime on reopen")
	}
	for _, d := range replay.ObjectDeaths {
		for _, tick := range []int{d.EndTick, d.Tick - 1, d.Tick, d.EndTick + 1, d.RemovedTick, d.Tick - 1} {
			if d.RecordedAt(d.ObjectGeneration, d.RoundNumber, tick) != (tick >= d.Tick && tick <= d.EndTick) {
				t.Fatalf("bad seek %+v @ %d", d, tick)
			}
		}
		if d.RecordedAt(d.ObjectGeneration, d.RoundNumber+1, d.Tick) {
			t.Fatal("cross-round match")
		}
	}
	for _, wrong := range []ObjectGeneration{
		{"CBreakable", 7, 5, 9}, {"CDynamicProp", 7, 1029, 9},
		{"CBreakable", 8, 1029, 9}, {"CBreakable", 7, 1029, 90},
	} {
		if got[0].RecordedAt(wrong, 1, 34) {
			t.Fatalf("matched %+v", wrong)
		}
	}
	if fresh := new(objectRecorder).timeline(rounds); fresh != nil {
		t.Fatal("state crossed replays")
	}
}

func TestObjectDeathNeedsConsistentLifetime(t *testing.T) {
	for _, scenario := range []string{
		"delete only", "no removal", "wrong live instance", "serial changed", "unknown type",
		"conflict", "duplicate tick conflict", "missing entity", "spawn tick", "replace on removal tick",
		"late callback", "reset before removal", "warmup", "overlap", "unsupported door", "out of range", "overflow",
	} {
		t.Run(scenario, func(t *testing.T) {
			o := objectRecorder{slots: make(map[int]*objectLife)}
			e := &testObject{id: 9, serial: 13, class: "CDynamicProp"}
			rounds := []RoundData{{RoundNumber: 1, StartTick: 20, EndTick: 66}, {RoundNumber: 2, StartTick: 67, EndTick: 120}}
			ev := events.OtherDeath{OtherID: 9, OtherType: "prop_dynamic"}
			start, tick, remove := 18, 55, 56
			var live st.Entity = e
			switch scenario {
			case "wrong live instance":
				live = &testObject{id: 9, serial: 13, class: "CDynamicProp"}
			case "missing entity":
				live = nil
			case "unknown type":
				ev.OtherType = "func_breakable"
			case "spawn tick":
				start = tick
			case "reset before removal":
				remove = 67
			case "warmup":
				tick, remove = 19, 19
			case "overlap":
				rounds[1].StartTick = 65
			case "out of range":
				e.serial = 1 << 17
			case "overflow":
				o.deaths = make([]*objectLife, maxObjectDeaths)
			case "unsupported door":
				e.class = "CPropDoorRotating"
				ev.OtherType = "prop_door_rotating"
			}
			o.created(start, e)
			o.startRound(20)
			if scenario == "serial changed" {
				e.serial += 1024
			}
			now := func() int { return remove }
			if scenario != "delete only" {
				o.observe(tick, ev, live, now)
			}
			if scenario == "conflict" {
				o.observe(tick+1, ev, live, now)
			}
			if scenario == "duplicate tick conflict" {
				ev.OtherType = "func_breakable"
				o.observe(tick, ev, live, now)
			}
			replacement := &testObject{id: 9, serial: 14, class: "CDynamicProp"}
			if scenario == "late callback" {
				o.created(tick+1, replacement)
			}
			if scenario != "no removal" {
				e.remove()
			}
			if scenario == "replace on removal tick" {
				o.created(remove, replacement)
			}
			if got := o.timeline(rounds); len(got) != 0 {
				t.Fatalf("unexpected evidence %+v", got)
			}
		})
	}
}

func TestUnfinishedRestartCutsOffPaddedRound(t *testing.T) {
	o := objectRecorder{slots: make(map[int]*objectLife)}
	e := &testObject{id: 9, serial: 0, class: "CPhysicsPropMultiplayer"}
	o.startRound(10)
	o.created(10, e)
	death := events.OtherDeath{OtherID: 9, OtherType: "prop_physics_multiplayer"}
	o.observe(30, death, e, func() int { return 30 })
	e.remove()
	o.startRound(50)
	next := &testObject{id: 10, serial: 5, class: "CDynamicProp"}
	o.created(50, next)
	o.observe(60, events.OtherDeath{OtherID: 10, OtherType: "prop_dynamic"}, next, func() int { return 60 })
	next.remove()
	got := o.timeline([]RoundData{{RoundNumber: 1, StartTick: 10, EndTick: 70}})
	if len(got) != 1 || got[0].EndTick != 49 || got[0].Tick != 30 {
		t.Fatalf("crossed restart: %+v", got)
	}
}

func TestObjectModelAtDeath(t *testing.T) {
	const handle uint64 = 1<<63 + 7
	for _, tc := range []struct {
		name             string
		first, duplicate any
		want             bool
	}{
		{"exact", handle, handle, true},
		{"absent", nil, handle, false},
		{"changed", handle, handle + 1, false},
		{"lost", handle, nil, false},
		{"empty", uint64(0), uint64(0), false},
		{"invalid", ^uint64(0), ^uint64(0), false},
		{"rounded", float64(handle), float64(handle), false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			o := objectRecorder{slots: make(map[int]*objectLife)}
			o.startRound(10)
			death := events.OtherDeath{OtherID: 7, OtherType: "func_breakable"}
			for i, serial := range []int{1029, 5} {
				tick := 20 + i*30
				e := &testObject{id: 7, serial: serial, class: "CBreakable", model: tc.first}
				o.created(tick-1, e)
				now := func() int { return tick + 1 }
				o.observe(tick, death, e, now)
				e.model = tc.duplicate
				o.observe(tick, death, e, now)
				e.model = handle + 2
				e.remove()
			}
			got := o.timeline([]RoundData{{RoundNumber: 1, StartTick: 10, EndTick: 90}})
			if len(got) != 2 || got[0].RecordedAt(got[1].ObjectGeneration, 1, 50) {
				t.Fatal("crossed lifetime")
			}
			for _, d := range got {
				data, err := json.Marshal(d)
				if err != nil {
					t.Fatal(err)
				}
				if tc.want {
					var back MapObjectDeath
					if !bytes.Contains(data, []byte(`"Handle":"9223372036854775815"`)) || json.Unmarshal(data, &back) != nil ||
						back.ModelAtDeath == nil || back.ModelAtDeath.Source != "CBodyComponent.m_hModel" || back.ModelAtDeath.Handle != handle {
						t.Fatal(string(data))
					}
				} else if bytes.Contains(data, []byte("ModelAtDeath")) {
					t.Fatal(string(data))
				}
			}
		})
	}
}

func locatedProp() *testObject {
	e := &testObject{id: 7, serial: 1030, class: "CDynamicProp", model: uint64(42), pos: r3.Vector{X: 1, Y: 2, Z: 3}, fields: map[string]any{
		"CBodyComponent.m_hParent":     uint64(constants.InvalidEntityHandleSource2),
		"CBodyComponent.m_angRotation": [3]float32{0, 90, 0},
		"CBodyComponent.m_flScale":     float32(1),
	}}
	for i, axis := range []string{"X", "Y", "Z"} {
		e.fields["CBodyComponent.m_cell"+axis] = uint64(31)
		e.fields["CBodyComponent.m_vec"+axis] = float32(513 + i)
	}
	return e
}

func TestObjectTransformGuards(t *testing.T) {
	for key, bad := range map[string]any{"m_cellZ": uint64(64), "m_cellY": int(31), "m_vecX": float32(math.NaN()), "m_vecY": float32(-1), "m_hParent": uint64(7), "m_angRotation": [3]float32{float32(math.Inf(1))}, "m_flScale": float32(0)} {
		e := locatedProp()
		k := "CBodyComponent." + key
		e.fields[k] = bad
		if readObjectTransform(e) != nil {
			t.Fatal(key)
		}
		delete(e.fields, k)
		if readObjectTransform(e) != nil {
			t.Fatal("missing", key)
		}
	}
	for _, p := range []r3.Vector{{}, {X: math.NaN()}, {Z: 1e6}} {
		e := locatedProp()
		e.pos = p
		if readObjectTransform(e) != nil {
			t.Fatal(p)
		}
	}
}

func TestObjectTransformLifetime(t *testing.T) {
	for _, mode := range []string{"moved", "parent", "model", "duplicate", "level", "round", "reuse"} {
		t.Run(mode, func(t *testing.T) {
			o := objectRecorder{slots: map[int]*objectLife{}}
			o.startRound(10)
			e := locatedProp()
			o.created(12, e)
			e.pos.X = 4
			e.fields["CBodyComponent.m_vecX"] = float32(516)
			e.fields["CBodyComponent.m_angRotation"] = [3]float32{0, 120, 0}
			switch mode {
			case "parent":
				e.fields["CBodyComponent.m_hParent"] = uint64(2)
			case "model":
				e.model = uint64(43)
			case "round":
				o.startRound(20)
			case "reuse":
				e = locatedProp()
				e.serial = 6
				e.model = nil
				o.created(22, e)
				e.model = uint64(42)
			}
			event := events.OtherDeath{OtherID: 7, OtherType: "prop_dynamic"}
			now := func() int { return 31 }
			o.observe(30, event, e, now)
			if mode == "duplicate" {
				e.pos.Y++
				o.observe(30, event, e, now)
			}
			e.remove()
			if mode == "level" {
				o.changedLevel = true
			}
			rounds := []RoundData{{RoundNumber: 1, StartTick: 10, EndTick: 19}, {RoundNumber: 2, StartTick: 20, EndTick: 40}}
			if mode != "round" {
				rounds = rounds[:1]
				rounds[0].EndTick = 40
			}
			got := o.timeline(rounds)
			if len(got) != 1 || got[0].ModelAtDeath == nil {
				t.Fatal("lost death")
			}
			pair := got[0].Transforms
			if mode != "moved" {
				if pair != nil {
					t.Fatal("unverified pair")
				}
			} else if pair == nil || pair.AtCreation.Position[0] != 1 || pair.AtDeath.Position[0] != 4 || pair.AtCreation.Rotation[1] != 90 || pair.AtDeath.Rotation[1] != 120 || pair.AtDeath.Scale != 1 {
				t.Fatal(pair)
			}
		})
	}
}
