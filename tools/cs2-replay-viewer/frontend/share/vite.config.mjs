import {defineConfig} from 'vite';
import {fileURLToPath} from 'node:url';
const here=path=>fileURLToPath(new URL(path,import.meta.url));
const stage=process.env.ZEQUANT_SYNTHETIC==='1';
export default defineConfig({
  define:{__SYNTHETIC__:JSON.stringify(stage)},
  root:here('.'),publicDir:false,
  resolve:{alias:{'$lib':here('../../src/lib')}},
  build:{outDir:here(stage?'../../share/stage-dist':'../../share/dist'),target:'es2022',emptyOutDir:true}
});
