package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/binary"
	"errors"
	"fmt"
	"hash/crc32"
	"io"
	"os"
	"path/filepath"
	"strings"
)

var invalid = errors.New("недопустимый формат, размер или путь")
var le = binary.LittleEndian

type stamp struct {
	CRC  uint32
	Size int64
}
type entry struct {
	stamp
	Part uint16
	off  int64
	pre  []byte
}
type index map[string]entry

func safe(n string) bool {
	if len(n) > 500 || !filepath.IsLocal(n) || strings.ContainsAny(n, "\\:*?\"<>|") {
		return false
	}
	for _, r := range n {
		if r < 32 || r == 127 {
			return false
		}
	}
	for _, s := range strings.Split(n, "/") {
		if s == "" || s == "." || s == ".." || strings.HasSuffix(s, ".") || strings.HasSuffix(s, " ") {
			return false
		}
		b, _, _ := strings.Cut(s, ".")
		switch strings.ToUpper(strings.TrimSpace(b)) {
		case "NUL", "AUX", "CON", "PRN", "COM1", "LPT1":
			return false
		}
	}
	return true
}

func parse(f io.ReaderAt, size int64) (index, error) {
	var h [28]byte
	if _, e := f.ReadAt(h[:12], 0); e != nil || le.Uint32(h[:]) != 0x55aa1234 {
		return nil, invalid
	}
	tree := int64(le.Uint32(h[8:]))
	header := int64(12)
	end := size
	switch le.Uint32(h[4:]) {
	case 1:
	case 2:
		header = 28
		if _, e := f.ReadAt(h[12:], 12); e != nil {
			return nil, invalid
		}
		end = header + tree + int64(le.Uint32(h[12:]))
		// CS2 also appends a bounded signature trailer outside these sections.
		if extra := size - end - int64(le.Uint32(h[16:])) - int64(le.Uint32(h[20:])) - int64(le.Uint32(h[24:])); extra < 0 || extra > 65536 {
			return nil, invalid
		}
	default:
		return nil, invalid
	}
	base := header + tree
	if tree < 1 || tree > 32<<20 || base > end {
		return nil, invalid
	}
	data := make([]byte, tree)
	if _, e := f.ReadAt(data, header); e != nil {
		return nil, e
	}
	next := func() (string, error) {
		j := bytes.IndexByte(data, 0)
		if j < 0 || j > 500 {
			return "", invalid
		}
		s := string(data[:j])
		data = data[j+1:]
		return s, nil
	}
	out := index{}
	for {
		ext, e := next()
		if e != nil {
			return nil, e
		}
		if ext == "" {
			break
		}
		if strings.Contains(ext, "/") {
			return nil, invalid
		}
		for {
			dir, e := next()
			if e != nil {
				return nil, e
			}
			if dir == "" {
				break
			}
			for {
				stem, e := next()
				if e != nil {
					return nil, e
				}
				if stem == "" {
					break
				}
				if len(data) < 18 || le.Uint16(data[16:]) != 65535 || strings.Contains(stem, "/") {
					return nil, invalid
				}
				name := stem
				if dir != " " {
					name = dir + "/" + name
				}
				if ext != " " {
					name += "." + ext
				}
				name = strings.ToLower(name)
				if !safe(name) || len(out) >= 400000 {
					return nil, invalid
				}
				if _, exists := out[name]; exists {
					return nil, invalid
				}
				k := int(le.Uint16(data[4:]))
				part := le.Uint16(data[6:])
				off := int64(le.Uint32(data[8:]))
				n := int64(le.Uint32(data[12:]))
				if k > len(data)-18 {
					return nil, invalid
				}
				if part == 32767 {
					off += base
					if off+n > end {
						return nil, invalid
					}
				}
				out[name] = entry{stamp{le.Uint32(data), n + int64(k)}, part, off, data[18 : 18+k]}
				data = data[18+k:]
			}
		}
	}
	if len(data) != 0 || len(out) == 0 {
		return nil, invalid
	}
	return out, nil
}

// Reject junctions and symlinks even if they would resolve inside the root.
func inspect(r *os.Root, n string) (os.FileInfo, error) {
	if !safe(n) {
		return nil, invalid
	}
	var cur string
	var s os.FileInfo
	for _, part := range strings.Split(n, "/") {
		cur = filepath.Join(cur, part)
		info, e := r.Lstat(cur)
		if e != nil {
			return nil, e
		}
		if link(info) {
			return nil, invalid
		}
		s = info
	}
	return s, nil
}
func regular(r *os.Root, n string) (*os.File, error) {
	s, e := inspect(r, n)
	if e != nil {
		return nil, e
	}
	if !s.Mode().IsRegular() {
		return nil, invalid
	}
	f, e := r.Open(n)
	if e != nil {
		return nil, e
	}
	t, e := f.Stat()
	if e != nil || !os.SameFile(s, t) {
		f.Close()
		return nil, invalid
	}
	return f, nil
}
func digest(f *os.File) (string, error) {
	h := sha256.New()
	_, e := io.Copy(h, f)
	return fmt.Sprintf("%x", h.Sum(nil)), e
}
func readIndex(r *os.Root, n string) (index, string, error) {
	f, e := regular(r, n)
	if e != nil {
		return nil, "", e
	}
	defer f.Close()
	s, e := f.Stat()
	if e != nil || s.Size() > 2<<30 {
		return nil, "", invalid
	}
	x, e := parse(f, s.Size())
	if e != nil {
		return nil, "", e
	}
	h, e := digest(f)
	return x, h, e
}
func (v entry) file(pack string) string {
	if v.Part == 32767 || v.Size == int64(len(v.pre)) {
		return pack
	}
	return fmt.Sprintf("%s_%03d.vpk", strings.TrimSuffix(strings.TrimSuffix(pack, ".vpk"), "_dir"), v.Part)
}
func (v entry) read(r *os.Root, pack string) ([]byte, error) {
	if v.Size < 1 || v.Size > 64<<20 {
		return nil, invalid
	}
	b := make([]byte, v.Size)
	k := copy(b, v.pre)
	if k < len(b) {
		f, e := regular(r, v.file(pack))
		if e != nil {
			return nil, e
		}
		defer f.Close()
		if _, e = f.ReadAt(b[k:], v.off); e != nil {
			return nil, e
		}
	}
	if crc32.ChecksumIEEE(b) != v.CRC {
		return nil, errors.New("CRC")
	}
	return b, nil
}

// Source 2 external references only. No schema guessing or arbitrary file reads.
func refs(b []byte) ([]string, error) {
	links, err := resourceRefs(b)
	if err != nil {
		return nil, err
	}
	names := make([]string, len(links))
	for i, ref := range links {
		names[i] = ref.name
	}
	return names, nil
}

// The RERL ID identifies a resource, never a placed instance of that resource.
type resourceRef struct {
	id   uint64
	name string
}

func resourceRefs(b []byte) ([]resourceRef, error) {
	if len(b) < 16 {
		return nil, invalid
	}
	table, count := 8+int(le.Uint32(b[8:])), int(le.Uint32(b[12:]))
	if count > 2048 || table+12*count > len(b) {
		return nil, invalid
	}
	var links []resourceRef
	for j := range count {
		p := table + 12*j
		if string(b[p:p+4]) != "RERL" {
			continue
		}
		base := p + 4 + int(le.Uint32(b[p+4:]))
		end := base + int(le.Uint32(b[p+8:]))
		if end > len(b) || base+8 > end {
			return nil, invalid
		}
		a, n := base+int(le.Uint32(b[base:])), int(le.Uint32(b[base+4:]))
		if n > 16384 || a+16*n > end {
			return nil, invalid
		}
		for k := range n {
			q := a + 16*k + 8
			pos := q + int(le.Uint64(b[q:]))
			if pos < base || pos >= end {
				return nil, invalid
			}
			l := bytes.IndexByte(b[pos:min(end, pos+500)], 0)
			if l < 1 {
				return nil, invalid
			}
			name := strings.ToLower(string(b[pos:pos+l])) + "_c"
			if !safe(name) {
				return nil, invalid
			}
			links = append(links, resourceRef{le.Uint64(b[q-8:]), name})
		}
		return links, nil
	}
	return links, nil
}
