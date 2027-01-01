package main

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
)

// Set only on the helper embedded in the full app. That executable cannot
// enter the interactive collection or copying modes.
var desktopOnly string

type desktopScan struct {
	Revision                                            string
	Headers, PhysBlocks, EntityData, NodeData, Problems int
	WorldStatus                                         string
	Fields                                              map[string]int
	TextureLines, Matched, Unresolved                   int
}

func scanDesktop(src *os.Root, file string, dump func([]byte) ([]byte, error)) (desktopScan, error) {
	var s desktopScan
	if !levelFile.MatchString(file) || volumeSuffix.MatchString(strings.TrimSuffix(file, ".vpk")) {
		return s, invalid
	}
	level := strings.TrimSuffix(file, ".vpk")
	audit := auditMap(src, file, level, "local")
	if audit.Status != "metadata_only" {
		return s, invalid
	}
	s.Revision = audit.VPKSHA256
	for _, h := range audit.Resources {
		if h.Status != "header_checked" {
			continue
		}
		s.Headers++
		if h.PHYS {
			s.PhysBlocks++
		}
		if h.DataBytes > 0 {
			switch h.Kind {
			case "entity_lump":
				s.EntityData++
			case "world_node":
				s.NodeData++
			}
		}
	}
	for _, n := range audit.Problems {
		s.Problems += n
	}
	// Recheck the independently audited digest when reading the world member.
	s.WorldStatus = "world_unavailable"
	r, err := worldData(src, file, s.Revision, func(member []byte) ([]byte, error) {
		s.WorldStatus = "tool_failed"
		out, e := dump(member)
		if e == nil {
			s.WorldStatus = "unrecognized_output"
		}
		return out, e
	})
	if err == nil {
		s.WorldStatus = "observed_lines"
		s.Fields = r.FieldLines
		s.TextureLines = r.TextureLines
		s.Matched = len(r.Matches)
		s.Unresolved = r.Unresolved
	}
	return s, nil
}

func desktopCommand(args []string) error {
	if len(args) != 2 {
		return invalid
	}
	exe, e := os.Executable()
	if e != nil {
		return invalid
	}
	src, e := openDir(filepath.Dir(args[0]))
	if e != nil {
		return invalid
	}
	defer src.Close()
	s, e := scanDesktop(src, filepath.Base(args[0]), func(b []byte) ([]byte, error) {
		return dumpWorld(filepath.Dir(exe), args[1], b)
	})
	if e != nil {
		return invalid
	}
	return json.NewEncoder(os.Stdout).Encode(s)
}
