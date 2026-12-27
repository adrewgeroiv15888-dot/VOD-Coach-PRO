package parser

import "testing"

func TestSmokeExpiryByEntityAndRound(t *testing.T) {
	var r frameRecorder
	n := NadeEvent{NadeType: "smoke", Tick: 10, DetonationTick: 10, FadeTick: 100, SmokeEndSource: "estimate"}
	for _, id := range []int{1, 2, 0, 3} {
		r.addSmoke(id, n)
	}
	r.expireSmoke(1, 9)
	r.expireSmoke(1, 120)
	r.expireSmoke(1, 125)
	r.expireSmoke(2, 60)
	r.expireSmoke(0, 40)
	r.resetSmoke(130)
	r.expireSmoke(3, 140)
	for i, want := range []int{120, 60, 100, 100} {
		if r.nades[i].FadeTick != want {
			t.Fatalf("%d: %+v", i, r.nades[i])
		}
	}
	n.DetonationTick = 140
	n.FadeTick = 230
	r.addSmoke(1, n)
	r.resetSmoke(175)
	r.expireSmoke(1, 200)
	if r.nades[4].FadeTick != 175 || r.nades[4].SmokeEndSource != "round_reset" {
		t.Fatal(r.nades[4])
	}
}
