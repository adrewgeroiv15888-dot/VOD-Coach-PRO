import {defineConfig} from 'vite';
import {fileURLToPath} from 'node:url';
const here=path=>fileURLToPath(new URL(path,import.meta.url));
export default defineConfig({
  root:here('.'),publicDir:false,
  resolve:{alias:{'$lib':here('../../src/lib')}},
  build:{outDir:here('../../share/dist'),target:'es2022',emptyOutDir:true}
});
