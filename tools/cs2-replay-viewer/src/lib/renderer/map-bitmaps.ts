import { ImageBitmapLoader } from 'three';

export function softwareRenderer(gl: WebGLRenderingContext): boolean {
  const info = gl.getExtension('WEBGL_debug_renderer_info');
  const name = gl.getParameter(info?.UNMASKED_RENDERER_WEBGL ?? gl.RENDERER);
  return /swiftshader|llvmpipe|softpipe|software rasterizer|microsoft basic render/i.test(name);
}

// Keep only four decoded originals in flight, even when GLTFLoader requests
// hundreds of different PBR maps at once. Leave the source files untouched.
export class CompactMapBitmaps extends ImageBitmapLoader {
  private queue: Array<() => void> = [];
  private active = 0;

  override load(url: string, done?: (image: ImageBitmap) => void,
    progress?: (event: ProgressEvent) => void, fail?: (error: unknown) => void): void {
    this.queue.push(() => {
      this.active++;
      const release = () => {
        this.active--;
        this.queue.shift()?.();
      };
      super.load(url, image => {
        const scale = 512 / Math.max(image.width, image.height);
        if (scale >= 1) {
          done?.(image);
          release();
          return;
        }
        // Chromium default sampling can miss a thin stripe entirely at 4x/8x.
        // Limit mip filtering to exact levels to preserve non-aligned edge contrast.
        const exactMip = (scale === 0.25 || scale === 0.125) &&
          Number.isInteger(image.width * scale) && Number.isInteger(image.height * scale);
        createImageBitmap(image, {
          ...(exactMip ? { resizeQuality: 'medium' as const } : {}),
          resizeWidth: Math.max(1, Math.round(image.width * scale)),
          resizeHeight: Math.max(1, Math.round(image.height * scale)),
          colorSpaceConversion: 'none', premultiplyAlpha: 'none'
        }).then(done, error => {
          this.manager.itemError(url);
          fail?.(error);
        }).finally(() => {
          image.close();
          release();
        });
      }, progress, error => {
        fail?.(error);
        release();
      });
    });
    if (this.active < 4) this.queue.shift()?.();
  }
}
