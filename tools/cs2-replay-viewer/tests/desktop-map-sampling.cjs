// Run from tools/cs2-replay-viewer with playwright-core and Chromium.
// Exercise the PNG handler used by ReplayScene on software renderers. No WebGL.
const assert=require('node:assert/strict');
const {chromium}=require('playwright-core');
const esbuild=require(process.cwd()+'/frontend/node_modules/esbuild');

async function probe(factor,compact){
  const c=document.createElement('canvas');
  c.width=512*factor;c.height=24*factor;
  const ctx=c.getContext('2d');
  ctx.fillStyle='black';ctx.fillRect(0,0,c.width,c.height);
  ctx.fillStyle='white';
  // Four shifts of the same subpixel stripe. Each destination texel
  // covers one white source column, independent of phase.
  for(let phase=0;phase<4;phase++){
    for(let x=phase;x<c.width;x+=factor)ctx.fillRect(x,phase*4*factor,1,4*factor);
  }
  // One- and four-texel stripes must still resolve at full contrast.
  for(let x=0;x<c.width;x+=2*factor)ctx.fillRect(x,16*factor,factor,4*factor);
  for(let x=0;x<c.width;x+=8*factor)ctx.fillRect(x,20*factor,4*factor,4*factor);
  const png=URL.createObjectURL(await new Promise(resolve=>c.toBlob(resolve)));
  const vertices=new Float32Array([0,0,0,1,0,0,0,1,0,0,0,1,0,0,1]);
  const uri=URL.createObjectURL(new Blob([vertices]));
  const doc={asset:{version:'2.0'},scenes:[{nodes:[0]}],nodes:[{mesh:0}],
    meshes:[{primitives:[{attributes:{POSITION:0,TEXCOORD_0:1},material:0}]}],
    buffers:[{byteLength:60,uri}],bufferViews:[{buffer:0,byteLength:36},{buffer:0,byteOffset:36,byteLength:24}],
    accessors:[{bufferView:0,count:3,componentType:5126,type:'VEC3',min:[0,0,0],max:[1,1,0]},
      {bufferView:1,count:3,componentType:5126,type:'VEC2'}],
    images:[{uri:'pattern.png'}],textures:[{source:0}],materials:[{pbrMetallicRoughness:{baseColorTexture:{index:0}}}]};
  const manager=new LoadingManager();
  manager.setURLModifier(s=>s==='pattern.png'?png:s);
  if(compact){
    const images=new CompactMapBitmaps(manager);
    images.setOptions({colorSpaceConversion:'none',premultiplyAlpha:'none'});
    manager.addHandler(/\.png$/i,images);
  }
  const {scene}=await new GLTFLoader(manager).parseAsync(JSON.stringify(doc),'');
  const mesh=scene.children[0],tex=mesh.material.map,image=tex.image;
  const {width,height}=image;
  c.width=width;c.height=height;ctx.drawImage(image,0,0);
  const rows=Array.from({length:6},(_,n)=>{
    const data=ctx.getImageData(0,(n+.5)*height/6,width,1).data;
    const red=Array.from(data).filter((_,index)=>index%4===0);
    return [Math.min(...red),Math.max(...red)];
  });
  URL.revokeObjectURL(uri);URL.revokeObjectURL(png);image.close();
  return {width,height,rows,uv:Array.from(mesh.geometry.attributes.uv.array),
    sampler:[tex.minFilter,tex.magFilter,tex.generateMipmaps,tex.anisotropy]};
}

(async()=>{
  const js=esbuild.buildSync({stdin:{resolveDir:process.cwd(),contents:`
    import {GLTFLoader} from 'three/examples/jsm/loaders/GLTFLoader.js';
    import {LoadingManager} from 'three';
    import {CompactMapBitmaps} from './src/lib/renderer/map-bitmaps.ts';
    window.probe=${probe.toString()};`},bundle:true,write:false}).outputFiles[0].text;
  const browser=await chromium.launch({executablePath:process.env.CHROME_BIN||'/usr/bin/chromium',
    args:['--disable-webgl','--disable-gpu','--disable-background-networking']});
  try{
    for(const [width,height] of [[1366,768],[1920,1080]]){
      const page=await browser.newPage({viewport:{width,height}});
      await page.addScriptTag({content:js});
      for(const factor of [4,8]){
        const full=await page.evaluate(f=>window.probe(f,false),factor);
        const small=await page.evaluate(f=>window.probe(f,true),factor);
        console.log(width,factor,small.rows);
        assert.deepEqual([full.width,full.height,small.width,small.height],[512*factor,24*factor,512,24]);
        assert.deepEqual(small.uv,[0,0,1,0,0,1]);
        assert.deepEqual(small.sampler,full.sampler);
        assert.equal(small.sampler[2],true);
        for(const pair of small.rows.slice(0,4))for(const value of pair)assert.ok(Math.abs(value-255/factor)<=1);
        assert.deepEqual(small.rows.slice(4),[[0,255],[0,255]]);
      }
      await page.close();
    }
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
