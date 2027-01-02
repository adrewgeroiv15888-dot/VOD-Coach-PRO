// Run in tools/cs2-replay-viewer with Chromium and playwright-core. No GPU.
const {chromium}=require('playwright-core'),fs=require('node:fs'),assert=require('node:assert/strict');
const root=process.cwd(),esbuild=require(root+'/frontend/node_modules/esbuild');
const html=fs.readFileSync('frontend/index.html','utf8').replace(/<script[^>]*>[\s\S]*?<\/script>/g,'').replace(/<link [^>]*>/g,'');
function fixture(){
 const {create,toBinary}=require(root+'/node_modules/@bufbuild/protobuf');
 const {ReplayDataSchema}=require('../src/lib/types/replay/replay_pb.ts');
 const rounds=[],frames=[];
 for(const start of [1,161]){
  rounds.push({roundNumber:rounds.length+1,startTick:start,freezetimeEndTick:start,endTick:start+159});
  for(let dt=0;dt<160;dt+=4){
   frames.push({steamId:1n,tick:start+dt,x:start+dt*3,y:dt*2,z:8,team:2,isAlive:true,onGround:true},
     {steamId:2n,tick:start+dt,x:-100,y:80,z:8,team:3,isAlive:true,onGround:true});
  }
 }
 return toBinary(ReplayDataSchema,create(ReplayDataSchema,{
   header:{mapName:'de_test',totalTicks:320,tickRate:64},rounds,frames,
   players:[{name:'A',steamId:1n},{name:'B',steamId:2n}]
 }));
}
// Keep ReplayScene, its real RAF, frame interpolation, HUD and desktop controls.
// Only replace the GPU sink and skip map assets. Observe submitted world transforms.
const hooks=`
 scene.loadMap=async()=>{};
 window.snapshot=()=>({tick:currentTick,round:activeRound,playing,drawn:window.lastDrawn,slider:Number(tickInput.value)});
 window.capture=()=>{
  const body=scene.playerVisuals.get(1n)?.body;
  if(body)window.lastDrawn={tick:scene.tick,x:body.position.z/.0254,y:body.position.x/.0254,visible:body.visible};
 };
 window.track=()=>replay.rounds.map(r=>replay.frames.filter(f=>f.steamId===1n&&f.tick>=r.startTick&&f.tick<=r.endTick).map(({tick,x,y})=>({tick,x,y})));
`;
async function bundle(){
 return (await esbuild.build({bundle:true,write:false,format:'iife',target:'es2022',
  stdin:{contents:fs.readFileSync('frontend/src/main.ts','utf8')+hooks,loader:'ts',resolveDir:root+'/frontend/src'},
  alias:{$lib:root+'/src/lib'},loader:{'.css':'empty'},
  plugins:[{name:'capture',setup(build){
   build.onLoad({filter:/ReplayScene\.ts$/},({path})=>({loader:'ts',contents:fs.readFileSync(path,'utf8').replace('new WebGLRenderer(', 'new window.DrawCapture(')}));
  }}]})).outputFiles[0].text;
}
async function run(browser,js,width,height,bytes){
 const page=await browser.newPage({viewport:{width,height},offline:true});
 const errors=[];page.on('pageerror',e=>{console.error(e.message.slice(0,130));errors.push(e)});
 await page.addInitScript(()=>{
  let now=1000,id=0;const queue=new Map();
  window.requestAnimationFrame=fn=>{queue.set(++id,fn);return id};
  window.pendingFrames=()=>queue.size;
  window.cancelAnimationFrame=n=>queue.delete(n);
  Object.defineProperty(performance,'now',{value:()=>now});
  window.step=ms=>{now+=ms;const jobs=[...queue.values()];queue.clear();for(const fn of jobs)fn(now);return snapshot()};
  window.DrawCapture=class{
   shadowMap={};info={reset(){},render:{},memory:{}};
   getContext(){return {getParameter(){return ''},getExtension(){},getContextAttributes(){return {}}}}
   setPixelRatio(){} setSize(){} dispose(){} forceContextLoss(){}
   render(world){if(world.isScene)window.capture?.()}
  };
 });
 await page.route('**/*',route=>{
  const path=new URL(route.request().url()).pathname;
  if(path==='/')return route.fulfill({body:html+'<script src="/app.js"></script>',contentType:'text/html'});
  if(path==='/app.js')return route.fulfill({body:js,contentType:'text/javascript'});
  if(path.endsWith('/parse'))return route.fulfill({body:bytes});
  if(path.endsWith('/map'))return route.fulfill({json:{status:'ready',url:'/local'}});
  return route.fulfill({json:{models:{},warnings:[],items:[]}});
 });
 await page.goto('http://127.0.0.1:9198/?demo=local');
 await page.waitForFunction(()=>window.track && document.querySelector('#loading').hidden,null,{polling:40,timeout:5000});
 await page.evaluate(()=>{
  const change=(id,value)=>{const e=document.getElementById(id);e.value=String(value);e.dispatchEvent(new Event(id==='tick'?'input':'change'))};
  const toggle=()=>document.getElementById('play').click();
  for(const [i,frames] of track().entries()){
   change('round',i+1);
   const start=frames[0].tick;
   change('tick',start);step(0);
   change('speed',1);toggle();
   let expected=start;
   function measure(ms,speed){
    expected+=ms*.064*speed;
    const {tick,drawn,round,slider}=step(ms);
    const a=frames.findLast(f=>f.tick<=expected+1e-7),b=frames.find(f=>f.tick>a.tick)??a;
    const t=(expected-a.tick)/(b.tick-a.tick||1);
    const err=Math.hypot(drawn.x-a.x-(b.x-a.x)*t,drawn.y-a.y-(b.y-a.y)*t);
    if(!drawn.visible||round!==i+1||Math.abs(tick-expected)>1e-6||Math.floor(tick)!==slider)throw Error('controller mismatch');
    if(Math.abs(tick-drawn.tick)>1e-6||err>1e-5)throw Error('submitted stale player pose');
   }
   for(const dt of [16,17,120,16,31,300,250,250])measure(dt,1);
   toggle();measure(500,0);
   change('tick',start);expected=start;measure(0,0);
   toggle();measure(250,1);change('speed',2);
   for(const dt of [20,100,5,125,250])measure(dt,2);
   toggle();measure(100,0);
  }
  // Natural boundary, then an explicit round switch during playback.
  change('round',1);change('tick',157);change('speed',1);toggle();
  const next=step(125);
  if(next.round!==2||next.drawn.tick!==165||Math.abs(next.drawn.x-173)>1e-5)throw Error('round boundary');
  change('round',1);
  const first=step(125);
  if(first.round!==1||first.drawn.tick!==9||Math.abs(first.drawn.x-25)>1e-5)throw Error('round selection');
  const hide=hidden=>{
   Object.defineProperty(document,'hidden',{configurable:true,value:hidden});
   document.dispatchEvent(new Event('visibilitychange'));
  };
  hide(true);
  if(pendingFrames()||step(5000).tick!==9||snapshot().playing)throw Error('hidden playback');
  hide(false);hide(false);
  if(pendingFrames()!==1||step(50).tick!==9)throw Error('duplicate or resumed playback');
  toggle();
  const resumed=step(125);
  if(resumed.tick!==17||resumed.drawn.tick!==17)throw Error('hidden time leaked');
 });
 assert.deepEqual(errors,[]);
 await page.close();
}
(async()=>{
 const js=await bundle(),browser=await chromium.launch({executablePath:process.env.CHROME_BIN||'/usr/bin/chromium',args:['--disable-gpu','--disable-webgl','--disable-background-networking']});
 try{for(const size of [[1366,768],[1920,1080]])await run(browser,js,...size,Buffer.from(fixture()))}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
