package main

import (
	"crypto/sha256"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"io"
	"os"

	"github.com/adrewgeroiv15888-dot/vod-coach-pro/tools/cs2-replay-viewer/backend/parser"
	"github.com/adrewgeroiv15888-dot/vod-coach-pro/tools/cs2-replay-viewer/backend/serialize"
)

type ParseRequest struct {
	Path string `json:"path"`
}

type ParseResponse struct {
	JSONDigest string `json:"json_sha256,omitempty"`
	Source     string `json:"dem_sha256,omitempty"`
	Output     string `json:"pb_sha256,omitempty"`
	Format     string `json:"format,omitempty"`
	Success    bool   `json:"success"`
	Data       string `json:"data,omitempty"`
	Path       string `json:"path,omitempty"`
	Error      string `json:"error,omitempty"`
}

// Keep the raw replay artifact within the Python job reader's limit.
type replayWriter struct {
	out       io.Writer
	remaining int64
}

func (w *replayWriter) Write(data []byte) (int, error) {
	if int64(len(data)) > w.remaining {
		return 0, fmt.Errorf("replay JSON exceeds 2 GiB")
	}
	n, err := w.out.Write(data)
	w.remaining -= int64(n)
	return n, err
}

func main() {
	if len(os.Args) == 3 && os.Args[1] == "--probe-static" {
		if err := probeFile(os.Args[2]); err != nil {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(1)
		}
		return
	}
	var path string
	var outputPath string
	var jsonOutputPath string

	if len(os.Args) > 1 {
		path = os.Args[1]
		if len(os.Args) > 3 && os.Args[2] == "--output" {
			outputPath = os.Args[3]
		}
		if len(os.Args) > 3 && os.Args[2] == "--json-output" {
			jsonOutputPath = os.Args[3]
		}
	} else {
		data, err := io.ReadAll(os.Stdin)
		if err != nil && err != io.EOF {
			outputError(fmt.Sprintf("Failed to read stdin: %v", err))
			return
		}

		if len(data) == 0 {
			outputError("Usage: cs2-parser <demo.dem> | echo '{\"path\": \"demo.dem\"}' | cs2-parser")
			return
		}

		var req ParseRequest
		if err := json.Unmarshal(data, &req); err != nil {
			outputError(fmt.Sprintf("Failed to parse request: %v", err))
			return
		}
		path = req.Path
	}

	if path == "" {
		outputError("No path provided")
		return
	}

	var replay *parser.ReplayData
	var err error
	var source string
	if outputPath != "" || jsonOutputPath != "" {
		replay, source, err = parser.ParseReplayFile(path)
	} else {
		replay, err = parser.ParseFile(path)
	}
	if err != nil {
		outputError(fmt.Sprintf("Failed to parse demo: %v", err))
		return
	}

	if jsonOutputPath != "" {
		// Keep the large replay payload compact: pretty-printing millions of
		// snapshot fields creates avoidable CPU, disk and memory pressure.
		file, err := os.OpenFile(jsonOutputPath, os.O_CREATE|os.O_TRUNC|os.O_WRONLY, 0600)
		if err != nil {
			outputError(fmt.Sprintf("Failed to open replay JSON output: %v", err))
			return
		}
		encoded := sha256.New()
		encodeErr := json.NewEncoder(&replayWriter{io.MultiWriter(file, encoded), 2 << 30}).Encode(replay)
		closeErr := file.Close()
		if encodeErr != nil {
			os.Remove(jsonOutputPath)
			outputError(fmt.Sprintf("Failed to encode replay JSON: %v", encodeErr))
			return
		}
		if closeErr != nil {
			os.Remove(jsonOutputPath)
			outputError(fmt.Sprintf("Failed to close replay JSON: %v", closeErr))
			return
		}
		json.NewEncoder(os.Stdout).Encode(ParseResponse{
			Success: true, Path: jsonOutputPath, Format: "analysis-json-1",
			Source: source, JSONDigest: fmt.Sprintf("%x", encoded.Sum(nil)),
		})
		return
	}

	pbBytes, err := serialize.ReplayDataToProto(replay)
	if err != nil {
		outputError(fmt.Sprintf("Failed to serialize: %v", err))
		return
	}
	if outputPath != "" {
		if err := os.WriteFile(outputPath, pbBytes, 0600); err != nil {
			outputError(fmt.Sprintf("Failed to write protobuf output: %v", err))
			return
		}
		json.NewEncoder(os.Stdout).Encode(ParseResponse{
			Success: true, Path: outputPath, Format: "v14",
			Source: source, Output: fmt.Sprintf("%x", sha256.Sum256(pbBytes)),
		})
		return
	}

	b64 := base64.StdEncoding.EncodeToString(pbBytes)

	resp := ParseResponse{
		Success: true,
		Data:    b64,
	}
	json.NewEncoder(os.Stdout).Encode(resp)
}

func outputError(msg string) {
	resp := ParseResponse{
		Success: false,
		Error:   msg,
	}
	json.NewEncoder(os.Stdout).Encode(resp)
	os.Exit(1)
}
