package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestWorldData(t *testing.T) {
	const tex = "maps/private_light.vtex_c"
	const stdout = `private-path
m_worldLightingInfo =
{
 m_lightMaps =
 [
 resource:"maps/private_light.vtex",
 resource:"maps/external.vtex",
 ]
 m_private = "private-payload"
}
`
	for _, level := range []string{"de_mirage", "de_other"} {
		files := testLevel(level)
		world := "maps/" + level + "/world.vwrld_c"
		files[world] = testResource("", resourceRef{0xf123456789abcdef, tex})
		files[tex] = testResource("")
		d := t.TempDir()
		src, e := os.OpenRoot(d)
		if e != nil {
			t.Fatal(e)
		}
		defer src.Close()
		file := level + ".vpk"
		put := func(b []byte) string {
			if e := src.WriteFile(file, b, 0600); e != nil {
				t.Fatal(e)
			}
			return fmt.Sprintf("%x", sha256.Sum256(b))
		}
		v := mapVPK(files)
		hash := put(v)
		calls := 0
		dump := func(b []byte) ([]byte, error) {
			calls++
			if !bytes.Equal(b, files[world]) {
				t.Fatal("wrong member")
			}
			return []byte(stdout), nil
		}
		r, e := worldData(src, file, hash, dump)
		if e != nil {
			t.Fatal(e)
		}
		audit := auditMap(src, file, level, "local")
		if r.VPKSHA256 != audit.VPKSHA256 || r.Lighting != unknownLighting() || r.TextureLines != 2 || r.Unresolved != 1 || len(r.Matches) != 1 || r.FieldLines["m_lightMaps"] != 1 {
			t.Fatal(r)
		}
		found := false
		for _, link := range audit.References {
			if link == r.Matches[0] && link.RERL64 == "f123456789abcdef" {
				found = true
			}
		}
		data, _ := json.Marshal(r)
		if !found || bytes.Contains(data, []byte("private")) || bytes.Contains(data, []byte(level)) {
			t.Fatal("ordinal or privacy")
		}
		if _, e = worldData(src, file, strings.Repeat("0", 64), dump); e == nil {
			t.Fatal("revision")
		}
		v[bytes.Index(v, files[world])+len(files[world])-1] ^= 1
		if _, e = worldData(src, file, put(v), dump); e == nil {
			t.Fatal("crc")
		}
		files["maps/second.vwrld_c"] = testResource("")
		if _, e = worldData(src, file, put(mapVPK(files)), dump); e == nil || calls != 1 {
			t.Fatal("world ambiguity or unexpected invocation")
		}
	}
}

func TestWorldLimitsAndConflict(t *testing.T) {
	var w limitedOutput
	if _, e := w.Write(make([]byte, 1<<20)); e != nil {
		t.Fatal(e)
	}
	if _, e := w.Write([]byte{1}); e == nil {
		t.Fatal("unbounded")
	}
	var r worldReport
	for _, s := range []string{"", "m_untrusted = 1", "m_lightMaps = []\x00", strings.Repeat(" ", 1<<20) + "m_lightMaps = []"} {
		if r.census([]byte(s), nil, nil) == nil {
			t.Fatal("invalid output")
		}
	}
	refs := []resourceRef{{1, "a.vtex_c"}, {1, "b.vtex_c"}}
	if e := r.census([]byte("m_worldNodes = []\nresource:\"a.vtex\""), refs, map[string]int{"a.vtex_c": 2}); e != nil || r.Unresolved != 1 || len(r.Matches) != 0 {
		t.Fatal("conflict")
	}
	d := t.TempDir()
	if _, e := dumpWorld(d, "", nil); e == nil {
		t.Fatal("missing tool")
	}
}

// A subprocess checks the real CLI boundary without shipping or invoking VRF.
func TestMain(m *testing.M) {
	if os.Getenv("AQ_WORLD_STUB") == "1" && filepath.Base(os.Args[0]) == "Source2Viewer-CLI.exe" {
		a := os.Args
		if len(a) != 5 || a[1] != "-i" || a[3] != "--block" || a[4] != "DATA" || filepath.Base(a[2]) != "world.vwrld_c" {
			os.Exit(2)
		}
		b, e := os.ReadFile(a[2])
		if e != nil || !bytes.Equal(b, testResource("")) {
			os.Exit(3)
		}
		fmt.Println("m_worldNodes = []")
		os.Exit(0)
	}
	os.Exit(m.Run())
}

func TestWorldCommand(t *testing.T) {
	d := t.TempDir()
	self, e := os.Executable()
	if e != nil {
		t.Fatal(e)
	}
	stub, e := os.ReadFile(self)
	if e != nil {
		t.Fatal(e)
	}
	if e = os.WriteFile(filepath.Join(d, "Source2Viewer-CLI.exe"), stub, 0700); e != nil {
		t.Fatal(e)
	}
	t.Setenv("AQ_WORLD_STUB", "1")
	for _, v := range []string{"TMP", "TEMP", "TMPDIR"} {
		t.Setenv(v, d)
	}
	if _, e = dumpWorld(d, strings.Repeat("0", 64), testResource("")); e == nil {
		t.Fatal("tool pin")
	}
	out, e := dumpWorld(d, fmt.Sprintf("%x", sha256.Sum256(stub)), testResource(""))
	if e != nil || strings.TrimSpace(string(out)) != "m_worldNodes = []" {
		t.Fatal("command failed", e)
	}
	if files, e := os.ReadDir(d); e != nil || len(files) != 1 {
		t.Fatal("staging residue")
	}
}

func TestDesktopScan(t *testing.T) {
	dir := t.TempDir()
	src, err := os.OpenRoot(dir)
	if err != nil {
		t.Fatal(err)
	}
	defer src.Close()
	for _, level := range []string{"de_mirage", "de_private"} {
		name := level + ".vpk"
		b := mapVPK(testLevel(level))
		if err := src.WriteFile(name, b, 0600); err != nil {
			t.Fatal(err)
		}
		s, err := scanDesktop(src, name, func([]byte) ([]byte, error) { return []byte("m_worldLightingInfo =\nm_private = secret\n"), nil })
		if err != nil || s.Revision != fmt.Sprintf("%x", sha256.Sum256(b)) || s.PhysBlocks < 1 || s.NodeData != 1 || s.EntityData != 1 || s.Fields["m_worldLightingInfo"] != 1 || s.WorldStatus != "observed_lines" {
			t.Fatal(s, err)
		}
		data, _ := json.Marshal(s)
		if bytes.Contains(data, []byte("private")) || bytes.Contains(data, []byte("secret")) {
			t.Fatal("leak")
		}
		s, err = scanDesktop(src, name, func([]byte) ([]byte, error) { return []byte("secret"), nil })
		if err != nil || s.WorldStatus != "unrecognized_output" || s.Fields != nil {
			t.Fatal(s, err)
		}
		s, err = scanDesktop(src, name, func([]byte) ([]byte, error) { return nil, invalid })
		if err != nil || s.WorldStatus != "tool_failed" || s.Headers == 0 {
			t.Fatal(s, err)
		}
	}
}
