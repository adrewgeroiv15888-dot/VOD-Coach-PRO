package main

import "testing"

func TestStaticSegment(t *testing.T) {
	a, b, c := point{-1, -1, 1}, point{1, -1, 1}, point{0, 1, 1}
	for _, tc := range []struct {
		origin, delta point
		hit           bool
	}{
		{point{}, point{0, 0, 2}, true},
		{point{0, 0, 2}, point{0, 0, -2}, true},
		{point{}, point{0, 0, .5}, false},
		{point{}, point{0, 0, 1}, false},
		{point{3, 0, 0}, point{0, 0, 2}, false},
		{point{}, point{1, 0, 0}, false},
	} {
		if intersects(tc.origin, tc.delta, a, b, c) != tc.hit {
			t.Errorf("unexpected intersection for %+v", tc)
		}
	}
}
