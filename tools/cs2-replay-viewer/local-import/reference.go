//go:build !js

package main

import (
	"github.com/adrewgeroiv15888-dot/vod-coach-pro/tools/cs2-replay-viewer/backend/parser"
	"github.com/adrewgeroiv15888-dot/vod-coach-pro/tools/cs2-replay-viewer/backend/serialize"
	"os"
)

func main() {
	src, e := os.Open(os.Args[1])
	if e != nil {
		panic(e)
	}
	defer src.Close()
	r, e := parser.ParseReviewReference(src)
	if e != nil {
		panic(e)
	}
	if len(os.Args) == 4 && os.Args[3] == "--native-pb" {
		data, err := serialize.ReplayDataToProto(r)
		if err != nil {
			panic(err)
		}
		if _, err = os.Stdout.Write(data); err != nil {
			panic(err)
		}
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
