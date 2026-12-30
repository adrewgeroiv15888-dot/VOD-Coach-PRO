package main

import (
	"bytes"
	"flag"
	"image"
	"image/color"
	"image/png"
	"os"
	"testing"
)

func TestChannels(t *testing.T) {
	for _, tc := range []struct {
		mode              string
		left, right, want color.NRGBA
	}{
		{"color", color.NRGBA{255, 0, 0, 0}, color.NRGBA{0, 0, 255, 255}, color.NRGBA{0, 0, 255, 128}},
		{"data", color.NRGBA{255, 0, 0, 0}, color.NRGBA{0, 0, 255, 255}, color.NRGBA{128, 0, 128, 128}},
		{"color", color.NRGBA{0, 0, 0, 255}, color.NRGBA{255, 255, 255, 255}, color.NRGBA{188, 188, 188, 255}},
	} {
		img := image.NewNRGBA(image.Rect(0, 0, 2, 1))
		img.SetNRGBA(0, 0, tc.left)
		img.SetNRGBA(1, 0, tc.right)
		var in, out bytes.Buffer
		if err := png.Encode(&in, img); err != nil {
			t.Fatal(err)
		}
		if err := resize(&in, &out, 1, 1, tc.mode); err != nil {
			t.Fatal(err)
		}
		result, err := png.Decode(&out)
		if err != nil {
			t.Fatal(err)
		}
		if got := color.NRGBAModel.Convert(result.At(0, 0)); got != tc.want {
			t.Fatalf("%s got %v want %v", tc.mode, got, tc.want)
		}
	}
}

// The Python integration test extracts these PNGs from the generated GLBs.
func TestPackedAlpha(t *testing.T) {
	for _, name := range flag.Args() {
		f, err := os.Open(name)
		if err != nil {
			t.Fatal(err)
		}
		img, err := png.Decode(f)
		f.Close()
		if err != nil {
			t.Fatal(err)
		}
		for y := range img.Bounds().Dy() {
			for x := range img.Bounds().Dx() {
				if got := color.NRGBAModel.Convert(img.At(x, y)); got != (color.NRGBA{10, 30, 70, 128}) {
					t.Fatalf("unexpected %v", got)
				}
			}
		}
	}
}
