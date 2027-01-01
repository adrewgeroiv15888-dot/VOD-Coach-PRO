package main

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"hash/crc32"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"time"
	"unicode/utf8"
)

// Explicit maintainer probe, independent of the no-process mode 4.
// Only the bounded world member is passed to VRF, never the VPK or a game path.
type worldReport struct {
	Schema, VPKSHA256, MemberSHA256, ToolSHA256 string
	WorldOrdinal                                int
	DataBytes                                   int
	FieldLines                                  map[string]int
	TextureLines, Unresolved                    int
	Matches                                     []resourceEdge
	Lighting                                    lightingEvidence
}

var fieldLine = regexp.MustCompile(`^(m_[A-Za-z0-9_]+)\s*=`)
var textureLine = regexp.MustCompile(`^resource:"([^"]+\.vtex)",?$`)

// Census of VRF text lines, not a KV3 parser. Never infer array membership,
// atlas role or UV mappings from ordering, indentation or resource names.
func (r *worldReport) census(out []byte, refs []resourceRef, ids map[string]int) error {
	if len(out) > 1<<20 || !utf8.Valid(out) || bytes.ContainsAny(out, "\x00\uFFFD") {
		return invalid
	}
	r.FieldLines = map[string]int{}
	unique := map[string]resourceRef{}
	count := map[uint64]int{}
	for _, v := range refs {
		unique[v.name] = v
		count[v.id]++
	}
	for _, line := range strings.Split(string(out), "\n") {
		line = strings.TrimSpace(line)
		if m := fieldLine.FindStringSubmatch(line); m != nil {
			switch m[1] {
			case "m_worldLightingInfo", "m_lightMaps", "m_nLightmapVersionNumber", "m_nLightmapGameVersionNumber", "m_vLightmapUvScale", "m_worldNodes", "m_entityLumps":
				r.FieldLines[m[1]]++
			}
		}
		m := textureLine.FindStringSubmatch(line)
		if m == nil {
			continue
		}
		r.TextureLines++
		if r.TextureLines > maxLinks {
			return invalid
		}
		key := strings.ToLower(m[1]) + "_c"
		v, ok := unique[key]
		if !ok || v.id == 0 || count[v.id] != 1 || ids[key] == 0 {
			r.Unresolved++
			continue
		}
		r.Matches = append(r.Matches, resourceEdge{From: r.WorldOrdinal, Kind: "texture", RERL64: fmt.Sprintf("%016x", v.id), To: ids[key]})
	}
	if len(r.FieldLines) == 0 {
		return fmt.Errorf("VRF DATA: формат вывода не распознан")
	}
	return nil
}

func worldData(src *os.Root, file, expected string, dump func([]byte) ([]byte, error)) (*worldReport, error) {
	if !levelFile.MatchString(file) || volumeSuffix.MatchString(strings.TrimSuffix(file, ".vpk")) {
		return nil, invalid
	}
	f, e := regular(src, file)
	if e != nil {
		return nil, invalid
	}
	defer f.Close()
	st, e := f.Stat()
	if e != nil || st.Size() > 2<<30 {
		return nil, invalid
	}
	x, e := parse(f, st.Size())
	level := strings.TrimSuffix(file, ".vpk")
	if _, ok := x["maps/"+level+".vmap_c"]; e != nil || !ok {
		return nil, invalid
	}
	ids := map[string]int{}
	world := ""
	for _, name := range keys(x) {
		kind := resourceKind(name, level)
		if kind == "" {
			continue
		}
		ids[name] = len(ids) + 1
		if kind == "world" {
			if world != "" {
				return nil, fmt.Errorf("несколько миров")
			}
			world = name
		}
	}
	v := x[world]
	if world == "" || v.Size < 16 || v.Size > 1<<20 || v.Part != 32767 {
		return nil, fmt.Errorf("нет отдельного локального мира до 1 МиБ")
	}
	b := make([]byte, v.Size)
	n := copy(b, v.pre)
	if n < len(b) {
		if _, e = f.ReadAt(b[n:], v.off); e != nil {
			return nil, invalid
		}
	}
	h := resourceHeader{Kind: "world"}
	refs, e := describeResource(b, &h)
	if e != nil || h.DataBytes == 0 || len(refs) > maxLinks || crc32.ChecksumIEEE(b) != v.CRC {
		return nil, invalid
	}
	seen := map[string]bool{}
	for _, ref := range refs {
		if seen[ref.name] {
			return nil, fmt.Errorf("повтор ссылки мира")
		}
		seen[ref.name] = true
	}
	hash, e := digest(f)
	if e != nil || hash != expected {
		return nil, fmt.Errorf("ревизия VPK не совпала")
	}
	end, e := inspect(src, file)
	if e != nil || !os.SameFile(st, end) || st.Size() != end.Size() || !st.ModTime().Equal(end.ModTime()) {
		return nil, invalid
	}
	r := &worldReport{Schema: "aqviro.world-lines.v1", VPKSHA256: hash, MemberSHA256: fmt.Sprintf("%x", sha256.Sum256(b)), WorldOrdinal: ids[world], DataBytes: h.DataBytes, Lighting: unknownLighting()}
	out, e := dump(b)
	if e != nil {
		return nil, e
	}
	if e = r.census(out, refs, ids); e != nil {
		return nil, e
	}
	return r, nil
}

type limitedOutput struct{ buf bytes.Buffer }

func (w *limitedOutput) Write(p []byte) (int, error) {
	if w.buf.Len()+len(p) > 1<<20 {
		return 0, invalid
	}
	return w.buf.Write(p)
}

// The operator supplies a trusted local tool directory and independent EXE pin.
// Never search PATH, the Steam installation or the current directory for VRF.
func dumpWorld(dir, pin string, b []byte) (out []byte, err error) {
	tool, e := openDir(dir)
	if e != nil {
		return nil, invalid
	}
	defer tool.Close()
	const exe = "Source2Viewer-CLI.exe"
	f, e := regular(tool, exe)
	if e != nil {
		return nil, invalid
	}
	defer f.Close()
	st, e := f.Stat()
	if e != nil || st.Size() > 512<<20 {
		return nil, invalid
	}
	hash, e := digest(f)
	if e != nil || hash != pin {
		return nil, fmt.Errorf("SHA-256 VRF не совпал")
	}
	base := os.TempDir()
	root, e := openDir(base)
	if e != nil {
		return nil, invalid
	}
	defer root.Close()
	if free(base) < mapReserve+2<<20 {
		return nil, invalid
	}
	tmp, e := os.MkdirTemp(base, "aq-world-")
	if e != nil {
		return nil, invalid
	}
	defer func() {
		if os.RemoveAll(tmp) != nil {
			out = nil
			err = invalid
		}
	}()
	member := filepath.Join(tmp, "world.vwrld_c")
	if os.WriteFile(member, b, 0600) != nil {
		return nil, invalid
	}
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, filepath.Join(dir, exe), "-i", member, "--block", "DATA")
	cmd.Dir = tmp
	cmd.WaitDelay = time.Second
	var w limitedOutput
	cmd.Stdout = &w
	if cmd.Run() != nil {
		return nil, fmt.Errorf("VRF DATA: ошибка, таймаут или превышение лимита")
	}
	return w.buf.Bytes(), nil
}

func worldCommand(a []string) error {
	if len(a) != 4 {
		return fmt.Errorf("ожидаются путь VPK, SHA256 VPK, папка VRF, SHA256 EXE")
	}
	src, e := openDir(filepath.Dir(a[0]))
	if e != nil {
		return invalid
	}
	defer src.Close()
	r, e := worldData(src, filepath.Base(a[0]), strings.ToLower(a[1]), func(b []byte) ([]byte, error) { return dumpWorld(a[2], strings.ToLower(a[3]), b) })
	if e != nil {
		return e
	}
	r.ToolSHA256 = strings.ToLower(a[3])
	return json.NewEncoder(os.Stdout).Encode(r)
}
