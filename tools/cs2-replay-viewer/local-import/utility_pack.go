package main

import (
	"bytes"
	"compress/gzip"
	"encoding/json"
	"math"
)

// Compress only a previously accepted event list. Gzip protects the exact
// Go JSON decimals (including float32 coordinates) with CRC32 and ISIZE.
func packUtility(u *utilityReport) []byte {
	if u == nil || len(u.Events) == 0 || len(u.Events) > 4096 {
		return nil
	}
	type key struct {
		event      utilityEvent
		xyz        [3]float32
		positioned bool
	}
	seen := make(map[key]bool)
	for _, e := range u.Events {
		switch e.Kind {
		case "smoke", "hegrenade", "molotov", "incendiary", "flashbang", "decoy", "unknown", "HE Grenade", "Molotov", "Incendiary Grenade", "blind":
		default:
			return nil
		}
		k := key{event: e}
		if e.XYZ != nil {
			for _, v := range *e.XYZ {
				if v == 0 && math.Signbit(float64(v)) {
					return nil
				}
			}
			// Compare values, not pointer addresses.
			k.xyz, k.positioned, k.event.XYZ = *e.XYZ, true, nil
		}
		if seen[k] {
			return nil
		}
		seen[k] = true
	}
	raw, err := json.Marshal(u.Events)
	if err != nil || len(raw) > 128<<10 {
		return nil
	}
	var buf bytes.Buffer
	z := gzip.NewWriter(&buf)
	if _, err = z.Write(raw); err != nil || z.Close() != nil {
		return nil
	}
	return buf.Bytes()
}

// Start with the exact winning legacy selection, including late additions.
// Never let a newly affordable layer compete with already accepted fields.
func restoreLayers(meta []byte, full report) []byte {
	var fields map[string]json.RawMessage
	if full.Utility == nil || json.Unmarshal(meta, &fields) != nil || fields["Utility"] == nil {
		return meta
	}
	packed := packUtility(full.Utility)
	if packed == nil {
		return meta
	}
	body, err := json.Marshal(struct {
		EventsGzipV1 []byte
		Totals       map[byte]utilityTotals
	}{packed, full.Utility.Totals})
	if err != nil || len(body) >= len(fields["Utility"]) {
		return meta
	}
	space := (128 << 10) - len(meta) + len(fields["Utility"]) - len(body)
	fields["Utility"] = body
	added := false
	add := func(key string, v any) {
		if fields[key] != nil {
			return
		}
		b, e := json.Marshal(v)
		cost := len(key) + 4 + len(b)
		if e == nil && cost <= space && !bytes.Equal(b, []byte("null")) {
			fields[key] = b
			space -= cost
			added = true
		}
	}
	add("Facts", full.Facts)
	add("Sources", full.Sources)
	if fields["StepsV2"] == nil && fields["StepsV3"] == nil {
		if delta := deltaSteps(full.StepsV2); delta != nil {
			add("StepsV3", delta)
		} else {
			add("StepsV2", full.StepsV2)
		}
	}
	add("SmokeV1", full.SmokeV1)
	add("FireV1", full.FireV1)
	if added {
		if out, e := json.Marshal(fields); e == nil && len(out) <= 128<<10 {
			return out
		}
	}
	return meta
}
