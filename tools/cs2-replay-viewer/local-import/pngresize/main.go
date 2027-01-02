// Offline pack_assets helper. One bounded PNG per process.
package main

import (
	"bytes"
	"errors"
	"image"
	"image/color"
	"image/draw"
	"image/png"
	"io"
	"math"
	"os"
	"strconv"
)

const limit = 24 << 20

var invalid = errors.New("invalid PNG or resize parameters")

func main() {
	if len(os.Args) != 4 {
		os.Exit(2)
	}
	w, _ := strconv.Atoi(os.Args[1])
	h, _ := strconv.Atoi(os.Args[2])
	if resize(os.Stdin, os.Stdout, w, h, os.Args[3]) != nil {
		os.Exit(2)
	}
}

func resize(in io.Reader, out io.Writer, w, h int, mode string) error {
	if w < 1 || h < 1 || (mode != "color" && mode != "data") {
		return invalid
	}
	data, err := io.ReadAll(io.LimitReader(in, limit+1))
	if err != nil || len(data) > limit || len(data) < 33 {
		return invalid
	}
	cfg, err := png.DecodeConfig(bytes.NewReader(data))
	if err != nil || cfg.Width > 4096 || cfg.Height > 4096 || w > cfg.Width || h > cfg.Height || data[24] != 8 {
		return invalid
	}
	// The exporter accepts static grayscale/RGB with optional explicit alpha.
	// Fail closed on animation or a transparency key, even if ignored by png.Decode.
	if data[25] == 3 || bytes.Contains(data, []byte("\x00\x00\x00\x08acTL")) ||
		bytes.Contains(data, []byte("\x00\x00\x00\x02tRNS")) || bytes.Contains(data, []byte("\x00\x00\x00\x06tRNS")) {
		return invalid
	}
	reader := bytes.NewReader(data)
	img, err := png.Decode(reader)
	if err != nil || reader.Len() != 0 {
		return invalid
	}
	src, ok := img.(*image.NRGBA)
	if !ok {
		if opaque, ok := img.(interface{ Opaque() bool }); !ok || !opaque.Opaque() {
			return invalid
		}
		src = image.NewNRGBA(img.Bounds())
		draw.Draw(src, src.Bounds(), img, image.Point{}, draw.Src)
	}
	dst := filter(src, w, h, mode == "color")
	return png.Encode(out, dst)
}

func linear(x float64) float64 {
	if x <= 0.04045 {
		return x / 12.92
	}
	return math.Pow((x+0.055)/1.055, 2.4)
}
func srgb(x float64) float64 {
	if x <= 0.0031308 {
		return 12.92 * x
	}
	return 1.055*math.Pow(x, 1/2.4) - 0.055
}

// Exact box overlap in integer units of 1/w and 1/h source pixels.
// Color is averaged in linear light with alpha weighting. Data maps
// retain four independent channels, including RGB at zero alpha.
func filter(src *image.NRGBA, w, h int, isColor bool) *image.NRGBA {
	sw, sh := src.Rect.Dx(), src.Rect.Dy()
	dst := image.NewNRGBA(image.Rect(0, 0, w, h))
	var lut [256]float64
	for i := range lut {
		lut[i] = float64(i)
		if isColor {
			lut[i] = linear(lut[i] / 255)
		}
	}
	area := float64(sw * sh)
	for y := range h {
		top, bottom := y*sh, (y+1)*sh
		for x := range w {
			left, right := x*sw, (x+1)*sw
			var r, g, b, a float64
			for sy := top / h; sy*h < bottom; sy++ {
				dy := min(bottom, (sy+1)*h) - max(top, sy*h)
				for sx := left / w; sx*w < right; sx++ {
					dx := min(right, (sx+1)*w) - max(left, sx*w)
					weight := float64(dx * dy)
					p := src.NRGBAAt(sx, sy)
					a += weight * float64(p.A)
					if isColor {
						weight *= float64(p.A)
					}
					r += weight * lut[p.R]
					g += weight * lut[p.G]
					b += weight * lut[p.B]
				}
			}
			channel := func(v float64) uint8 {
				if isColor && a > 0 {
					return uint8(math.Round(255 * srgb(v/a)))
				}
				return uint8(math.Round(v / area))
			}
			dst.SetNRGBA(x, y, color.NRGBA{channel(r), channel(g), channel(b), uint8(math.Round(a / area))})
		}
	}
	return dst
}
