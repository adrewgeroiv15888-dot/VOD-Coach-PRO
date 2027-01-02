import assert from 'node:assert/strict';
import test from 'node:test';
import { ImageBitmapLoader, LoadingManager } from 'three';
import { CompactMapBitmaps, softwareRenderer } from '../src/lib/renderer/map-bitmaps.ts';

test('only software renderers select compact maps', () => {
  for (const [renderer, expected] of [['ANGLE SwiftShader', true], ['llvmpipe', true],
    ['NVIDIA GeForce', false], ['WebGL 2.0', false]]) {
    assert.equal(softwareRenderer({getExtension: () => null, getParameter: () => renderer}), expected);
  }
});

test('decode queue keeps aspect ratio, releases originals and recovers from errors', async t => {
  let active = 0, peak = 0, closed = 0;
  const previous = globalThis.createImageBitmap;
  t.after(() => {
    if (previous) globalThis.createImageBitmap = previous;
    else delete globalThis.createImageBitmap;
  });
  globalThis.createImageBitmap = async (image, options) => {
    if (image.width === 1024) throw Error('resize');
    return [options.resizeWidth, options.resizeHeight];
  };
  t.mock.method(ImageBitmapLoader.prototype, 'load', (url, done, progress, fail) => {
    peak = Math.max(peak, ++active);
    setImmediate(() => {
      active--;
      if (url === 'bad') return fail(Error('decode'));
      done({width: Number(url), height: 256, close: () => closed++});
    });
  });
  const errors = [];
  const loader = new CompactMapBitmaps(new LoadingManager());
  loader.manager.onError = url => errors.push(url);
  const results = await Promise.allSettled(['bad','1024','256','2048','2048','2048','2048']
    .map(url => loader.loadAsync(url)));
  assert.equal(peak, 4);
  assert.equal(closed, 5);
  assert.deepEqual(errors, ['1024']);
  assert.deepEqual(results.slice(0,2).map(r => r.reason.message), ['decode','resize']);
  assert.equal(results[2].value.width, 256);
  for (const r of results.slice(3)) assert.deepEqual(r.value, [512,64]);
});

test('only exact 4x and 8x reductions opt into mip filtering', async t => {
  const previous = globalThis.createImageBitmap;
  t.after(() => {
    if (previous) globalThis.createImageBitmap = previous;
    else delete globalThis.createImageBitmap;
  });
  globalThis.createImageBitmap = async (_, options) => options;
  t.mock.method(ImageBitmapLoader.prototype, 'load', (url, done) => {
    const [width, height] = url.split('x').map(Number);
    done({width, height, close() {}});
  });
  const loader = new CompactMapBitmaps(new LoadingManager());
  for (const [source, width, height, quality] of [
    ['2048x96', 512, 24, 'medium'], ['192x4096', 24, 512, 'medium'],
    ['2048x95', 512, 24], ['1536x72', 512, 24], ['1024x48', 512, 24]
  ]) {
    const options = await loader.loadAsync(source);
    assert.deepEqual([options.resizeWidth, options.resizeHeight, options.resizeQuality],
      [width, height, quality]);
    assert.equal(options.colorSpaceConversion, 'none');
    assert.equal(options.premultiplyAlpha, 'none');
  }
});
