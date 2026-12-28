package main

import (
	"bytes"
	"testing"
)

func TestReplayWriter(t *testing.T) {
	var b bytes.Buffer
	w := replayWriter{&b, 4}
	for _, input := range []string{"abc", "d"} {
		if _, err := w.Write([]byte(input)); err != nil {
			t.Fatal(err)
		}
	}
	if n, err := w.Write([]byte("x")); n != 0 || err == nil || b.String() != "abcd" {
		t.Fatal("overflow was written")
	}
}
