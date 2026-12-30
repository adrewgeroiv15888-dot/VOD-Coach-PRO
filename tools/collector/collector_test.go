package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/binary"
	"encoding/json"
	"fmt"
	"hash/crc32"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

const fx = "sounds/weapons/awp/awp_01.vsnd_c"
const part = "pak01_085.vpk"

func fixture(version uint32, external bool, folder string) []byte {
	var tree bytes.Buffer
	tree.WriteString("vsnd_c\x00" + folder + "\x00awp_01\x00")
	id := uint16(32767)
	tail := "!cd"
	if external {
		id = 85
		tail = ""
	}
	for _, v := range []any{crc32.ChecksumIEEE([]byte("abcd")), uint16(2), id, uint32(1), uint32(2), uint16(65535)} {
		if e := binary.Write(&tree, le, v); e != nil {
			panic(e)
		}
	}
	tree.WriteString("ab\x00\x00\x00")
	var b bytes.Buffer
	for _, v := range []uint32{0x55aa1234, version, uint32(tree.Len())} {
		binary.Write(&b, le, v)
	}
	if version == 2 {
		binary.Write(&b, le, uint32(len(tail)))
		b.Write(make([]byte, 12))
	}
	b.Write(tree.Bytes())
	b.WriteString(tail)
	return b.Bytes()
}
func put(t *testing.T, d, n string, b []byte) {
	t.Helper()
	if e := os.WriteFile(filepath.Join(d, n), b, 0600); e != nil {
		t.Fatal(e)
	}
}
func root(t *testing.T, p string) *os.Root {
	t.Helper()
	r, e := openDir(p)
	if e != nil {
		t.Fatal(e)
	}
	t.Cleanup(func() { r.Close() })
	return r
}
func TestVersions(t *testing.T) {
	for _, ver := range []uint32{1, 2} {
		for _, ext := range []bool{false, true} {
			d := t.TempDir()
			r := root(t, d)
			b := fixture(ver, ext, "sounds/weapons/awp")
			put(t, d, pak, b)
			x, _, e := readIndex(r, pak)
			if e != nil {
				t.Fatal(e)
			}
			v := x[fx]
			if ext {
				if _, e := v.read(r, pak); !os.IsNotExist(e) {
					t.Fatal("missing part")
				}
				for _, bad := range []string{"!c", "!ce"} {
					put(t, d, part, []byte(bad))
					if _, e := v.read(r, pak); e == nil {
						t.Fatal("bad range/CRC")
					}
				}
				put(t, d, part, []byte("!cd"))
			}
			data, e := v.read(r, pak)
			if e != nil || string(data) != "abcd" {
				t.Fatal(e)
			}
			for k := 0; k < len(b); k++ {
				if _, e := parse(bytes.NewReader(b[:k]), int64(k)); e == nil {
					t.Fatal("truncation", k)
				}
			}
		}
	}
}
func TestUnsafe(t *testing.T) {
	for _, dir := range []string{"../bad", "/outside", "a//b", "a:b", "CON", "foo./bar", "foo\\bar"} {
		b := fixture(2, true, dir)
		if _, e := parse(bytes.NewReader(b), int64(len(b))); e == nil {
			t.Fatal(dir)
		}
	}
	d := t.TempDir()
	r := root(t, d)
	target := t.TempDir()
	n := filepath.Join(d, "link")
	if runtime.GOOS == "windows" {
		if out, e := exec.Command("cmd", "/c", "mklink", "/J", n, target).CombinedOutput(); e != nil {
			t.Fatal(e, string(out))
		}
	} else if e := os.Symlink(target, n); e != nil {
		t.Fatal(e)
	}
	if save(r, "link/new", []byte("test")) == nil {
		t.Fatal("junction write")
	}
	if _, e := openDir(n); e == nil {
		t.Fatal("junction read")
	}
	if _, e := os.Stat(filepath.Join(target, "new")); !os.IsNotExist(e) {
		t.Fatal("escape")
	}
}
func TestPlan(t *testing.T) {
	d, o := t.TempDir(), t.TempDir()
	src, dst := root(t, d), root(t, o)
	put(t, d, pak, fixture(2, true, "sounds/weapons/awp"))
	plan := func() *report {
		r, e := inventory(src, dst)
		if e != nil {
			t.Fatal(e)
		}
		return r
	}
	if plan().PlannedBytes != 0 {
		t.Fatal("absent part")
	}
	put(t, d, part, []byte("!cd"))
	r := plan()
	if r.PlannedBytes != 4 {
		t.Fatal(r.Counts)
	}
	if a, _ := os.ReadDir(o); len(a) != 0 {
		t.Fatal("plan wrote files")
	}
	put(t, d, pak, fixture(1, true, "sounds/weapons/awp"))
	if r.collect(src, dst) == nil {
		t.Fatal("revision changed")
	}
	r = plan()
	if r.collect(src, dst) != nil || r.Counts["completed"] != 1 || plan().Counts["reused"] != 1 {
		t.Fatal("resume")
	}
	n := r.folder() + "/" + fx
	put(t, o, n, []byte("bad!"))
	if plan().Counts["errors"] != 1 || save(dst, n, []byte("new!")) == nil {
		t.Fatal("conflict")
	}
	if b, _ := dst.ReadFile(n); string(b) != "bad!" {
		t.Fatal("overwrite")
	}
	for _, folder := range []string{"sounds/music", "sounds/voice", "sounds/weapons/awp/other"} {
		put(t, d, pak, fixture(2, true, folder))
		if plan().PlannedBytes != 0 {
			t.Fatal(folder)
		}
	}
}
func TestReferences(t *testing.T) {
	b := make([]byte, 100)
	copy(b[16:], "RERL")
	copy(b[52:], "materials/a.vtex")
	for i, v := range map[int]uint32{8: 8, 12: 1, 20: 8, 24: 72, 28: 8, 32: 1, 44: 8} {
		le.PutUint32(b[i:], v)
	}
	names, e := refs(b)
	if e != nil || len(names) != 1 || names[0] != "materials/a.vtex_c" || !visual(names[0]) || visual(fx) {
		t.Fatal(names, e)
	}
	le.PutUint32(b[44:], 9999)
	if _, e := refs(b); e == nil {
		t.Fatal("offset")
	}
}
func TestCLI(t *testing.T) {
	exe := os.Getenv("COLLECTOR_EXE")
	if exe == "" {
		if os.Getenv("CI") == "true" {
			t.Fatal("missing test executable")
		}
		t.Skip("build CLI first and set COLLECTOR_EXE")
	}
	d, o := t.TempDir(), t.TempDir()
	b, e := os.ReadFile(exe)
	if e != nil {
		t.Fatal(e)
	}
	n := filepath.Join(o, "Aqviro.exe")
	if e = os.WriteFile(n, b, 0700); e != nil {
		t.Fatal(e)
	}
	put(t, d, pak, fixture(2, true, "sounds/weapons/awp"))
	put(t, d, part, []byte("!cd"))
	// An unsupported revision must exit before the ordinary inventory or report.
	cmd := exec.Command(n)
	cmd.Env = append(os.Environ(), "ProgramFiles(x86)="+d, "ProgramFiles="+d)
	cmd.Stdin = strings.NewReader("3\n" + d + "\n1\n")
	output, err := cmd.CombinedOutput()
	if err == nil || !strings.Contains(string(output), "индекс CS2 не совпал") {
		t.Fatal(err, string(output))
	}
	if files, err := os.ReadDir(o); err != nil || len(files) != 1 {
		t.Fatal(files, err)
	}
	for j, answer := range []string{"", "2", "1", "1"} {
		cmd := exec.Command(n)
		cmd.Stdin = strings.NewReader(d + "\n" + answer + "\n\n")
		output, e := cmd.CombinedOutput()
		if e != nil {
			t.Fatal(e, string(output))
		}
		files, _ := filepath.Glob(filepath.Join(o, "Aqviro-3D", "*", "report-*.json"))
		if len(files) != j {
			t.Fatal(len(files), string(output))
		}
		if j == 0 {
			continue
		}
		data, e := os.ReadFile(files[j-1])
		var r report
		if e != nil || json.Unmarshal(data, &r) != nil || r.Counts[[]string{"", "planned", "completed", "reused"}[j]] != 1 {
			t.Fatal(string(output))
		}
		if j > 1 {
			a, e := os.ReadFile(filepath.Join(o, r.folder(), fx))
			if e != nil || string(a) != "abcd" {
				t.Fatal(e)
			}
		}
	}
}

func TestArchivedVolumesRequireSameRevisionAndBounds(t *testing.T) {
	for part, size := range map[uint16]int64{3: 118745676, 366: 102404699, 502: 103323780, 545: 99637610} {
		v := entry{Part: part, off: size - 8, stamp: stamp{Size: 8}}
		if !archived(reference, v) || archived("other", v) {
			t.Fatal("revision", part)
		}
		v.off++
		if archived(reference, v) {
			t.Fatal("bounds", part)
		}
		v.off = 0
		v.pre = []byte{1}
		if archived(reference, v) {
			t.Fatal("preload", part)
		}
	}
	for _, part := range []uint16{80, 85, 151, 161, 188, 244, 246, 257, 368, 32767} {
		if archived(reference, entry{Part: part, stamp: stamp{Size: 1}}) {
			t.Fatal("unrelated part", part)
		}
	}
}

func TestIsolatedEventTable(t *testing.T) {
	d, o := t.TempDir(), t.TempDir()
	src, dst := root(t, d), root(t, o)
	data := make([]byte, 64)
	le.PutUint32(data, 64)
	le.PutUint16(data[4:], 12)
	expected := stamp{crc32.ChecksumIEEE(data), 64}
	var tree, idx bytes.Buffer
	tree.WriteString("vsndevts_c\x00soundevents\x00game_sounds_weapons\x00")
	for _, v := range []any{expected.CRC, uint16(0), uint16(262), uint32(3), uint32(64), uint16(65535)} {
		if err := binary.Write(&tree, le, v); err != nil {
			t.Fatal(err)
		}
	}
	tree.WriteString("\x00\x00\x00")
	for _, v := range []uint32{0x55aa1234, 2, uint32(tree.Len()), 0, 0, 0, 0} {
		binary.Write(&idx, le, v)
	}
	idx.Write(tree.Bytes())
	put(t, d, pak, idx.Bytes())
	hash := fmt.Sprintf("%x", sha256.Sum256(idx.Bytes()))
	export := func() error { return eventTable(src, dst, hash, expected, 3) }
	if export() == nil {
		t.Fatal("missing part")
	}
	vol := "pak01_262.vpk"
	put(t, d, vol, data)
	if export() == nil {
		t.Fatal("truncated record")
	}
	chunk := append([]byte("abc"), data...)
	chunk[9]++
	put(t, d, vol, chunk)
	if export() == nil {
		t.Fatal("bad CRC")
	}
	chunk[9]--
	put(t, d, vol, append(chunk, []byte("other records")...))
	if eventTable(src, dst, hash, expected, 4) == nil || eventTable(src, dst, reference, expected, 3) == nil {
		t.Fatal("wrong offset or revision")
	}
	if files, err := os.ReadDir(o); err != nil || len(files) != 0 {
		t.Fatal(files, err)
	}
	if err := export(); err != nil {
		t.Fatal(err)
	}
	if export() == nil {
		t.Fatal("overwrite")
	}
	out, err := dst.ReadFile(eventOutput)
	if err != nil || !bytes.Equal(data, out) {
		t.Fatal(err, len(out))
	}
}
