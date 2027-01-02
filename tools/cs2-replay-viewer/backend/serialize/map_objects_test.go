package serialize

import (
	"bytes"
	"testing"

	"github.com/adrewgeroiv15888-dot/vod-coach-pro/tools/cs2-replay-viewer/backend/parser"
)

func TestPrivateObjectEvidenceNotInReplayOrClean(t *testing.T) {
	for name, encode := range map[string]func(*parser.ReplayData) ([]byte, error){"replay": ReplayDataToProto, "clean": Clean} {
		r := &parser.ReplayData{Header: parser.DemoHeader{MapName: "de_test"}, Rounds: []parser.RoundData{{RoundNumber: 1, StartTick: 1, EndTick: 80}}}
		before, err := encode(r)
		if err != nil {
			t.Fatal(err)
		}
		r.ObjectDeaths = []parser.MapObjectDeath{{
			ObjectGeneration: parser.ObjectGeneration{Class: "CBreakable", EntityID: 8, Serial: 37, CreatedTick: 1},
			Transforms:       &parser.ObjectTransforms{Source: "synthetic", AtCreation: parser.ObjectTransform{Scale: 1}},
			ModelAtDeath:     &parser.ObjectModelSample{Source: "CBodyComponent.m_hModel", Handle: 1<<63 + 7},
			RoundNumber:      1, Tick: 35, RemovedTick: 41, EndTick: 80,
		}}
		after, err := encode(r)
		if err != nil || !bytes.Equal(before, after) {
			t.Fatalf("%s changed: %v", name, err)
		}
	}
}
