package parser

import (
	"encoding/json"
	"testing"
)

func TestReviewFireNeedsTwoConfirmedEvents(t *testing.T) {
	for _, tc := range []struct {
		events []int
		want   int
	}{
		{nil, 0}, {[]int{10}, 0}, {[]int{-25}, 0}, {[]int{10, -25}, 25},
		{[]int{11, -25}, 0}, {[]int{10, 10, -25}, 0}, {[]int{10, -10}, 0}, {[]int{10, -25, -25}, 0},
	} {
		n := NadeEvent{NadeType: "molotov", Tick: 10, DetonationTick: 10, FadeTick: 1298}
		orig, _ := json.Marshal(n)
		for _, e := range tc.events {
			if e > 0 {
				n.observeFire(e, true)
			} else {
				n.observeFire(-e, false)
			}
		}
		b, _ := json.Marshal(n)
		if string(b) != string(orig) || n.ReviewFireEnd() != tc.want || n.FadeTick != 1298 {
			t.Fatalf("events %v end %d", tc.events, n.ReviewFireEnd())
		}
		n.fireInvalid = true
		if n.ReviewFireEnd() != 0 {
			t.Fatal("conflicting state")
		}
	}
}
