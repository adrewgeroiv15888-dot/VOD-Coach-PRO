//go:build !js

package main

import (
	"github.com/adrewgeroiv15888-dot/vod-coach-pro/tools/cs2-replay-viewer/backend/parser"
	"os"
)

func main() {
	r, e := parser.ParseFile(os.Args[1])
	if e != nil {
		panic(e)
	}
	meta, b, e := project(r)
	if e != nil {
		panic(e)
	}
	if e = os.WriteFile(os.Args[2]+".json", meta, 0600); e != nil {
		panic(e)
	}
	if e = os.WriteFile(os.Args[2]+".bin", b, 0600); e != nil {
		panic(e)
	}
}
