package main

import (
	"encoding/binary"
	"encoding/json"
	"errors"
	"math"
	"os"
	"path/filepath"
	"strings"
)

type point [3]float64

func sub(a, b point) point   { return point{a[0] - b[0], a[1] - b[1], a[2] - b[2]} }
func dot(a, b point) float64 { return a[0]*b[0] + a[1]*b[1] + a[2]*b[2] }
func cross(a, b point) point {
	return point{a[1]*b[2] - a[2]*b[1], a[2]*b[0] - a[0]*b[2], a[0]*b[1] - a[1]*b[0]}
}

// Double-sided Moller-Trumbore. Parameter is a fraction of the finite segment.
func intersects(o, d, a, b, c point) bool {
	e, f := sub(b, a), sub(c, a)
	p := cross(d, f)
	det := dot(e, p)
	if math.Abs(det) < 1e-10 {
		return false
	}
	s := sub(o, a)
	u := dot(s, p) / det
	if u < 0 || u > 1 {
		return false
	}
	q := cross(s, e)
	v := dot(d, q) / det
	if v < 0 || u+v > 1 {
		return false
	}
	t := dot(f, q) / det
	return t > 0 && t < 1 && math.Min(t, 1-t)*math.Sqrt(dot(d, d)) > 0.02
}

type accessor struct {
	BufferView, ByteOffset, Count, ComponentType int
	Type                                         string
	Min, Max                                     []float64
}
type document struct {
	Scenes []struct{ Nodes []int }
	Nodes  []struct {
		Name                                 string
		Mesh                                 *int
		Matrix, Rotation, Scale, Translation []float64
		Skin                                 *int
	}
	Meshes []struct {
		Primitives []struct {
			Attributes    map[string]int
			Indices, Mode *int
		}
	}
	Buffers []struct {
		URI        string
		ByteLength int
	}
	BufferViews []struct{ Buffer, ByteOffset, ByteLength, ByteStride int }
	Accessors   []accessor
}

func (g *document) data(buf []byte, a accessor, size int) ([]byte, int) {
	if a.BufferView < 0 || a.BufferView >= len(g.BufferViews) {
		return nil, 0
	}
	v := g.BufferViews[a.BufferView]
	stride := v.ByteStride
	if stride == 0 {
		stride = size
	}
	if v.Buffer != 0 || v.ByteOffset < 0 || v.ByteOffset > len(buf) || v.ByteLength < 0 || v.ByteLength > len(buf)-v.ByteOffset || a.Count < 1 || stride < size || a.ByteOffset < 0 || a.ByteOffset > v.ByteLength-size || a.Count-1 > (v.ByteLength-a.ByteOffset-size)/stride {
		return nil, 0
	}
	return buf[v.ByteOffset+a.ByteOffset : v.ByteOffset+v.ByteLength], stride
}

// VRF bakes static root meshes into world metres. Do not treat skinned,
// nested or transformed props as if they were in the same coordinate system.
func probeFile(path string) error {
	var rays [][2]point
	var g document
	invalid := errors.New("unsupported static scene")
	if json.NewDecoder(os.Stdin).Decode(&rays) != nil || len(rays) > 1024 {
		return invalid
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		return err
	}
	if json.Unmarshal(raw, &g) != nil || len(g.Scenes) != 1 || len(g.Buffers) != 1 {
		return invalid
	}
	bin := strings.TrimSuffix(path, ".gltf") + ".bin"
	if filepath.Base(bin) != g.Buffers[0].URI {
		return invalid
	}
	buf, err := os.ReadFile(bin)
	if err != nil || len(buf) != g.Buffers[0].ByteLength {
		return invalid
	}
	hits := make([]bool, len(rays))
	tested := false
	for _, id := range g.Scenes[0].Nodes {
		if id < 0 || id >= len(g.Nodes) {
			return invalid
		}
		n := g.Nodes[id]
		if n.Mesh == nil || n.Skin != nil || len(n.Matrix)+len(n.Rotation)+len(n.Scale)+len(n.Translation) > 0 || strings.Contains(n.Name, "overlay") || strings.Contains(n.Name, "blocklight") {
			continue
		}
		if *n.Mesh < 0 || *n.Mesh >= len(g.Meshes) {
			return invalid
		}
		for _, p := range g.Meshes[*n.Mesh].Primitives {
			k, ok := p.Attributes["POSITION"]
			if !ok || p.Indices == nil || p.Mode != nil && *p.Mode != 4 {
				continue
			}
			if k < 0 || k >= len(g.Accessors) || *p.Indices < 0 || *p.Indices >= len(g.Accessors) {
				return invalid
			}
			a, i := g.Accessors[k], g.Accessors[*p.Indices]
			width := map[int]int{5123: 2, 5125: 4}[i.ComponentType]
			if width == 0 || a.ComponentType != 5126 || a.Type != "VEC3" || i.Type != "SCALAR" || len(a.Min) != 3 || len(a.Max) != 3 || i.Count%3 != 0 {
				continue
			}
			vertices, vs := g.data(buf, a, 12)
			indices, is := g.data(buf, i, width)
			if vertices == nil || indices == nil {
				return invalid
			}
			tested = true
			for j, r := range rays {
				if hits[j] {
					continue
				}
				overlap := true
				for axis := range r[0] {
					if math.Max(r[0][axis], r[1][axis]) < a.Min[axis] || math.Min(r[0][axis], r[1][axis]) > a.Max[axis] {
						overlap = false
						break
					}
				}
				if !overlap {
					continue
				}
				d := sub(r[1], r[0])
				var tri [3]point
				for m := 0; m < i.Count; m++ {
					b := indices[m*is:]
					index := int(binary.LittleEndian.Uint16(b))
					if width == 4 {
						index = int(binary.LittleEndian.Uint32(b))
					}
					if index >= a.Count {
						return invalid
					}
					for axis := 0; axis < 3; axis++ {
						tri[m%3][axis] = float64(math.Float32frombits(binary.LittleEndian.Uint32(vertices[index*vs+4*axis:])))
					}
					if m%3 == 2 && intersects(r[0], d, tri[0], tri[1], tri[2]) {
						hits[j] = true
						break
					}
				}
			}
		}
	}
	if !tested {
		return invalid
	}
	return json.NewEncoder(os.Stdout).Encode(hits)
}
