package parser

import (
	"os"
	"path/filepath"
	"testing"
)

func TestParseFileMissingPathReturnsError(t *testing.T) {
	_, err := ParseFile(filepath.Join(t.TempDir(), "missing.dem"))
	if err == nil {
		t.Fatal("expected an error for a missing demo")
	}
}

func TestParseFileRejectsInvalidDemo(t *testing.T) {
	path := filepath.Join(t.TempDir(), "invalid.dem")
	if err := os.WriteFile(path, []byte("not a Source 2 demo"), 0600); err != nil {
		t.Fatalf("write fixture: %v", err)
	}
	if _, err := ParseFile(path); err == nil {
		t.Fatal("expected an error for an invalid demo")
	}
}
