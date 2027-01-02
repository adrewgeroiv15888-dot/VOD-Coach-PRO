package parser

import (
	"testing"

	st "github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/sendtables"
)

func TestBurningPointTrack(t *testing.T) {
	xyz := [3]float32{1, 2, -3}
	values := map[string]any{"m_fireCount": int32(1), "m_bFireIsBurning.0000": true, "m_firePositions.0000": xyz}
	get := func(key string) (st.PropertyValue, bool) { v, ok := values[key]; return st.PropertyValue{Any: v}, ok }
	n := NadeEvent{Tick: 10, fireTrack: &fireTrack{last: 9}}
	n.observeFire(10, true)
	if !n.fireTrack.sample(10, get) {
		t.Fatal("first")
	}
	values["m_fireCount"] = int32(2)
	values["m_bFireIsBurning.0001"] = true
	values["m_firePositions.0001"] = [3]float32{4, 5, 6}
	if !n.fireTrack.sample(11, get) {
		t.Fatal("second")
	}
	values["m_bFireIsBurning.0000"] = false
	if !n.fireTrack.sample(12, get) || n.ReviewFirePoints() != nil {
		t.Fatal("unconfirmed end")
	}
	n.observeFire(13, false)
	pts := n.ReviewFirePoints()
	if len(pts) != 2 || pts[0] != (FirePoint{10, 12, xyz}) || pts[1].Start != 11 || pts[1].End != 13 {
		t.Fatal(pts)
	}
	if n.fireTrack.sample(14, get) {
		t.Fatal("gap")
	}
	values["m_bFireIsBurning.0000"] = true
	if n.fireTrack.sample(13, get) {
		t.Fatal("reactivation")
	}
	values["m_fireCount"] = int32(1)
	for _, v := range []any{nil, []float32{1}, [3]float32{}, [3]float32{2, 3, 4}} {
		f := fireTrack{last: 10, points: []FirePoint{{10, 11, xyz}}}
		values["m_firePositions.0000"] = v
		if f.sample(11, get) {
			t.Fatal("missing or moved")
		}
	}
}
