// Run from tools/cs2-replay-viewer with playwright-core and Chromium.
// Real desktop controls, preparation, GLTFLoader, skeleton and POV draw call.
// Capture the scene graph submitted to the renderer without rasterising it.
const {chromium}=require('playwright-core'), assert=require('node:assert/strict');
const {readFileSync}=require('node:fs'), {build}=require('esbuild');
const {create,toBinary}=require('@bufbuild/protobuf');
const {ReplayDataSchema}=require('../src/lib/types/replay/replay_pb.ts');
const read=file=>readFileSync(file,'utf8');
const html=read('frontend/index.html').replace(/<script[^>]*>[\s\S]*?<\/script>/g,'').replace(/<link [^>]*>/g,'')+
  '<style>'+read('frontend/src/pov.css')+'</style>';
const labels=['Glock-18','USP-S','Knife'], models=['pist_glock18','pist_usp_silencer','knife_default_ct'];
const players=[1n,2n].map((steamId,i)=>({steamId,name:'Test'+i,team:i+2}));
const frames=[1,5,9,13,33,37].flatMap(tick=>players.map(({steamId,team},i)=>({
  steamId,tick,team,isAlive:tick!==13,health:tick===13?0:100,x:100*i,weapon:labels[tick===1||tick===33?2:i]
})));
const pb=Buffer.from(toBinary(ReplayDataSchema,create(ReplayDataSchema,{
  header:{mapName:'de_test',tickRate:64,totalTicks:48},players,frames,
  rounds:[{roundNumber:1,startTick:1,endTick:24},{roundNumber:2,startTick:33,endTick:48}]
})));

function glb(model){
  // Two independent test triangles. The hand is skinned and wpn is a child joint.
  const hand=model==='arms', data=Buffer.alloc(96);
  [0,-.02,0,0,.02,0,0,0,.03].forEach((x,i)=>data.writeFloatLE(x,i*4));
  for(let i=0;i<3;i++)data.writeFloatLE(1,48+i*16);
  const json=JSON.stringify({
    asset:{version:'2.0'},scenes:[{nodes:hand?[0,2]:[0]}],
    nodes:hand?[{name:'hand',children:[1]},{name:'wpn'},{name:'armMesh',mesh:0,skin:0}]:
      [{name:'weapon',translation:[4,0,0],children:[1]},{name:model,mesh:0}],
    skins:hand?[{joints:[0,1]}]:undefined,buffers:[{byteLength:96}],
    bufferViews:[0,36,48].map((byteOffset,i)=>({buffer:0,byteOffset,byteLength:[36,12,48][i]})),
    accessors:[{type:'VEC3',min:[0,-.02,0],max:[0,.02,.03]},{type:'VEC4'},{type:'VEC4'}]
      .map((a,i)=>({...a,componentType:i===1?5121:5126,bufferView:i,count:3})),
    meshes:[{primitives:[{attributes:hand?{POSITION:0,JOINTS_0:1,WEIGHTS_0:2}:{POSITION:0}}]}]
  });
  const doc=Buffer.from(json.padEnd(Math.ceil(json.length/4)*4,' ')), head=Buffer.alloc(20), bin=Buffer.alloc(8);
  head.write('glTF');head.writeUInt32LE(2,4);head.writeUInt32LE(28+doc.length+data.length,8);
  head.writeUInt32LE(doc.length,12);head.write('JSON',16);bin.writeUInt32LE(data.length);bin.write('BIN',4);
  return Buffer.concat([head,doc,bin,data]);
}
const stub=`
class NoDraw {
  shadowMap={}; info={render:{},memory:{},reset(){}};
  setPixelRatio(){} setSize(){} dispose(){} forceContextLoss(){} clearDepth(){} render(){}
  getContext(){return {getParameter:()=>'',getExtension:()=>null,getContextAttributes:()=>({antialias:true})}}
}`;
const hooks=`
scene.loadMap=async()=>{};
scene.modelState=()=>({ct:true,t:true,fallback:0});
const view=scene.viewModel;
window.view=view;
window.in3D=()=>foreground;
window.capture=()=>{
  let draw=null;
  scene.renderer.render=(root,camera)=>{
    if(root!==view.scene)return;
    root.updateMatrixWorld(true);camera.updateMatrixWorld(true);
    const hand=root.getObjectByName('armMesh'), socket=root.getObjectByName('wpn');
    const item=socket.getObjectByName('weapon').children[0];
    const visible=[];
    root.traverseVisible(node=>{if(node.isMesh)visible.push(node)});
    const inFrame=mesh=>visible.includes(mesh)&&mesh.getVertexPosition(0,mesh.position.clone())
      .applyMatrix4(mesh.matrixWorld).project(camera).toArray().every(v=>Math.abs(v)<1);
    draw=[item.name,view.drawnClip,view.rig.data.base,hand.skeleton.bones[1]===socket,
      inFrame(hand),inFrame(item),socket.position.y,camera.aspect,canvas.clientWidth,canvas.clientHeight];
  };
  scene.renderPovLayers();
  return [currentTick,Number(selectedPlayer),view.wanted,draw];
};
window.playTick=t=>setTick(t,true);
`;
async function bundle(){
  return (await build({bundle:true,write:false,format:'iife',target:'es2022',
    stdin:{contents:read('frontend/src/main.ts')+hooks,loader:'ts',resolveDir:process.cwd()+'/frontend/src'},
    loader:{'.css':'empty'},alias:{$lib:process.cwd()+'/src/lib'},plugins:[{name:'noGPU',setup(b){
      b.onLoad({filter:/ReplayScene\.ts$/},args=>({contents:stub+read(args.path).replace('new WebGLRenderer(', 'new NoDraw('),loader:'ts'}));
    }}]})).outputFiles[0].text;
}

async function test(browser,js,width,height,a){
  const page=await browser.newPage({viewport:{width,height},offline:true}), b=1-a;
  const host='http://127.0.0.1:9175', map_key='v4-'+'2'.repeat(20),identity='v4-'+'1'.repeat(20);
  const old=Promise.withResolvers(), plan=Promise.withResolvers(), calls=[], errors=[];
  const items=labels.map((name,i)=>({kind:'pov',key:name.toLowerCase(),names:[name],
    status:i===2?'missing':'ready',selectable:i===2}));
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/*',async route=>{
    const req=route.request(),path=req.url().slice(host.length);
    if(path==='/')return route.fulfill({contentType:'text/html',body:`<style>body{margin:0}iframe{border:none;width:100vw;height:100vh}</style>
      <script>onmessage=e=>{if(e.data.type==='replay-ready')e.source.postMessage({type:'replay-visible',session:'1',visible:true},location.origin)}</script>
      <iframe id="viewerFrame" src="/3d-viewer/?session=1&demo=test"></iframe>`});
    if(path.startsWith('/3d-viewer/?'))return route.fulfill({contentType:'text/html',body:html+'<script src="/viewer.js"></script>'});
    if(path==='/viewer.js')return route.fulfill({contentType:'text/javascript',body:js});
    if(path==='/api/3d-viewer/parse')return route.fulfill({body:pb,headers:{'X-VOD-Match-ID':'0123456789abcdef'}});
    if(path==='/api/3d-viewer/map')return route.fulfill({json:{status:'ready',url:'/test',cache_key:map_key}});
    if(path==='/api/3d-viewer/agents')return route.fulfill({json:{available:false,models:{},warnings:[]}});
    if(path==='/api/3d-viewer/asset-plan')return route.fulfill({json:{identity,items,auto_ready:true}});
    if(path==='/api/3d-viewer/viewmodel'){
      const d=req.postDataJSON();
      assert.equal(d.map_key,map_key);
      if(d.extract){
        assert.equal(d.identity,identity);assert.equal(d.weapon,'knife');
        await plan.promise;
        return route.fulfill({json:{...items[2],status:'ready',selectable:false}});
      }
      const i=labels.indexOf(d.weapon);
      calls.push(i);
      if(calls.length===3)return route.fulfill({status:404,json:{detail:'not ready'}});
      const base=calls.length===1?'/old/':'/new'+i+'/';
      const pose=y=>[20,2,-2,0,0,0,1,0,y,0,0,0,0,1];
      const idle={duration:1,frames:[pose(-4)]},draw={duration:1,frames:[pose(-4),pose(-2)]};
      return route.fulfill({json:{base,model:models[i],names:['hand','wpn'],clips:{idle,draw}}});
    }
    if(path==='/api/maps/de_test'||path.startsWith('/3d-viewer/equipment-icons/'))return route.fulfill({status:404});
    if(path.endsWith('.glb')){
      if(path==='/old/arms.glb')await old.promise;
      else if(!models.some((m,i)=>path==='/new'+i+'/arms.glb'||path==='/new'+i+'/'+m+'.glb'))errors.push(path);
      return route.fulfill({body:glb(path.split('/').at(-1).slice(0,-4))});
    }
    errors.push(path);return route.abort();
  });
  const automatic=page.waitForRequest(r=>r.url().endsWith('/viewmodel')&&r.postDataJSON().extract);
  await page.goto(host,{waitUntil:'domcontentloaded'});
  const p=page.frames()[1];
  const click=id=>p.evaluate(id=>document.getElementById(id).click(),id);
  const set=(id,v)=>p.evaluate(([id,v])=>{const el=document.getElementById(id);el.value=String(v);el.dispatchEvent(new Event(id==='tick'?'input':'change'))},[id,v]);
  const capture=()=>p.evaluate(()=>window.capture());
  const loaded=async i=>{
    await p.waitForFunction(model=>view.rig?.data.model===model||!view.pending,models[i]);
    const state=await p.evaluate(()=>[view.rig?.data.model,view.wanted,view.message.textContent]);
    assert.equal(state[0],models[i],JSON.stringify({state,calls,errors}));
  };
  const check=async(i,player,tick,clip,y)=>{
    await loaded(i);
    const [at,selected,wanted,draw]=await capture();
    assert.deepEqual([at,selected,wanted],[tick,player,labels[i]]);
    assert.deepEqual(draw.slice(0,6),[models[i],clip,'/new'+i+'/',true,true,true]);
    assert.ok(Math.abs(draw[6]-y*.0254)<1e-8);
    assert.ok(draw[8]>0 && draw[9]>0);
    assert.equal(draw[7],draw[8]/draw[9]);
    return draw;
  };
  await automatic;
  assert.deepEqual(await p.evaluate(()=>[innerWidth,innerHeight]),[width,height]);
  const first=page.waitForRequest(host+'/old/arms.glb');
  await set('tick',5);await set('player',a+1);await click('pov');await first;
  await set('player',b+1);await check(b,b+1,5,'draw',-4);
  await set('player',a+1);
  await p.waitForFunction(()=>view.pending===1 && view.message.textContent.includes('not ready'));
  assert.deepEqual(await capture(),[5,a+1,labels[a],null]);
  const visible=async value=>{
    await page.evaluate(visible=>document.querySelector('iframe').contentWindow.postMessage({
      type:'replay-visible',session:'1',visible},location.origin),value);
    await p.waitForFunction(v=>window.in3D()===v,value);
  };
  if(a===1)await visible(false);
  plan.resolve();
  await p.waitForFunction(()=>!document.getElementById('asset-controls').disabled);
  if(a===1){
    assert.equal(await p.evaluate(()=>view.pending),1);
    assert.deepEqual(calls,[a,b,a]);
    await visible(true);
  }
  await check(a,a+1,5,'draw',-4);
  await set('player',b+1);old.resolve();await p.waitForFunction(()=>!view.pending);
  await check(b,b+1,5,'draw',-4);
  await set('player',a+1);await p.evaluate(()=>window.playTick(9));
  const played=await check(a,a+1,9,'draw',-3.875);
  await set('tick',13);assert.deepEqual(await capture(),[13,a+1,'',null]);
  await set('tick',9);assert.deepEqual(await capture().then(v=>v[3]),played);
  await click('free');assert.equal((await capture())[3],null);
  await set('round',2);await click('pov');
  await check(2,a+1,33,'idle',-4);
  await set('tick',37);await check(a,a+1,37,'draw',-4);
  // The knife displaced B from the two-rig cache. A is reused, B must reload.
  assert.deepEqual(calls,[a,b,a,a,2]);
  await set('player',b+1);await check(b,b+1,37,'draw',-4);
  assert.deepEqual(calls,[a,b,a,a,2,b]);
  assert.deepEqual(errors,[]);
  console.log(width,height,labels[a],calls.map(i=>labels[i]),'PASS');
  await page.close();
}
(async()=>{
 const js=await bundle(), browser=await chromium.launch({executablePath:process.env.CHROME_BIN||'/usr/bin/chromium',
   args:['--disable-gpu','--disable-webgl','--disable-background-networking']});
 try{await test(browser,js,1366,768,0);await test(browser,js,1920,1080,1)}
 finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
