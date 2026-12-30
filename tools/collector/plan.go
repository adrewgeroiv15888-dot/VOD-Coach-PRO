package main

import (
	"compress/gzip"
	"crypto/sha256"
	"encoding/base64"
	"fmt"
	"hash/crc32"
	"io"
	"os"
	"path"
	"regexp"
	"sort"
	"strings"
)

const pak = "pak01_dir.vpk"
const budget = 2 << 30

type item struct {
	Path, Category, Status, Reason, Source, SHA256 string
	stamp
	PreviousMatch bool
	pack          string
	v             entry
}
type report struct {
	IndexSHA256  string
	SameIndex    bool
	Maps         map[string]string
	Items        []*item
	Unknown      []string
	PlannedBytes int64
	Counts       map[string]int
}

func keys[T any](m map[string]T) []string {
	a := make([]string, 0, len(m))
	for k := range m {
		a = append(a, k)
	}
	sort.Strings(a)
	return a
}
func known(h string, names []string) map[string]bool {
	set := map[string]bool{}
	if h != reference || len(names) != 145331 {
		return set
	}
	z, e := gzip.NewReader(base64.NewDecoder(base64.StdEncoding, strings.NewReader(profile)))
	if e != nil {
		panic(e)
	}
	b, e := io.ReadAll(z)
	if e != nil || len(b) != (len(names)+7)/8 {
		panic(invalid)
	}
	for j, n := range names {
		if b[j/8]&(1<<(j%8)) != 0 {
			set[n] = true
		}
	}
	return set
}
func visual(n string) bool {
	switch path.Ext(n) {
	case ".vmdl_c", ".vtex_c", ".vmat_c", ".vnmclip_c", ".vnmgraph_c", ".vnmskel_c", ".vcompmat_c", ".vmesh_c", ".vanim_c", ".vagrp_c", ".vskel_c", ".vphys_c", ".vsurf_c", ".vmap_c", ".vwrld_c", ".vwnod_c", ".vseq_c":
		return true
	}
	return false
}
func category(n string) string {
	switch path.Ext(n) {
	case ".vtex_c", ".vmat_c", ".vcompmat_c":
		return "material"
	case ".vphys_c", ".vmap_c", ".vwrld_c", ".vwnod_c":
		return "map"
	}
	if strings.HasPrefix(n, "agents/") {
		return "CT/T"
	}
	if strings.HasPrefix(n, "weapons/") {
		return "weapon"
	}
	if strings.Contains(n, "viewmodel") {
		return "POV"
	}
	return "rig/model"
}
func (r *report) folder() string { return "Aqviro-3D/" + r.IndexSHA256 }
func (r *report) count() {
	r.Counts = map[string]int{}
	for _, a := range r.Items {
		r.Counts[a.Status]++
	}
}
func (a *item) fail(e error) {
	a.Status = "errors"
	a.Reason = "read/bounds/path"
	if os.IsNotExist(e) {
		a.Status = "missing"
		a.Reason = "part"
	} else if e.Error() == "CRC" {
		a.Reason = "CRC"
	}
}
func (a *item) existing(dst *os.Root, n string) bool {
	s, e := inspect(dst, n)
	if os.IsNotExist(e) {
		return false
	}
	a.Status = "errors"
	a.Reason = "output conflict"
	if e != nil || !s.Mode().IsRegular() || s.Size() != a.Size {
		return true
	}
	f, e := regular(dst, n)
	if e != nil {
		return true
	}
	defer f.Close()
	h, c := sha256.New(), crc32.NewIEEE()
	if l, e := io.Copy(io.MultiWriter(h, c), io.LimitReader(f, a.Size+1)); e == nil && l == a.Size && c.Sum32() == a.CRC {
		a.SHA256 = fmt.Sprintf("%x", h.Sum(nil))
		a.Status = "reused"
		a.Reason = ""
	}
	return true
}

// The earlier archive paired four volumes with the reference directory.
// A volume number alone has no meaning after a Steam update. Only use this
// metadata to suppress copies. Continue validating and following RERL.
func archived(h string, v entry) bool {
	if h != reference || len(v.pre) != 0 || v.Size <= 0 || v.off < 0 {
		return false
	}
	length := map[uint16]int64{3: 118745676, 366: 102404699, 502: 103323780, 545: 99637610}[v.Part]
	return v.Size <= length && v.off <= length-v.Size
}

func inventory(src, dst *os.Root) (*report, error) {
	x, h, e := readIndex(src, pak)
	if e != nil {
		return nil, e
	}
	names := keys(x)
	old := known(h, names)
	r := &report{IndexSHA256: h, SameIndex: h == reference, Maps: map[string]string{}, Unknown: []string{"root motion/ragdoll contact", "step surface", "core/shaders, indirect and non-RERL dependencies", "AUG primary model", "map compatibility across revisions"}}
	var scanned int64
	// Scan only requested visual references. Never follow RERL into a sound, script or arbitrary path.
	pending := keys(roots)
	for _, level := range keys(maps) {
		pack := "maps/" + level + ".vpk"
		m, sum, e := readIndex(src, pack)
		if e != nil {
			r.Items = append(r.Items, &item{Path: pack, Category: "map", Status: "missing", Reason: "index missing/invalid"})
			continue
		}
		r.Maps[level] = sum
		same := sum == maps[level]
		state := "known"
		if !same {
			state = "unknown"
		}
		r.Items = append(r.Items, &item{Path: pack, Category: "map", Status: state, SHA256: sum, Reason: "inventory only"})
		physics := false
		for _, n := range keys(m) {
			if !visual(n) {
				continue
			}
			v := m[n]
			if strings.HasSuffix(n, "/world_physics.vmdl_c") || path.Ext(n) == ".vphys_c" {
				physics = true
				if n == "maps/"+level+"/world_physics.vmdl_c" && !same && level == "de_mirage" && v.Part == 32767 && v.stamp != (stamp{0xef7bc265, 1732520}) {
					// Keep revised PHYS separate from the old scene. Only this exact model has a reference stamp.
					r.Items = append(r.Items, &item{Path: "map-revisions/" + sum + "/" + n, Category: "physics", Source: pack, stamp: v.stamp, v: v, pack: pack})
				} else if same || (n == "maps/de_mirage/world_physics.vmdl_c" && v.stamp == (stamp{0xef7bc265, 1732520})) {
					r.Items = append(r.Items, &item{Path: level + "/" + n, Category: "physics", Status: "known", Source: pack, stamp: v.stamp})
				} else {
					r.Items = append(r.Items, &item{Path: level + "/" + n, Category: "physics", Status: "unknown", Reason: "changed map", Source: pack, stamp: v.stamp})
				}
			}
			if !same || path.Ext(n) == ".vtex_c" {
				continue
			}
			scanned += v.Size
			if scanned > 4<<30 || len(pending) > 500000 {
				return nil, invalid
			}
			b, err := v.read(src, pack)
			if err != nil {
				r.Unknown = append(r.Unknown, level+"/"+n+" read")
				continue
			}
			deps, err := refs(b)
			if err != nil {
				r.Unknown = append(r.Unknown, level+"/"+n+" RERL")
				continue
			}
			for _, d := range deps {
				if _, embedded := m[d]; !embedded && visual(d) {
					pending = append(pending, d)
				}
			}
		}
		if !physics {
			r.Unknown = append(r.Unknown, level+" PHYS")
		}
	}
	// Metadata only. Do not widen the playback/collection allowlist on an alias guess.
	for _, n := range []string{"sounds/weapons/glock18/glock_01.vsnd_c", "sounds/weapons/galilar/galil_01.vsnd_c", "sounds/weapons/smokegrenade/smoke_emit.vsnd_c", "sounds/weapons/hegrenade/hegrenade_detonate_02.vsnd_c", "sounds/weapons/m4a1/m4a1_silencer_01.vsnd_c"} {
		if v, ok := x[n]; ok {
			r.Items = append(r.Items, &item{Path: n, Category: "candidate", Status: "unknown", Reason: "inventory only", Source: v.file(pak), stamp: v.stamp})
		}
	}
	for _, k := range keys(effects) {
		re := regexp.MustCompile(effects[k])
		found := ""
		for _, n := range names {
			if strings.HasPrefix(n, "sounds/") && re.MatchString(n) && x[n].Size > 0 && x[n].Size <= 4<<20 {
				found = n
				break
			}
		}
		if found == "" {
			r.Items = append(r.Items, &item{Category: "FX/" + k, Status: "missing", Reason: "no allowed variant"})
			continue
		}
		v := x[found]
		r.Items = append(r.Items, &item{Path: found, Category: "FX/" + k, Source: v.file(pak), pack: pak, stamp: v.stamp, v: v})
	}
	seen := map[string]bool{}
	for j := 0; j < len(pending); j++ {
		if len(pending) > 1000000 || len(seen) > 50000 {
			return nil, invalid
		}
		n := pending[j]
		if seen[n] {
			continue
		}
		seen[n] = true
		v, ok := x[n]
		a := &item{Path: n, Category: category(n), stamp: v.stamp, v: v, pack: pak}
		r.Items = append(r.Items, a)
		if !ok {
			a.Status = "missing"
			a.Reason = "index"
			continue
		}
		a.Source = v.file(pak)
		prior, root := roots[n]
		if old[n] || root && prior == v.stamp {
			a.PreviousMatch = true
			a.Status = "known"
		} else if archived(h, v) {
			a.PreviousMatch = true
			a.Status = "archived"
			a.Reason = "reference volume (metadata)"
		} else if !r.SameIndex && !root {
			a.Status = "unknown"
			a.Reason = "changed index, dependency not compared"
			continue
		}
		if path.Ext(n) == ".vtex_c" {
			continue
		}
		scanned += v.Size
		if scanned > 4<<30 {
			return nil, invalid
		}
		b, err := v.read(src, pak)
		if err != nil {
			a.fail(err)
			continue
		}
		deps, err := refs(b)
		if err != nil {
			r.Unknown = append(r.Unknown, n+" RERL")
			continue
		}
		for _, d := range deps {
			if visual(d) {
				pending = append(pending, d)
			}
		}
	}
	for _, a := range r.Items {
		if a.Status != "" {
			continue
		}
		if a.Size <= 0 || a.Size > 64<<20 {
			a.Status = "errors"
			a.Reason = "size"
			continue
		}
		s, err := inspect(src, a.Source)
		if err != nil {
			a.fail(err)
			continue
		}
		if !s.Mode().IsRegular() || a.Size > int64(len(a.v.pre)) && a.v.off+a.Size-int64(len(a.v.pre)) > s.Size() {
			a.fail(invalid)
			continue
		}
		if a.existing(dst, r.folder()+"/"+a.Path) {
			continue
		}
		a.Status = "planned"
		r.PlannedBytes += a.Size
	}
	r.count()
	return r, nil
}

// Exclusive writes. No game or existing output file is opened for writing.
func save(dst *os.Root, n string, b []byte) error {
	if !safe(n) {
		return invalid
	}
	dir := path.Dir(n)
	if _, e := inspect(dst, dir); e != nil && !os.IsNotExist(e) {
		return e
	}
	if e := dst.MkdirAll(dir, 0700); e != nil {
		return e
	}
	if _, e := inspect(dst, dir); e != nil {
		return e
	}
	f, e := dst.OpenFile(n, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if e != nil {
		return e
	}
	_, e = f.Write(b)
	closeErr := f.Close()
	if e == nil {
		e = closeErr
	}
	if e != nil {
		dst.Remove(n)
	}
	return e
}
func (r *report) collect(src, dst *os.Root) error {
	if r.PlannedBytes > budget || free(dst.Name()) < uint64(r.PlannedBytes)+(256<<20) {
		return invalid
	}
	f, e := regular(src, pak)
	if e != nil {
		return e
	}
	h, e := digest(f)
	f.Close()
	if e != nil || h != r.IndexSHA256 {
		return invalid
	}
	for _, a := range r.Items {
		if a.Status != "planned" {
			continue
		}
		if a.pack != pak {
			_, hash, err := readIndex(src, a.pack)
			if err != nil || !strings.HasPrefix(a.Path, "map-revisions/"+hash+"/") {
				a.fail(invalid)
				continue
			}
		}
		b, err := a.v.read(src, a.pack)
		if err != nil {
			a.fail(err)
			continue
		}
		if err = save(dst, r.folder()+"/"+a.Path, b); err != nil {
			a.Status = "errors"
			a.Reason = "write/conflict"
			continue
		}
		a.SHA256 = fmt.Sprintf("%x", sha256.Sum256(b))
		a.Status = "completed"
	}
	r.count()
	return nil
}
