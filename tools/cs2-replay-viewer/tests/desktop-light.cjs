// Run from tools/cs2-replay-viewer with playwright-core and Chromium.
// One fixed-camera synthetic glTF, no game files, no timing loop.
const assert=require('node:assert/strict');
const {chromium}=require('playwright-core');
const esbuild=require(process.cwd()+'/frontend/node_modules/esbuild');

async function probe(){
  const canvas=document.querySelector('canvas');
  const viewer=new ReplayScene(canvas);
  viewer.setRendering(false);
  const vertices=new Float32Array([
    -8,-4,0, -8,4,0, 8,-4,0, 8,-4,0, -8,4,0, 8,4,0,
    0,4,0, 0,4,-12, 8,4,0, 8,4,0, 0,4,-12, 8,4,-12,
    ...Array(6).fill([0,0,-1]).flat(), ...Array(6).fill([0,-1,0]).flat(),
    0,0, 0,1, 1,0, 1,0, 0,1, 1,1,
    .5,0, .5,0, .5,1, .5,1, .5,0, .5,1
  ]);
  function image(top,bottom){
    const el=document.createElement('canvas');el.width=el.height=2;
    const ctx=el.getContext('2d');
    ctx.fillStyle=top;ctx.fillRect(0,0,2,1);ctx.fillStyle=bottom;ctx.fillRect(0,1,2,1);
    return {uri:el.toDataURL()};
  }
  // Second UV runs across the wall, independent of the two base-colour rows.
  // Mirror the same ORM strips on either side of the roof boundary.
  const orm=document.createElement('canvas');orm.width=1;orm.height=16;
  const ctx=orm.getContext('2d');
  for(let i=0;i<16;i++){
    const strip=Math.floor(Math.abs(i-7.5));
    ctx.fillStyle=strip===5?'#ffffff':strip===6?'#00ffff':strip===7?'#ffff80':'#ffff00';
    ctx.fillRect(0,i,1,1);
  }
  const uri=URL.createObjectURL(new Blob([vertices]));
  // Light at (0,.6,-.8) relative to the target. The +X half has a roof.
  const scene={
    asset:{version:'2.0'},scene:0,scenes:[{nodes:[0,1,2,3,4]}],
    extensionsUsed:['KHR_lights_punctual'],
    extensions:{KHR_lights_punctual:{lights:[{type:'directional',intensity:2049}]}},
    nodes:[{mesh:0},{mesh:1},{rotation:[-Math.sqrt(.9),0,0,Math.sqrt(.1)],
      extensions:{KHR_lights_punctual:{light:0}}},
      // A fully clear layer over the open wall and a 12 cm solid strip at x = -1 m.
      {mesh:2,translation:[-6,0,0],scale:[.35,1,1]},
      {mesh:1,translation:[-1.06,0,0],scale:[.015,1,1]}],
    buffers:[{uri,byteLength:vertices.byteLength}],
    bufferViews:[0,72,144,216,288,336].map((byteOffset,i)=>({buffer:0,byteOffset,byteLength:i>=4?48:72})),
    accessors:[{min:[-8,-4,0],max:[8,4,0]},{min:[0,4,-12],max:[8,4,0]},{},{},{},{}]
      .map((a,i)=>({...a,bufferView:i,componentType:5126,count:6,type:i>=4?'VEC2':'VEC3'})),
    meshes:[{primitives:[{attributes:{POSITION:0,NORMAL:2,TEXCOORD_0:4,TEXCOORD_1:5},material:0}]},
      {primitives:[{attributes:{POSITION:1,NORMAL:3},material:1}]},
      {primitives:[{attributes:{POSITION:1,NORMAL:3},material:2}]}],
    materials:[{name:'wall',pbrMetallicRoughness:{baseColorTexture:{index:0},roughnessFactor:.85,
      metallicRoughnessTexture:{index:2,texCoord:1}},occlusionTexture:{index:2,texCoord:1},
      normalTexture:{index:1}},{doubleSided:true,pbrMetallicRoughness:{metallicFactor:0}},
      {doubleSided:true,alphaMode:'BLEND',pbrMetallicRoughness:{baseColorFactor:[1,1,1,0]}}],
    images:[image('#bcac98','#978775'),image('#8080ff','#8080ff'),{uri:orm.toDataURL()}],
    textures:[{source:0,sampler:0},{source:1,sampler:0},{source:2,sampler:0}],samplers:[{magFilter:9728,minFilter:9728}]
  };
  const url=URL.createObjectURL(new Blob([JSON.stringify(scene)],{type:'model/gltf+json'}));
  try{
    await viewer.loadMap(url);
    viewer.setTick(64);
    viewer.camera.position.set(0,0,-9);viewer.camera.lookAt(0,0,0);
    const wall=viewer.mapRoot.children[0], original=wall.material;
    const gl=viewer.renderer.getContext(),w=canvas.width,h=canvas.height;
    function read(){
      viewer.renderPovLayers();
      return [-.1,.1].flatMap(y=>[-.22,.22].map(x=>{
        const pixel=new Uint8Array(4);
        gl.readPixels(Math.floor(w/2+x*h),Math.floor(h/2+y*h),1,1,gl.RGBA,gl.UNSIGNED_BYTE,pixel);
        return Array.from(pixel.slice(0,3));
      }));
    }
    const game=read();
    // Compare the same row of the textured wall in world metres.
    const row=new Uint8Array(w*4);
    gl.readPixels(0,Math.floor(.6*h),w,1,gl.RGBA,gl.UNSIGNED_BYTE,row);
    const px=x=>Math.floor((1+viewer.camera.position.clone().set(x,0,0).project(viewer.camera).x)*w/2);
    const red=x=>row[4*px(x)];
    const shadow=viewer.sunLight.shadow, camera=shadow.camera;
    const samples={roof:red(2),open:red(-2),clear:red(-4.5),strip:red(-1)};
    const metres=(camera.right-camera.left)/shadow.mapSize.x;
    let transition=0;
    for(let x=px(.5);x<px(-.5);x++){
      const r=row[4*x];
      if(r>samples.roof+4 && r<samples.open-4)transition++;
    }
    const rgb=x=>Array.from(row.subarray(px(x)*4,px(x)*4+3));
    const strips=()=>({open:rgb(-5.5),covered:rgb(5.5),occluded:rgb(6.5),half:rgb(7.5)});
    const top=strips();
    gl.readPixels(0,Math.floor(.4*h),w,1,gl.RGBA,gl.UNSIGNED_BYTE,row);
    const bottom=strips();
    const depth=camera.far-camera.near;
    viewer.setAnalysisMode(true);
    const analysis=read();
    viewer.setAnalysisMode(false);
    const back=read();
    // Camera/seek must not move the shadow grid. No extra GPU frames.
    const grid=shadow.matrix.clone();
    const frames=[64,72].map((tick,i)=>({tick,steamId:1n,x:-200,y:i*16,z:0,yaw:0,pitch:0,
      isAlive:true,team:3,health:100,weapon:'',utilities:[]}));
    viewer.setReplay({header:{tickRate:64},players:[{steamId:1n,name:'Test',team:3}],frames,
      rounds:[{startTick:1,endTick:128}],bombs:[],nades:[],noises:[],flashes:[],droppedEquipment:[]});
    const steps=[];
    for(const [mode,tick] of [['player',64],['player',72],['free',72],['player',64],['free',64]]){
      viewer.setCamera(mode,1n);
      viewer.setTick(tick);
      viewer.scene.updateMatrixWorld();
      shadow.updateMatrices(viewer.sunLight);
      steps.push([viewer.tick,viewer.camera.position.x,viewer.playerVisuals.get(1n).body.visible,grid.equals(shadow.matrix)]);
    }
    return {w,h,game,samples,top,bottom,orm:[original.metalness,original.roughness,
      original.metalnessMap.channel,original.roughnessMap.channel,original.aoMap.channel],metres,depth,transition,analysis,back,steps,tick:viewer.tick,
      direction:viewer.sunLight.position.clone().sub(viewer.sunLight.target.position).normalize().toArray(),
      same:wall.material===original,base:original.map.colorSpace,normal:original.normalMap.colorSpace,
      exposure:viewer.renderer.toneMappingExposure,light:viewer.sunLight.intensity};
  }finally{viewer.dispose();URL.revokeObjectURL(uri);URL.revokeObjectURL(url)}
}
(async()=>{
  const bundle=esbuild.buildSync({bundle:true,format:'iife',write:false,alias:{$lib:process.cwd()+'/src/lib'},
    stdin:{resolveDir:process.cwd(),contents:"import {ReplayScene} from './src/lib/renderer/ReplayScene.ts'; window.probe="+probe.toString()}});
  const browser=await chromium.launch({executablePath:process.env.CHROME_BIN||'/usr/bin/chromium',
    args:['--use-angle=swiftshader','--enable-unsafe-swiftshader','--disable-background-networking']});
  try{
    for(const [width,height] of [[1366,768],[1920,1080]]){
      const page=await browser.newPage({viewport:{width,height},offline:true});
      await page.setContent('<body style="margin:0"><canvas style="width:100vw;height:100vh"></canvas>');
      await page.addScriptTag({content:bundle.outputFiles[0].text});
      const result=await page.evaluate(()=>window.probe());
      console.log(JSON.stringify(result));
      assert.deepEqual([result.w,result.h,result.tick],[width,height,64]);
      assert.deepEqual([result.exposure,result.light,result.base,result.normal,result.same],[.95,1.65,'srgb','',true]);
      assert.ok(result.direction.every((v,i)=>Math.abs(v-[0,.6,-.8][i])<1e-6));
      assert.deepEqual(result.game,result.back);
      assert.deepEqual(result.orm,[1,.85,1,1,1]);
      for(const [strip,matte] of [[result.top,result.game[2]],[result.bottom,result.game[0]]]){
        const {open,covered,occluded,half}=strip;
        assert.ok(covered.every((v,c)=>v>0 && v<open[c] && open[c]<255));
        assert.ok(half.every((v,c)=>v>covered[c] && v<matte[c]));
        assert.ok(covered[0]>covered[2]);
        assert.deepEqual(occluded,[0,0,0]);
      }
      assert.ok(result.bottom.covered[0]>result.top.covered[0]);
      const {roof,open,clear,strip}=result.samples;
      assert.ok(clear>roof+20 && open>strip+20 && Math.abs(roof-strip)<5);
      assert.ok(result.metres<.015 && result.depth<30 && result.transition<6);
      const moved=16*.0254;
      assert.deepEqual(result.steps,[[64,0,false,true],[72,moved,false,true],[72,moved,true,true],
        [64,0,false,true],[64,0,true,true]]);
      // Left in the image is +X in world space, under the roof.
      for(const i of [0,2]){
        const covered=result.game[i], exposed=result.game[i+1];
        assert.ok(exposed.every((v,c)=>v>covered[c]+10 && v<255));
        assert.deepEqual(result.analysis[i],result.analysis[i+1]);
      }
      assert.ok(result.game[1][0]>result.game[3][0]);
      await page.close();
    }
  }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
