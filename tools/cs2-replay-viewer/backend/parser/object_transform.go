package parser

import (
	"math"

	"github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/constants"
	st "github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/sendtables"
)

// Network creation can be later than map spawn. These are two independent
// observations on the enclosing generation's CreatedTick and other_death Tick.
// Neither is a map placement ID or a transform to apply to the renderer.
type ObjectTransforms struct {
	Source     string
	AtCreation ObjectTransform
	AtDeath    ObjectTransform
}

type ObjectTransform struct {
	Position [3]float64 // Entity.Position in Source units
	Rotation [3]float32 // native QAngle order
	Scale    float32
}

func readObjectTransform(e st.Entity) *ObjectTransform {
	field := func(key string) any {
		v, ok := e.PropertyValue("CBodyComponent." + key)
		if !ok {
			return nil
		}
		return v.Any
	}
	if field("m_hParent") != uint64(constants.InvalidEntityHandleSource2) {
		return nil
	}
	angles, ok := field("m_angRotation").([3]float32)
	scale, scaled := field("m_flScale").(float32)
	if !ok || !scaled || !(scale > 0) || math.IsInf(float64(scale), 0) {
		return nil
	}
	// Position() alone returns zero on incomplete data. Check the actual
	// network components first. Accept only the bounded Source coordinate
	// domain. Allow offsets up to 1024 exclusive (observed values exceed 511).
	for i, axis := range []string{"X", "Y", "Z"} {
		cell, hasCell := field("m_cell" + axis).(uint64)
		offset, hasOffset := field("m_vec" + axis).(float32)
		if !hasCell || cell >= 64 || !hasOffset || !(offset >= 0 && offset < 1024) || !(angles[i] >= -360 && angles[i] <= 360) {
			return nil
		}
	}
	p := e.Position()
	xyz := [3]float64{p.X, p.Y, p.Z}
	if xyz == [3]float64{} {
		return nil
	}
	for _, n := range xyz {
		if !(math.Abs(n) <= 16384) {
			return nil
		}
	}
	return &ObjectTransform{Position: xyz, Rotation: angles, Scale: scale}
}
