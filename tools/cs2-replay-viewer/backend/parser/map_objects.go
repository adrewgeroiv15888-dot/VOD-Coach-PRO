package parser

import (
	"sort"

	demo "github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs"
	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/constants"
	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/events"
	st "github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/sendtables"
)

// ObjectGeneration identifies one network lifetime in this replay only. Neither
// an entity slot nor a model name is a map authoring ID or a glTF node binding.
type ObjectGeneration struct {
	Class       string
	EntityID    int
	Serial      int
	CreatedTick int
}

const objectModelProperty = "CBodyComponent.m_hModel"

// ObjectModelSample records the network resource value at other_death only.
// A model may be shared by many instances. It is not a placement or collider
// ID. Keep all 64 bits even for JSON readers using double precision.
type ObjectModelSample struct {
	Source string
	Handle uint64 `json:"Handle,string"`
}

func objectModel(e st.Entity) *ObjectModelSample {
	value, found := e.PropertyValue(objectModelProperty)
	handle, ok := value.Any.(uint64)
	if !found || !ok || handle == 0 || handle == ^uint64(0) {
		return nil
	}
	return &ObjectModelSample{Source: objectModelProperty, Handle: handle}
}

// MapObjectDeath is private native evidence. Tick is other_death, not the
// (possibly later) network removal. EndTick bounds lookup, not visibility.
type MapObjectDeath struct {
	ObjectGeneration
	RoundNumber  int
	Tick         int
	RemovedTick  int
	EndTick      int
	Transforms   *ObjectTransforms  `json:"Transforms,omitempty"`
	ModelAtDeath *ObjectModelSample `json:"ModelAtDeath,omitempty"`
}

// RecordedAt is independent of seek order. False means no confirmed event for
// this exact generation and round, never evidence that a surface is intact.
func (d MapObjectDeath) RecordedAt(key ObjectGeneration, round, tick int) bool {
	return d.ObjectGeneration == key && d.RoundNumber == round && round > 0 &&
		d.CreatedTick < d.Tick && d.Tick <= d.RemovedTick && d.RemovedTick <= d.EndTick &&
		d.Tick <= tick && tick <= d.EndTick
}

// A restart can cut short a playback tail even when the next round is
// incomplete and therefore absent from the finalized score.
type objectRound struct{ start, next int }

type objectLife struct {
	MapObjectDeath
	round        *objectRound
	entity       st.Entity
	conflict     bool
	initial      *ObjectTransform
	initialModel uint64
}

const maxObjectDeaths = 1 << 14

type objectRecorder struct {
	round        *objectRound
	slots        map[int]*objectLife
	deaths       []*objectLife
	overflow     bool
	changedLevel bool
}

func (o *objectRecorder) startRound(tick int) {
	if o.round != nil {
		o.round.next = tick
	}
	o.round = &objectRound{start: tick}
}

func (o *objectRecorder) bind(p demo.Parser) {
	o.slots = make(map[int]*objectLife)
	p.RegisterEventHandler(func(events.DataTablesParsed) {
		// A slot can be reassigned to any class, including a non-prop.
		for _, class := range p.ServerClasses().All() {
			class.OnEntityCreated(func(e st.Entity) { o.created(p.CurrentFrame(), e) })
		}
	})
	p.RegisterEventHandler(func(events.RoundStart) { o.startRound(p.CurrentFrame()) })
	p.RegisterEventHandler(func(e events.OtherDeath) {
		o.observe(p.CurrentFrame(), e, p.GameState().Entities()[int(e.OtherID)], p.CurrentFrame)
	})
}

func objectType(class string) string {
	switch class {
	case "CBreakable":
		return "func_breakable"
	case "CDynamicProp":
		return "prop_dynamic"
	case "CPhysicsPropMultiplayer":
		return "prop_physics_multiplayer"
	}
	return ""
}

func (o *objectRecorder) created(tick int, e st.Entity) {
	id := e.ID()
	if id <= 0 || id > constants.EntityHandleIndexMaskSource2 || o.overflow {
		return
	}
	if old := o.slots[id]; old != nil {
		if old.RemovedTick >= tick {
			old.conflict = true
		}
		old.EndTick = tick - 1
		old.entity = nil
		delete(o.slots, id)
	}
	class := e.ServerClass().Name()
	// Source 2 packet entities carry a 17-bit serial. Do not truncate it to
	// the shorter serial used by some encoded handles.
	if objectType(class) == "" || tick < 0 || e.SerialNum() < 0 || e.SerialNum() >= 1<<17 {
		return
	}
	key := ObjectGeneration{class, id, e.SerialNum(), tick}
	life := &objectLife{MapObjectDeath: MapObjectDeath{ObjectGeneration: key}, entity: e}
	if model := objectModel(e); model != nil {
		life.initialModel = model.Handle
		life.initial = readObjectTransform(e)
	}
	o.slots[id] = life
}

func (o *objectRecorder) observe(tick int, e events.OtherDeath, live st.Entity, now func() int) {
	life := o.slots[int(e.OtherID)]
	if life == nil || life.conflict || o.overflow || o.round == nil {
		return
	}
	// otherid is an index without a serial. Require the very instance seen
	// at creation, the observed class/type pair, and an unambiguous tick.
	if live == nil || live != life.entity || live.ID() != life.EntityID || live.SerialNum() != life.Serial ||
		live.ServerClass().Name() != life.Class ||
		e.OtherType != objectType(life.Class) || tick <= life.CreatedTick {
		life.conflict = true
		return
	}
	if life.Tick != 0 {
		if life.Transforms != nil {
			if current := readObjectTransform(live); current == nil || *current != life.Transforms.AtDeath {
				life.Transforms = nil
			}
		}
		life.conflict = life.Tick != tick || life.round != o.round
		// Duplicate messages cannot upgrade absent or conflicting evidence.
		if life.ModelAtDeath != nil {
			if sample := objectModel(live); sample == nil || *sample != *life.ModelAtDeath {
				life.ModelAtDeath = nil
				life.Transforms = nil
			}
		}
		return
	}
	if len(o.deaths) >= maxObjectDeaths {
		// Discard the optional track rather than return a truncated timeline.
		o.overflow = true
		o.deaths, o.slots = nil, nil
		return
	}
	life.round = o.round
	life.Tick = tick
	life.ModelAtDeath = objectModel(live)
	if life.initial != nil && life.ModelAtDeath != nil && life.initialModel == life.ModelAtDeath.Handle && life.CreatedTick >= o.round.start {
		if current := readObjectTransform(live); current != nil {
			life.Transforms = &ObjectTransforms{Source: "CBodyComponent: Entity.Position, m_angRotation, m_flScale", AtCreation: *life.initial, AtDeath: *current}
		}
	}
	o.deaths = append(o.deaths, life)
	live.OnDestroy(func() {
		if life.entity == nil {
			life.conflict = true
			return
		}
		life.RemovedTick = now()
		life.entity = nil
	})
}

func (o *objectRecorder) timeline(rounds []RoundData) []MapObjectDeath {
	if len(o.deaths) == 0 {
		return nil
	}
	for i, r := range rounds {
		if r.RoundNumber <= 0 || r.StartTick < 0 || r.StartTick > r.EndTick ||
			(i > 0 && (rounds[i-1].EndTick >= r.StartTick || rounds[i-1].RoundNumber >= r.RoundNumber)) {
			return nil
		}
	}
	var result []MapObjectDeath
	for _, life := range o.deaths {
		d := life.MapObjectDeath
		if o.changedLevel {
			d.Transforms = nil
		}
		if life.conflict || d.RemovedTick < d.Tick {
			continue
		}
		// Use only finalized playback windows, excluding warmup and restarts.
		i := sort.Search(len(rounds), func(i int) bool { return rounds[i].EndTick >= d.Tick })
		if i == len(rounds) || life.round.start != rounds[i].StartTick || d.Tick < rounds[i].StartTick {
			continue
		}
		d.RoundNumber = rounds[i].RoundNumber
		if d.EndTick == 0 || d.EndTick > rounds[i].EndTick {
			d.EndTick = rounds[i].EndTick
		}
		if life.round.next > 0 {
			d.EndTick = min(d.EndTick, life.round.next-1)
		}
		if d.RemovedTick <= d.EndTick {
			result = append(result, d)
		}
	}
	return result
}
