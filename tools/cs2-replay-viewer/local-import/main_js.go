package main

import (
	"bufio"
	"github.com/adrewgeroiv15888-dot/vod-coach-pro/tools/cs2-replay-viewer/backend/local/zstd"
	"github.com/adrewgeroiv15888-dot/vod-coach-pro/tools/cs2-replay-viewer/backend/parser"
	"github.com/adrewgeroiv15888-dot/vod-coach-pro/tools/cs2-replay-viewer/backend/serialize"
	"io"
	"runtime/debug"
	"syscall/js"
)

type source struct{}

func (source) Read(b []byte) (int, error) {
	a := js.Global().Call("readSlice", len(b))
	if a.Length() == 0 {
		return 0, io.EOF
	}
	return js.CopyBytesToGo(b, a), nil
}
func array(b []byte) js.Value {
	a := js.Global().Get("Uint8Array").New(len(b))
	js.CopyBytesToJS(a, b)
	return a
}
func run() string {
	var src io.Reader = bufio.NewReaderSize(source{}, 256<<10)
	if js.Global().Get("compressed").Bool() {
		src = zstd.NewReader(src)
	}
	limited := &io.LimitedReader{R: src, N: (768 << 20) + 1}
	input := bufio.NewReaderSize(limited, 128<<10)
	sig, err := input.Peek(8)
	if err != nil || string(sig) != "PBDEMS2\x00" {
		return "format"
	}
	r, err := parser.ParseBrowserReview(input)
	if limited.N == 0 || (err != nil && err.Error() == "browser limit") {
		return "limit"
	}
	if err != nil {
		return "parse"
	}
	// ParseToEnd stops at DEM_Stop. Drain to validate the Zstd checksum and size.
	_, err = io.Copy(io.Discard, input)
	if limited.N == 0 {
		return "limit"
	}
	if err != nil {
		return "parse"
	}
	meta, frames, err := project(r)
	if err != nil {
		return "incomplete"
	}
	// Local-only optional pose tags. Never add weapon metadata to the clean archive.
	poses := make([]byte, len(r.PlayerFrames))
	for i, frame := range r.PlayerFrames {
		if !frame.IsAlive || frame.ZoomLevel != 0 || frame.IsReloading {
			continue
		}
		switch frame.Weapon {
		case "AWP":
			poses[i] = 1
		case "Desert Eagle":
			poses[i] = 2
		}
	}
	clean, _ := serialize.Clean(r)
	js.Global().Call("deliver", array(meta), array(frames), array(clean), array(poses))
	return ""
}
func main() {
	debug.SetMemoryLimit(768 << 20)
	status := "parse"
	defer func() {
		if recover() != nil || status != "" {
			js.Global().Call("failed", status)
		}
	}()
	status = run()
}
