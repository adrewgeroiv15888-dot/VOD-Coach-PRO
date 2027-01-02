package parser

import (
	"fmt"
	"math"

	st "github.com/markus-wa/demoinfocs-golang/v5/pkg/demoinfocs/sendtables"
)

// FirePoint spans a continuous run of replicated burning frames. End is exclusive.
type FirePoint struct {
	Start, End int
	XYZ        [3]float32
}

type fireTrack struct {
	last   int
	points []FirePoint
}

var cellKeys = func() (keys [16][2]string) {
	for i := range keys {
		keys[i] = [2]string{fmt.Sprintf("m_bFireIsBurning.%04d", i), fmt.Sprintf("m_firePositions.%04d", i)}
	}
	return
}()

// Reject the whole detail layer for this entity on gaps, moving or
// reactivated slots, missing flags, or a layout we don't recognize.
func (f *fireTrack) sample(tick int, get func(string) (st.PropertyValue, bool)) bool {
	if tick != f.last+1 {
		return false
	}
	v, _ := get("m_fireCount")
	count, ok := v.Any.(int32)
	if !ok || int(count) < len(f.points) || count < 1 || int(count) > len(cellKeys) {
		return false
	}
	burning := false
	for i := 0; i < int(count); i++ {
		if i == len(f.points) {
			f.points = append(f.points, FirePoint{})
		}
		flag, _ := get(cellKeys[i][0])
		active, ok := flag.Any.(bool)
		if !ok {
			return false
		}
		if !active {
			continue
		}
		burning = true
		pos, _ := get(cellKeys[i][1])
		xyz, ok := pos.Any.([3]float32)
		if !ok {
			return false
		}
		for _, x := range xyz {
			if x == 0 || math.IsNaN(float64(x)) || math.Abs(float64(x)) > 1e6 {
				return false
			}
		}
		p := &f.points[i]
		if p.End == 0 {
			p.Start = tick
			p.XYZ = xyz
		} else if p.End != tick || p.XYZ != xyz {
			return false
		}
		p.End = tick + 1
	}
	f.last = tick
	return burning
}

func (n *NadeEvent) ReviewFirePoints() []FirePoint {
	f := n.fireTrack
	if f == nil || n.ReviewFireEnd() != f.last+1 {
		return nil
	}
	for _, p := range f.points {
		if p.End == 0 {
			return nil
		}
	}
	return f.points
}
