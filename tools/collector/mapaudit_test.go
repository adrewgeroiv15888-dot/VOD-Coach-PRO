package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"hash/crc32"
	"os"
	"os/exec"
	"path"
	"path/filepath"
	"strings"
	"testing"
)

// Only synthetic block directories, payload markers and RERL rows. DATA is
// deliberately not a decodable entity list, even when it contains class names.
func testResource(marker string, links ...resourceRef) []byte {
	blocks := []string{"DATA"}
	if marker != "" {
		blocks = append(blocks, marker)
	}
	if len(links) > 0 {
		blocks = append(blocks, "RERL")
	}
	b := make([]byte, 16+len(blocks)*12)
	le.PutUint16(b[4:], 12)
	le.PutUint16(b[6:], 7)
	le.PutUint32(b[8:], 8)
	le.PutUint32(b[12:], uint32(len(blocks)))
	for i, tag := range blocks {
		p := 16 + i*12
		copy(b[p:], tag)
		start := len(b)
		le.PutUint32(b[p+4:], uint32(start-p-4))
		switch tag {
		case "RERL":
			b = append(b, make([]byte, 8+16*len(links))...)
			le.PutUint32(b[start:], 8)
			le.PutUint32(b[start+4:], uint32(len(links)))
			for j, ref := range links {
				q := start + 8 + 16*j
				le.PutUint64(b[q:], ref.id)
				le.PutUint64(b[q+8:], uint64(len(b)-q-8))
				b = append(b, strings.TrimSuffix(ref.name, "_c")...)
				b = append(b, 0)
			}
		case "DATA":
			b = le.AppendUint32(b, 0x4b563305)
			b = append(b, "private_payload func_breakable prop_door_rotating"...)
		default:
			b = append(b, 1, 2, 3, 4)
		}
		le.PutUint32(b[p+8:], uint32(len(b)-start))
	}
	le.PutUint32(b, uint32(len(b)))
	return b
}

func mapVPK(files map[string][]byte) []byte {
	var tree, tail []byte
	for _, name := range keys(files) {
		ext := path.Ext(name)
		tree = append(tree, ext[1:]+"\x00"+path.Dir(name)+"\x00"+strings.TrimSuffix(path.Base(name), ext)+"\x00"...)
		data := files[name]
		tree = le.AppendUint32(tree, crc32.ChecksumIEEE(data))
		tree = le.AppendUint16(tree, 0)
		tree = le.AppendUint16(tree, 32767)
		tree = le.AppendUint32(tree, uint32(len(tail)))
		tree = le.AppendUint32(tree, uint32(len(data)))
		tree = le.AppendUint16(tree, 65535)
		tree = append(tree, 0, 0)
		tail = append(tail, data...)
	}
	tree = append(tree, 0)
	b := make([]byte, 28)
	le.PutUint32(b, 0x55aa1234)
	le.PutUint32(b[4:], 2)
	le.PutUint32(b[8:], uint32(len(tree)))
	le.PutUint32(b[12:], uint32(len(tail)))
	return append(append(b, tree...), tail...)
}

func testLevel(level string) map[string][]byte {
	base := "maps/" + level
	entity := base + "/entities/private_lump.vents_c"
	model := base + "/private_model.vmdl_c"
	world := base + "/world.vwrld_c"
	return map[string][]byte{
		base + ".vmap_c":               testResource("", resourceRef{1, world}),
		world:                          testResource("", resourceRef{2, entity}),
		entity:                         testResource("NTRO", resourceRef{0xf000000000000003, model}, resourceRef{4, "models/private_external.vmdl_c"}),
		model:                          testResource("PHYS", resourceRef{5, base + "/private_mesh.vmesh_c"}),
		base + "/private_mesh.vmesh_c": testResource("VBIB"),
		base + "/nodes/abc.vwnod_c":    testResource("", resourceRef{0xf000000000000003, model}),
		base + "/part.vphys_c":         testResource("PHYS"),
		base + "/world_physics.vmdl_c": testResource("PHYS"),
		"sounds/private_sound.vsnd_c":  {1, 2, 3},
	}
}

func TestMapAuditAcrossMaps(t *testing.T) {
	d := t.TempDir()
	if err := os.Mkdir(filepath.Join(d, "maps"), 0700); err != nil {
		t.Fatal(err)
	}
	for _, level := range []string{"de_mirage", "de_vertigo", "de_private_level"} {
		put(t, d, "maps/"+level+".vpk", mapVPK(testLevel(level)))
	}
	put(t, d, "maps/cs_other.vpk", []byte("ignored"))
	if err := os.Mkdir(filepath.Join(d, "maps", "de_folder.vpk"), 0700); err != nil {
		t.Fatal(err)
	}
	r, err := auditMaps(root(t, d))
	if err != nil || len(r.Maps) != 3 {
		t.Fatal(r, err)
	}
	for i, m := range r.Maps {
		if (i == 0 && m.CollectorReference != "different_vpk_sha256") || (i != 0 && m.CollectorReference != "no_reference") {
			t.Fatal(m.CollectorReference)
		}
		if m.Map != []string{"de_mirage", "local-002", "de_vertigo"}[i] || m.Status != "metadata_only" || m.DEMRevision != "no_dem_comparison" ||
			m.Breakables != "entity_data_not_decoded" || m.Doors != m.Breakables || m.VisualInstance != "no_placed_object_to_gltf_link" || m.ColliderInstance != "model_phys_block_no_shape_link" {
			t.Fatal(m)
		}
		if len(m.References) != 6 || len(m.Resources) != 8 || m.Indexed["world_node"] != 1 || m.Indexed["physics"] != 1 || m.Problems["reference_outside_map_index"] != 1 || len(m.Problems) != 1 {
			t.Fatal(m)
		}
		var lump, model, mesh, world int
		for _, h := range m.Resources {
			if h.Status != "header_checked" || h.ResourceVersion == nil || *h.ResourceVersion != 7 || h.Data != "binary_kv3_v5" {
				t.Fatal(h)
			}
			switch {
			case h.Kind == "entity_lump" && h.NTRO:
				lump = h.Ordinal
			case h.Kind == "model" && h.PHYS:
				model = h.Ordinal
			case h.Kind == "mesh" && h.VBIB:
				mesh = h.Ordinal
			case h.Kind == "world_physics" && h.PHYS:
				world = h.Ordinal
			}
		}
		if lump*model*mesh*world == 0 || world == model {
			t.Fatal(m.Resources)
		}
		var links int
		for _, e := range m.References {
			if e.Conflict {
				t.Fatal(e)
			}
			if e.From == lump && e.To == model && e.RERL64 == "f000000000000003" || e.From == model && e.To == mesh {
				links++
			}
		}
		if links != 2 {
			t.Fatal(m.References)
		}
	}
	b, err := json.Marshal(r)
	if err != nil || bytes.Contains(b, []byte("private")) || bytes.Contains(b, []byte("func_breakable")) || bytes.Contains(b, []byte("prop_door")) || bytes.Contains(b, []byte("/")) {
		t.Fatal("payload or name in report")
	}
}

func TestMapAuditNoGuessOnConflictsOrMissingData(t *testing.T) {
	d := t.TempDir()
	src := root(t, d)
	audit := func(b []byte) mapEvidence {
		put(t, d, "test.vpk", b)
		return auditMap(src, "test.vpk", "de_example", "example")
	}
	const rootName = "maps/de_example.vmap_c"
	const lump = "maps/de_example/ents.vents_c"
	files := map[string][]byte{rootName: testResource("")}
	b := mapVPK(files)
	m := audit(b)
	if m.VPKSHA256 != fmt.Sprintf("%x", sha256.Sum256(b)) || m.Breakables != "no_entity_lump_in_index" || m.VisualInstance != "no_geometry_entries_in_index" {
		t.Fatal(m)
	}
	files[lump] = testResource("", resourceRef{7, "models/a.vmdl_c"}, resourceRef{7, "models/b.vmdl_c"}, resourceRef{8, "models/b.vmdl_c"})
	b = mapVPK(files)
	updated := audit(b)
	if updated.VPKSHA256 == m.VPKSHA256 || updated.Problems["conflicting_reference"] != 3 || updated.DEMRevision != m.DEMRevision {
		t.Fatal(updated)
	}
	for _, e := range updated.References {
		if !e.Conflict || e.To != 0 {
			t.Fatal(e)
		}
	}
	b[len(b)-1] ^= 1
	if bad := audit(b); bad.Problems["crc_mismatch"] != 1 || len(bad.References) != 0 || bad.Doors != "entity_data_unverified" {
		t.Fatal(bad)
	}
	files[lump] = testResource("")
	le.PutUint32(files[lump][20:], 0xffffffff)
	if bad := audit(mapVPK(files)); bad.Problems["invalid_or_unsupported_header"] != 1 || len(bad.References) != 0 {
		t.Fatal(bad)
	}
	files[strings.ToUpper(lump)] = testResource("")
	if bad := audit(mapVPK(files)); bad.Status != "invalid_or_duplicate_index" || bad.VPKSHA256 != "" {
		t.Fatal(bad)
	}
	if bad := audit(mapVPK(testLevel("de_other"))); bad.Status != "matching_map_root_missing" || len(bad.Resources) != 0 {
		t.Fatal(bad)
	}
}

func TestMapAuditReadBounds(t *testing.T) {
	left := int64(128)
	for _, v := range []entry{{stamp: stamp{Size: 129}, Part: 32767}, {stamp: stamp{Size: 80}, Part: 1}} {
		if _, s := probeResource(nil, v, &left, &resourceHeader{}); s == "header_checked" || left != 128 {
			t.Fatal(s, left)
		}
	}
	b := testResource("PHYS")
	le.PutUint32(b[32:], le.Uint32(b[20:])-12)
	if _, err := describeResource(b, &resourceHeader{}); err == nil {
		t.Fatal("overlapping blocks")
	}
}

func TestMapAuditSharedResourceIsNotAnInstance(t *testing.T) {
	d := t.TempDir()
	files := testLevel("de_sample")
	files["maps/de_sample/entities/next.vents_c"] = testResource("", resourceRef{0xf000000000000003, "maps/de_sample/private_model.vmdl_c"})
	b := mapVPK(files)
	put(t, d, "test.vpk", b)
	maps["de_sample"] = fmt.Sprintf("%x", sha256.Sum256(b))
	t.Cleanup(func() { delete(maps, "de_sample") })
	m := auditMap(root(t, d), "test.vpk", "de_sample", "sample")
	if m.CollectorReference != "same_vpk_sha256" || m.DEMRevision != "no_dem_comparison" || m.Indexed["entity_lump"] != 2 || m.VisualInstance != "no_placed_object_to_gltf_link" {
		t.Fatal(m)
	}
	sources := map[int]bool{}
	model := 0
	for _, ref := range m.References {
		if ref.RERL64 != "f000000000000003" {
			continue
		}
		if ref.Conflict || ref.To == 0 || model != 0 && ref.To != model {
			t.Fatal(ref)
		}
		model = ref.To
		sources[ref.From] = true
	}
	if len(sources) != 3 { // two lumps and one world node share the same model
		t.Fatal(m.References)
	}
}

func TestMapAuditCLI(t *testing.T) {
	exe := os.Getenv("COLLECTOR_EXE")
	if exe == "" {
		t.Skip("build CLI first and set COLLECTOR_EXE")
	}
	d, o := t.TempDir(), t.TempDir()
	if err := os.Mkdir(filepath.Join(d, "maps"), 0700); err != nil {
		t.Fatal(err)
	}
	put(t, d, pak, []byte("inventory must not need this index"))
	files := testLevel("de_mirage")
	files["maps/de_mirage/world.vwrld_c"] = testResource("", resourceRef{77, "private/image.vtex_c"})
	files["private/image.vtex_c"] = auditTexture()
	put(t, d, "maps/de_mirage.vpk", mapVPK(files))
	b, err := os.ReadFile(exe)
	if err != nil {
		t.Fatal(err)
	}
	put(t, o, "audit.exe", b)
	n := filepath.Join(o, "audit.exe")
	if err = os.Chmod(n, 0700); err != nil {
		t.Fatal(err)
	}
	cmd := exec.Command(n)
	cmd.Env = append(os.Environ(), "ProgramFiles(x86)="+d, "ProgramFiles="+d)
	cmd.Stdin = strings.NewReader("4\n" + d + "\n\n")
	if out, err := cmd.CombinedOutput(); err != nil {
		t.Fatal(err, string(out))
	}
	paths, err := filepath.Glob(filepath.Join(o, "Aqviro-Metadata", "maps-*.json"))
	if err != nil || len(paths) != 1 {
		t.Fatal(paths, err)
	}
	data, err := os.ReadFile(paths[0])
	var r mapAuditReport
	if err != nil || json.Unmarshal(data, &r) != nil || r.Schema != "aqviro.map-resources.v2" || r.ExporterVersion != "unknown_not_run" || len(r.Maps) != 1 || r.Maps[0].Indexed["entity_lump"] != 1 {
		t.Fatal(r, err)
	}
	if !bytes.Contains(data, []byte(`"FormatCode": 4`)) || bytes.Contains(data, []byte("private")) || bytes.Contains(data, []byte("/")) || r.Maps[0].Lighting != unknownLighting() {
		t.Fatal("missing texture metadata or leaked source")
	}
	if items, err := os.ReadDir(o); err != nil || len(items) != 2 {
		t.Fatal("unexpected collection", items, err)
	}
	if items, err := os.ReadDir(filepath.Dir(paths[0])); err != nil || len(items) != 1 {
		t.Fatal("unexpected export", items, err)
	}
}

// A compiled VTEX has a resource envelope followed by opaque image bytes.
// No real texture or KV3 document is needed to exercise header inspection.
func auditTexture() []byte {
	b := make([]byte, 28+40)
	le.PutUint32(b, uint32(len(b)))
	le.PutUint16(b[4:], 12)
	le.PutUint32(b[8:], 8)
	le.PutUint32(b[12:], 1)
	copy(b[16:], "DATA")
	le.PutUint32(b[20:], 8)
	le.PutUint32(b[24:], 40)
	data := b[28:]
	le.PutUint16(data, 1)
	le.PutUint16(data[20:], 128)
	le.PutUint16(data[22:], 64)
	le.PutUint16(data[24:], 1)
	data[26], data[27] = 4, 1
	return append(b, "private_texture_bytes"...)
}

func TestLightingReferences(t *testing.T) {
	for _, level := range []string{"de_mirage", "de_private_level"} {
		d := t.TempDir()
		files := testLevel(level)
		world := "maps/" + level + "/world.vwrld_c"
		mat := "materials/private.vmat_c"
		tex := "textures/private.vtex_c"
		files[world] = testResource("", resourceRef{41, mat}, resourceRef{42, tex}, resourceRef{43, "textures/private_external.vtex_c"})
		files[mat] = testResource("", resourceRef{42, tex})
		files[tex] = auditTexture()
		files["textures/lightmap.vtex_c"] = auditTexture() // misleading basename, no reference
		put(t, d, "test.vpk", mapVPK(files))
		m := auditMap(root(t, d), "test.vpk", level, "local-001")
		if m.Indexed["texture"] != 2 || m.Indexed["material"] != 1 {
			t.Fatal("material and texture index entries lost", m.Indexed)
		}
		var material, texture, worldID int
		for _, h := range m.Resources {
			switch h.Kind {
			case "world":
				worldID = h.Ordinal
			case "material":
				material = h.Ordinal
			case "texture":
				if texture != 0 || h.Status != "header_checked" || h.Bytes != int64(len(files[tex])) {
					t.Fatal(h)
				}
				if h.Texture == nil || h.Data != "vtex_v1" || h.DataBytes != 40 || *h.Texture != (textureHeader{Version: 1, Width: 128, Height: 64, Depth: 1, FormatCode: 4, MipLevels: 1}) {
					t.Fatal(h)
				}
				texture = h.Ordinal
			}
		}
		if material == 0 || texture == 0 || worldID == 0 {
			t.Fatal(m.Resources)
		}
		var links int
		for _, e := range m.References {
			if e.Conflict {
				t.Fatal(e)
			}
			if e.From == worldID && (e.To == material || e.To == texture || e.Kind == "texture" && e.To == 0) || e.From == material && e.To == texture {
				links++
			}
		}
		if m.Lighting != unknownLighting() {
			t.Fatal(m.Lighting)
		}
		if links != 4 {
			t.Fatal(m.References)
		}
		b, err := json.Marshal(m)
		if err != nil || bytes.Contains(b, []byte("private")) || bytes.Contains(b, []byte("/")) || bytes.Contains(b, []byte("func_breakable")) {
			t.Fatal("resource leaked")
		}
	}
}

func TestLightingHeaderBounds(t *testing.T) {
	for _, edit := range []func([]byte){
		func(b []byte) { le.PutUint16(b[28:], 2) },
		func(b []byte) { le.PutUint16(b[48:], 0) },
		func(b []byte) { le.PutUint32(b[24:], 39) },
		func(b []byte) { le.PutUint32(b[64:], 0xffffffff) },
		func(b []byte) { b[55] = 0 },
	} {
		b := auditTexture()
		edit(b)
		h := resourceHeader{Kind: "texture"}
		if _, err := describeResource(b, &h); err != nil || h.Texture != nil || h.Data != "unknown_texture_header" {
			t.Fatal(h, err)
		}
	}
	b := auditTexture()
	if _, err := describeResource(b, &resourceHeader{Kind: "material"}); err == nil {
		t.Fatal("accepted image tail on material")
	}
	le.PutUint32(b[24:], 41)
	if _, err := describeResource(b, &resourceHeader{Kind: "texture"}); err == nil {
		t.Fatal("block in image tail")
	}
	b = auditTexture()
	v := entry{stamp: stamp{Size: int64(len(b)), CRC: crc32.ChecksumIEEE(b)}, pre: b, Part: 32767}
	b[len(b)-1] ^= 1
	left := v.Size
	h := resourceHeader{Kind: "texture"}
	if _, status := probeResource(nil, v, &left, &h); status != "crc_mismatch" || left != 0 || h.Texture != nil {
		t.Fatal(status, left, h)
	}
}

func TestLightingConflictsAndBudget(t *testing.T) {
	d := t.TempDir()
	tex := "materials/private.vtex_c"
	files := map[string][]byte{"maps/de_test.vmap_c": testResource("", resourceRef{1, tex}, resourceRef{1, "other.vmat_c"}), tex: auditTexture()}
	for i := range maxHeaders {
		files[fmt.Sprintf("maps/de_test/%d.vwnod_c", i)] = testResource("")
	}
	put(t, d, "test.vpk", mapVPK(files))
	m := auditMap(root(t, d), "test.vpk", "de_test", "local-001")
	if len(m.Resources) != maxHeaders || m.Resources[1].Texture == nil || m.Problems["header_limit"] != 1 ||
		m.Problems["conflicting_reference"] != 2 || m.Lighting != unknownLighting() {
		t.Fatal(len(m.Resources), m.Problems, m.Lighting)
	}
}
