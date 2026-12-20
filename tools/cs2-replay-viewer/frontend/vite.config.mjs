import { defineConfig } from 'vite';
import { fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';

const here = dirname(fileURLToPath(import.meta.url));
export default defineConfig({
  base: '/3d-viewer/',
  resolve: { alias: {
    '$lib': resolve(here, '../src/lib'),
    'three': resolve(here, 'node_modules/three'),
    '@bufbuild/protobuf': resolve(here, 'node_modules/@bufbuild/protobuf')
  } },
  build: {
    outDir: resolve(here, '../../../vodcoach/web/3d-viewer'),
    emptyOutDir: false,
    sourcemap: false,
    target: 'es2022'
  }
});