package main

import (
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"hash/crc32"
	"io"
	"os"
	"path"
	"regexp"
	"sort"
	"strings"
	"time"
)

// Match the desktop /3d-viewer/map input. The seven known hashes in profile.go
// describe a past collection, not the set of maps supported by the viewer.
var levelFile = regexp.MustCompile(`^(de_[a-z0-9_]{2,48})\.vpk$`)
var volumeSuffix = regexp.MustCompile(`_[0-9]{3,5}$`)

const (
	mapReserve = 3 << 30
	maxReport  = 16 << 20
	maxHeaders = 512
	maxLinks   = 4096
)

type mapAuditReport struct {
	Schema          string
	ExporterVersion string // No exporter is invoked by this mode.
	Maps            []mapEvidence
}

type lightingEvidence struct {
	Atlas, Probes, UVBinding, MaterialBinding, InstanceBinding string
}

func unknownLighting() lightingEvidence {
	return lightingEvidence{Atlas: "unknown", Probes: "unknown", UVBinding: "unknown", MaterialBinding: "unknown", InstanceBinding: "unknown"}
}

type mapEvidence struct {
	Lighting           lightingEvidence
	Map, Status        string
	VPKSHA256          string `json:",omitempty"`
	CollectorReference string `json:",omitempty"`
	Bytes              int64
	Indexed            map[string]int
	Resources          []resourceHeader
	References         []resourceEdge
	Problems           map[string]int
	// These are reasons for withholding a binding, never counts of objects.
	DEMRevision, Breakables, Doors, VisualInstance, ColliderInstance string
}

// Ordinals are local to this VPK digest. No file names, strings from DATA,
// source paths or arbitrary bytes are copied into the report.
type resourceHeader struct {
	Ordinal             int
	Kind, Status, CRC32 string
	Bytes               int64
	ResourceVersion     *uint16        `json:",omitempty"`
	DataBytes           int            `json:",omitempty"`
	Texture             *textureHeader `json:",omitempty"`
	Data                string         `json:",omitempty"`
	NTRO, PHYS, VBIB    bool
}
type resourceEdge struct {
	From         int
	Kind, RERL64 string
	To           int // zero if not listed in this VPK
	Conflict     bool
}

func resourceKind(name, level string) string {
	switch name {
	case "maps/" + level + ".vmap_c":
		return "map"
	case "maps/" + level + "/world_physics.vmdl_c":
		return "world_physics"
	}
	switch path.Ext(name) {
	case ".vmat_c":
		return "material"
	case ".vtex_c":
		return "texture"
	case ".vwrld_c":
		return "world"
	case ".vents_c":
		return "entity_lump"
	case ".vwnod_c":
		return "world_node"
	case ".vmdl_c":
		return "model"
	case ".vmesh_c":
		return "mesh"
	case ".vphys_c":
		return "physics"
	}
	return ""
}

// VRF Texture.Read: the fixed prefix of VTEX DATA v1. These are
// storage dimensions and raw format/flag codes, not decoded pixels,
// display dimensions, cubemap usage or a lightmap classification.
type textureHeader struct {
	Version, Flags, Width, Height, Depth uint16
	FormatCode, MipLevels                uint8
}

func textureV1(data []byte) *textureHeader {
	if len(data) < 40 || le.Uint16(data) != 1 {
		return nil
	}
	// Skip the four reflectivity floats. Don't follow any extra-data offsets.
	t := textureHeader{Version: 1, Flags: le.Uint16(data[2:]), Width: le.Uint16(data[20:]),
		Height: le.Uint16(data[22:]), Depth: le.Uint16(data[24:]), FormatCode: data[26], MipLevels: data[27]}
	if t.Width == 0 || t.Height == 0 || t.Depth == 0 || t.FormatCode == 0 || t.MipLevels == 0 || t.MipLevels > 16 {
		return nil
	}
	offset, count := uint64(le.Uint32(data[32:])), uint64(le.Uint32(data[36:]))
	if count > 0 && (offset < 8 || 32+offset+count*12 > uint64(len(data))) {
		return nil
	}
	return &t
}

// Check the compiled resource envelope before trusting any block or RERL ID.
// A KV3 signature describes encoding, not entity class or instance counts.
func describeResource(b []byte, h *resourceHeader) ([]resourceRef, error) {
	if len(b) < 16 || le.Uint16(b[4:]) != 12 {
		return nil, invalid
	}
	// VTEX image data can follow the resource. CRC covers the whole
	// member, but no block or RERL may address the trailing image.
	declared := int(le.Uint32(b))
	if declared < 16 || declared > len(b) || (declared != len(b) && h.Kind != "texture") {
		return nil, invalid
	}
	b = b[:declared]
	table, n := 8+int(le.Uint32(b[8:])), int(le.Uint32(b[12:]))
	if table < 16 || n < 1 || n > 2048 || table+12*n > len(b) {
		return nil, invalid
	}
	out := *h
	version := le.Uint16(b[6:])
	out.ResourceVersion = &version
	out.Data = "absent"
	hasRefs := false
	var spans [][2]int
	for i := range n {
		p := table + 12*i
		begin := p + 4 + int(le.Uint32(b[p+4:]))
		size := int(le.Uint32(b[p+8:]))
		if size == 0 {
			continue
		}
		if begin < table+12*n || size > len(b)-begin {
			return nil, invalid
		}
		spans = append(spans, [2]int{begin, begin + size})
		switch string(b[p : p+4]) {
		case "RERL":
			if hasRefs || size < 8 || (le.Uint32(b[begin+4:]) != 0 && le.Uint32(b[begin:]) < 8) {
				return nil, invalid
			}
			hasRefs = true
		case "DATA":
			if out.Data != "absent" || size < 4 {
				return nil, invalid
			}
			out.DataBytes = size
			if h.Kind == "texture" {
				out.Data = "unknown_texture_header"
				out.Texture = textureV1(b[begin : begin+size])
				if out.Texture != nil {
					out.Data = "vtex_v1"
				}
				continue
			}
			out.Data = "opaque"
			magic := le.Uint32(b[begin:])
			if magic == 0x03564b56 {
				out.Data = "binary_kv3_legacy"
			}
			if magic >= 0x4b563301 && magic <= 0x4b563305 {
				out.Data = fmt.Sprintf("binary_kv3_v%d", magic&255)
			}
		case "NTRO":
			out.NTRO = true
		case "PHYS":
			out.PHYS = true
		case "VBIB":
			out.VBIB = true
		}
	}
	sort.Slice(spans, func(i, j int) bool { return spans[i][0] < spans[j][0] })
	for i := 1; i < len(spans); i++ {
		if spans[i][0] < spans[i-1][1] {
			return nil, invalid
		}
	}
	links, err := resourceRefs(b)
	if err != nil {
		return nil, err
	}
	*h = out
	return links, nil
}

// Keep metadata and its digest on the same open file. Never open external
// chunks, follow a reference into another pack, or write payloads to disk.
func probeResource(f *os.File, v entry, remaining *int64, h *resourceHeader) ([]resourceRef, string) {
	if v.Part != 32767 && v.Size > int64(len(v.pre)) {
		return nil, "external_part_unchecked"
	}
	if v.Size < 16 || v.Size > 64<<20 || v.Size > *remaining {
		return nil, "size_limit_or_invalid_length"
	}
	*remaining -= v.Size
	b := make([]byte, v.Size)
	k := copy(b, v.pre)
	if k < len(b) {
		if _, err := f.ReadAt(b[k:], v.off); err != nil {
			return nil, "read_failed"
		}
	}
	if crc32.ChecksumIEEE(b) != v.CRC {
		return nil, "crc_mismatch"
	}
	refs, err := describeResource(b, h)
	if err != nil {
		return nil, "invalid_or_unsupported_header"
	}
	return refs, "header_checked"
}

func (m *mapEvidence) probe(f *os.File, x index, level string) {
	ids := map[string]int{}
	var queue, direct, secondary, lighting []string
	for _, name := range keys(x) {
		kind := resourceKind(name, level)
		if kind == "" {
			continue
		}
		ids[name] = len(ids) + 1
		m.Indexed[kind]++
		switch kind {
		case "map", "world", "entity_lump", "world_physics":
			queue = append(queue, name)
		case "world_node", "physics":
			secondary = append(secondary, name)
		}
	}
	if m.Indexed["map"] != 1 {
		m.Status = "matching_map_root_missing"
		return
	}
	m.Status = "metadata_only"
	m.ColliderInstance = "no_separate_physics_entry_embedded_unknown"
	if m.Indexed["world_physics"] > 0 {
		m.ColliderInstance = "world_physics_listed_no_shape_link"
	}
	if m.Indexed["physics"] > 0 {
		m.ColliderInstance = "physics_listed_no_shape_link"
	}
	m.Breakables = "no_entity_lump_in_index"
	if m.Indexed["entity_lump"] > 0 {
		m.Breakables = "entity_data_unverified"
	}
	seen := map[string]bool{}
	byID := map[uint64]string{}
	byName := map[string]uint64{}
	conflicts := map[string]bool{}
	var names []string
	remaining := int64(256 << 20)
	for len(queue)+len(direct)+len(secondary)+len(lighting) > 0 {
		// Inspect entity dependencies before the potentially much larger
		// world-node list consumes the per-map byte or reference budget.
		if len(queue) == 0 {
			if len(direct) > 0 {
				queue, direct = direct, nil
			} else if len(secondary) > 0 {
				queue, secondary = secondary, nil
			} else {
				queue, lighting = lighting, nil
			}
		}
		name := queue[0]
		queue = queue[1:]
		if seen[name] {
			continue
		}
		if len(m.Resources) >= maxHeaders {
			m.Problems["header_limit"]++
			break
		}
		seen[name] = true
		v := x[name]
		h := resourceHeader{Ordinal: ids[name], Kind: resourceKind(name, level), CRC32: fmt.Sprintf("%08x", v.CRC), Bytes: v.Size}
		links, status := probeResource(f, v, &remaining, &h)
		h.Status = status
		m.Resources = append(m.Resources, h)
		if status != "header_checked" {
			m.Problems[status]++
			continue
		}
		if h.Kind == "entity_lump" && h.Data != "absent" {
			m.Breakables = "entity_data_not_decoded"
		}
		if h.PHYS && h.Kind == "model" {
			m.ColliderInstance = "model_phys_block_no_shape_link"
		}
		for _, ref := range links {
			kind := resourceKind(ref.name, level)
			if kind == "" {
				continue
			}
			if len(m.References) >= maxLinks {
				m.Problems["reference_limit"]++
				break
			}
			if prev, ok := byID[ref.id]; ok && prev != ref.name {
				conflicts[prev] = true
				conflicts[ref.name] = true
			}
			if prev, ok := byName[ref.name]; (ok && prev != ref.id) || ref.id == 0 {
				conflicts[ref.name] = true
			}
			byID[ref.id], byName[ref.name] = ref.name, ref.id
			names = append(names, ref.name)
			m.References = append(m.References, resourceEdge{From: h.Ordinal, Kind: kind, RERL64: fmt.Sprintf("%016x", ref.id), To: ids[ref.name]})
			if ids[ref.name] == 0 {
				m.Problems["reference_outside_map_index"]++
			} else if kind == "material" || kind == "texture" {
				// Only follow explicit links inside this VPK. Never sample
				// arbitrary indexed textures or infer their role from names.
				if h.Kind == "world" || h.Kind == "map" {
					direct = append(direct, ref.name)
				} else {
					lighting = append(lighting, ref.name)
				}
			} else if (h.Kind == "entity_lump" || h.Kind == "model") && (kind == "model" || kind == "mesh" || kind == "physics") {
				queue = append(queue, ref.name)
			}
		}
	}
	for i, name := range names {
		if conflicts[name] {
			m.References[i].Conflict = true
			m.Problems["conflicting_reference"]++
		}
	}
	m.Doors = m.Breakables
	if m.Indexed["world_node"]+m.Indexed["model"]+m.Indexed["mesh"] == 0 {
		m.VisualInstance = "no_geometry_entries_in_index"
	}
}

func auditMap(src *os.Root, file, level, label string) mapEvidence {
	unavailable := mapEvidence{Lighting: unknownLighting(), Map: label, Status: "unsafe_or_unreadable", DEMRevision: "no_dem_comparison",
		Breakables: "map_unverified", Doors: "map_unverified", VisualInstance: "no_placed_object_to_gltf_link",
		ColliderInstance: "no_placed_object_to_shape_link"}
	f, err := regular(src, file)
	if err != nil {
		return unavailable
	}
	defer f.Close()
	st, err := f.Stat()
	if err != nil || st.Size() > 2<<30 {
		unavailable.Status = "stat_failed_or_too_large"
		return unavailable
	}
	x, err := parse(f, st.Size())
	if err != nil {
		unavailable.Status = "invalid_or_duplicate_index"
		return unavailable
	}
	sum := sha256.New()
	if _, err := io.CopyN(sum, f, st.Size()); err != nil {
		return unavailable
	}
	m := unavailable
	m.Bytes = st.Size()
	m.VPKSHA256 = fmt.Sprintf("%x", sum.Sum(nil))
	m.CollectorReference = "no_reference"
	if want, ok := maps[level]; ok {
		m.CollectorReference = "different_vpk_sha256"
		if want == m.VPKSHA256 {
			m.CollectorReference = "same_vpk_sha256"
		}
	}
	m.Indexed = map[string]int{}
	m.Problems = map[string]int{}
	m.probe(f, x, level)
	end, err := inspect(src, file)
	if err != nil || !os.SameFile(st, end) || st.Size() != end.Size() || !st.ModTime().Equal(end.ModTime()) {
		unavailable.Status = "changed_during_scan"
		return unavailable
	}
	return m
}

// Inspect direct children only. Split VPK volumes are not standalone levels.
// Reject ambiguous case aliases, including on case-sensitive test hosts.
func auditMaps(src *os.Root) (mapAuditReport, error) {
	r := mapAuditReport{Schema: "aqviro.map-resources.v2", ExporterVersion: "unknown_not_run", Maps: []mapEvidence{}}
	st, err := inspect(src, "maps")
	if err != nil || !st.IsDir() {
		return r, invalid
	}
	dir, err := src.Open("maps")
	if err != nil {
		return r, invalid
	}
	defer dir.Close()
	if actual, err := dir.Stat(); err != nil || !os.SameFile(st, actual) {
		return r, invalid
	}
	list, err := dir.ReadDir(8193)
	if err != nil && err != io.EOF || len(list) > 8192 {
		return r, invalid
	}
	files := map[string]string{}
	for _, d := range list {
		if d.IsDir() {
			continue
		}
		match := levelFile.FindStringSubmatch(strings.ToLower(d.Name()))
		if match == nil {
			continue
		}
		level := match[1]
		if _, ok := files[level]; ok {
			files[level] = ""
		} else {
			files[level] = d.Name()
		}
	}
	if len(files) > 256 {
		return r, invalid
	}
	total := 0
	for _, level := range keys(files) {
		if base := volumeSuffix.ReplaceAllString(level, ""); base != level && files[base+"_dir"] != "" {
			continue
		}
		name := files[level]
		label := level
		if _, known := maps[level]; !known && level != "de_vertigo" {
			label = fmt.Sprintf("local-%03d", len(r.Maps)+1)
		}
		if name == "" {
			r.Maps = append(r.Maps, mapEvidence{Lighting: unknownLighting(), Map: label, Status: "ambiguous_filename"})
			continue
		}
		m := auditMap(src, "maps/"+name, level, label)
		// Limit retained metadata before building a multi-map JSON document.
		row, err := json.MarshalIndent(m, "    ", "  ")
		total += len(row)
		if err != nil || total > maxReport {
			return r, invalid
		}
		if label != level && m.Status == "metadata_only" {
			fmt.Println(label, "=", level)
		}
		r.Maps = append(r.Maps, m)
	}
	return r, nil
}

func writeMapAudit(src, dst *os.Root) error {
	fmt.Println("Проверка VPK карт, ссылок материалов и заголовков текстур. Игра и записи матчей не изменяются.")
	r, err := auditMaps(src)
	if err != nil {
		return fmt.Errorf("каталог maps недоступен, содержит ссылку или превышен лимит проверки")
	}
	for _, m := range r.Maps {
		fmt.Println(m.Map, m.Status, "• блоков сущностей:", m.Indexed["entity_lump"], "• проверка связей:", m.Problems)
	}
	b, err := json.MarshalIndent(r, "", "  ")
	if err != nil || len(b) > maxReport || free(dst.Name()) < mapReserve+uint64(len(b)) {
		return fmt.Errorf("лимит отчёта 16 МиБ, после записи требуется запас 3 ГиБ")
	}
	n := "Aqviro-Metadata/maps-" + time.Now().UTC().Format("20060102-150405.000000000") + ".json"
	if err := save(dst, n, b); err != nil {
		return fmt.Errorf("не удалось сохранить новый отчёт без перезаписи")
	}
	fmt.Println("Только метаданные карт:", n, "• В отчёте нет подтверждённой привязки к объектам DEM.")
	return nil
}
