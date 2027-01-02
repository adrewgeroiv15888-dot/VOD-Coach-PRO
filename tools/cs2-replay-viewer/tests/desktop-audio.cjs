// Run from tools/cs2-replay-viewer with playwright-core and Chromium available.
const {chromium}=require('playwright-core'),{readFileSync}=require('node:fs'),assert=require('node:assert/strict');
const esbuild=require(process.cwd()+'/frontend/node_modules/esbuild');
const read=file=>readFileSync(file,'utf8');
const html=read('frontend/index.html').replace(/<script[^>]*>[\s\S]*?<\/script>/g,'').replace(/<link [^>]*>/g,'');
// Constant calibration PCM, never sent to speakers. Distinct levels catch swapped keys.
function pcm(level){
 const wav=Buffer.alloc(44+96000*2);
 wav.write('RIFF');wav.writeUInt32LE(wav.length-8,4);wav.write('WAVEfmt ',8);
 wav.writeUInt32LE(16,16);wav.writeUInt16LE(1,20);wav.writeUInt16LE(1,22);
 wav.writeUInt32LE(48000,24);wav.writeUInt32LE(96000,28);wav.writeUInt16LE(2,32);
 wav.writeUInt16LE(16,34);wav.write('data',36);wav.writeUInt32LE(wav.length-44,40);
 for(let i=44;i<wav.length;i+=2)wav.writeInt16LE(level,i);
 return {pcm:wav.toString('base64')};
}
// Bundle the desktop entry with a renderer double. No WebGL, files or network.
const scene=`
 import {hudTimeline} from '$lib/replay/hud-clock';
 export class ReplayScene {
   portableModels(){return ''}
   assetReport=[]; profile={record(){},interrupt(){}}; viewModel={resetReplay(){},portableStatus(){return ''},
     missingQuickRig(){return false},retry(){},retryMissing(){}};
   loaded=false;
   modelState(){return {ct:this.loaded,t:this.loaded,fallback:0}}
   loadPlayerModels(){this.loaded=true;return this.modelState()}
   hudAt(){return {clock:{phase:'unknown',label:'',time:'—'}}}
   mapLightingReport(){return ''} agentCoverage(){return ''} diagnostics(){return ''}
   setPlayerSelectHandler(){} setRendering(){} setTick(){} resetHudTimeline(){}
   setReplay(r){this.hudAt=hudTimeline(r.rounds,r.bombs,r.header.tickRate)}
   setAnalysisMode(){} setAnalysisOverlays(){} setSightSettings(){} setPlayerEquipmentSettings(){}
   setDroppedEquipmentSettings(){} loadMap(){} dispose(){}
 }`;
const hooks=`
 // Observe both channels at the destination, then replace speaker output with silence.
 const connect=AudioNode.prototype.connect;
 let taps;
 AudioNode.prototype.connect=function(dest,...args){
  if(dest!==this.context.destination)return connect.call(this,dest,...args);
  const ctx=this.context;
  if(!taps){
   const split=ctx.createChannelSplitter(2),silent=ctx.createGain();
   silent.gain.value=0;connect.call(silent,dest);
   taps=[0,1].map(i=>{const a=ctx.createAnalyser();a.fftSize=1024;split.connect(a,i);a.connect(silent);return a});
   taps.split=split;
  }
  return connect.call(this,taps.split);
 };
 window.drive=(tick,player=null)=>{selectedPlayer=player;advanceAudio(tick)};
 window.read=()=>[startedEffects,activeSounds.size,...taps.map(a=>{
   const data=new Float32Array(a.fftSize);a.getFloatTimeDomainData(data);
   return Math.sqrt(data.reduce((sum,x)=>sum+x*x,0)/data.length);
 })];
 window.ready=()=>cachedEffects.samples.size===3;
 window.stopAll=pausePlayback;
 window.refresh=restoreEffects;
 window.checkPlan=()=>readPlan(actions.signal);
 window.manualCount=()=>samples.size;
 window.snapshot=()=>[...cachedEffects.samples.keys()];
`;
async function bundle(instrument=hooks){
 const result=await esbuild.build({bundle:true,write:false,format:'iife',target:'es2022',
   stdin:{contents:read('frontend/src/main.ts')+instrument,loader:'ts',resolveDir:process.cwd()+'/frontend/src'},
   alias:{$lib:process.cwd()+'/src/lib'},loader:{'.css':'empty'},
   plugins:[{name:'fixture',setup(build){
     build.onLoad({filter:/ReplayScene\.ts$/},()=>({contents:scene,resolveDir:process.cwd()+'/frontend/src'}));
   }}]});
 return result.outputFiles[0].text;
}
function fixture(mapName='de_test'){
 const {create,toBinary}=require(process.cwd()+'/node_modules/@bufbuild/protobuf');
 const {ReplayDataSchema}=require('../src/lib/types/replay/replay_pb.ts');
 return Buffer.from(toBinary(ReplayDataSchema,create(ReplayDataSchema,{
   header:{mapName,tickRate:64,totalTicks:100},
   players:[{steamId:1n,name:'Test'},{steamId:2n,name:'Listener'}],rounds:[{roundNumber:1,startTick:1,freezetimeEndTick:2,endTick:100}],
   frames:[{steamId:1n,tick:1,weapon:'Glock-18',isAlive:true},{steamId:1n,tick:5,weapon:'USP-S',isAlive:true,onGround:true},
     {steamId:1n,tick:24,weapon:'USP-S',isAlive:true,onGround:true},{steamId:2n,tick:1,y:900,isAlive:true}],
   nades:[{nadeType:'hegrenade',detonationTick:10,effectRadius:240}],
   // The jump supersedes the last grounded sample, even if the step arrives first in the PB.
   noises:[...['shooting','shooting','footstep','running','footstep','jump']
     .map((noiseType,i)=>({noiseType,tick:[2,6,7,8,9,8][i],steamId:1n})),
     ...Array.from({length:12},(_,i)=>({noiseType:'weapon_reload',tick:17+i,steamId:1n})),
     {noiseType:'footstep',tick:29,steamId:1n}]
 })));
}
async function test(browser,js,width,height,partial=false){
 const page=await browser.newPage({viewport:{width,height},offline:true});
 const host='http://127.0.0.1:9175',id='0123456789abcdef',calls=[],unexpected=[];
 const identity='v4-'+'1'.repeat(20),map_key='v4-'+'2'.repeat(20);
 const items=['glock-18','usp-s','glock','usps','step','hegrenade'].map((key,i)=>({
   kind:i<2?'pov':'effect',names:[key],key,status:'missing',selectable:true}));
 let keys,reads=0,revision=identity;
 const resume=Promise.withResolvers(), next=Promise.withResolvers(), batches=[];
 if(partial)Object.assign(items[2],{status:'ready',selectable:false});
 page.on('pageerror',e=>{console.error(e);unexpected.push(e.message)});
 await page.route('**/*',async route=>{
   const req=route.request(),path=req.url().slice(host.length);
   const data=req.postDataJSON();
   if(path==='/')return route.fulfill({contentType:'text/html',body:`<style>body{margin:0}iframe{border:none;width:100vw;height:100vh}</style>
     <script>onmessage=e=>{if(e.data.type==='replay-ready')e.source.postMessage({type:'replay-visible',session:'1',visible:true},location.origin)}</script>
     <iframe id="viewerFrame" src="/3d-viewer/?session=1&demo=test"></iframe>`});
   if(path.startsWith('/3d-viewer/?'))return route.fulfill({contentType:'text/html',body:html+'<script src="/viewer.js"></script>'});
   if(path==='/viewer.js')return route.fulfill({contentType:'text/javascript',body:js});
   if(path==='/api/3d-viewer/parse')return route.fulfill({body:fixture(),headers:{'X-VOD-Match-ID':id}});
   if(path==='/api/3d-viewer/map')return route.fulfill({json:{status:'ready',url:'/test',cache_key:map_key}});
   if(path==='/api/3d-viewer/agents'){
     if(!data.extract)return route.fulfill({json:{available:false,models:{},warnings:[]}});
     assert.equal(data.identity,identity);assert.equal(data.map_key,map_key);calls.push('agents');
     return route.fulfill({json:{models:{ct:'ct',t:'t'},warnings:[]}});
   }
   if(path==='/api/3d-viewer/asset-plan'){
     assert.deepEqual(data.effects,['glock','usps','step','hegrenade','reload']);
     assert.deepEqual(data.weapons,['Glock-18','USP-S']);
     return route.fulfill({json:{identity:revision,items,auto_ready:true}});
   }
   if(['/api/3d-viewer/effect','/api/3d-viewer/viewmodel'].includes(path)&&data.extract){
     assert.equal(data.identity,identity);assert.equal(data.map_key,map_key);calls.push(data.weapon);
     if(partial&&data.weapon==='usps')await resume.promise;
     if(partial&&data.weapon==='hegrenade'){
       await next.promise;
       return route.fulfill({status:422,json:{detail:'missing VSND'}});
     }
     return route.fulfill({json:{...items.find(x=>x.key===data.weapon),status:'ready',selectable:false}});
   }
   if(path==='/api/3d-viewer/effects/cache'){
     keys=data.keys;
     assert.equal(data.map_key,map_key);
     reads++;
     if(partial){
       batches.push(keys);
       const available=reads===1?{glock:{...pcm(8192),source:'glock_02'}}:{
         usps:{...pcm(4096),source:'usp_03'},step:{...pcm(16384),source:'representative'}};
       return route.fulfill({json:Object.fromEntries(keys.map(k=>[k,available[k]||'missing']))});
     }
     if(reads===2){
       await resume.promise;
       // Only one new WAV. One old key omitted, one malformed and one over budget.
       return route.fulfill({json:{glock:{pcm:'AA=='},usps:'limit',hegrenade:pcm(4096)}});
     }
     if(reads===3 || reads===5)return route.fulfill({status:reads===3?503:409,json:{}});

     return route.fulfill({json:{glock:pcm(8192),usps:pcm(4096),step:pcm(16384),hegrenade:'missing'}});
   }
   unexpected.push(path);return route.abort();
 });
 const exporting=key=>page.waitForRequest(r=>r.url().endsWith('/effect')&&r.postDataJSON().weapon===key,{timeout:8000});
 const waitForUsp=partial&&exporting('usps');
 await page.goto(host,{waitUntil:'domcontentloaded'});
 const p=page.frames()[1];
 const drive=(t,player)=>p.evaluate(([t,id])=>window.drive(t,id),[t,player]);
 const slide=(title,v)=>p.locator('input[title="'+title+'"]').evaluate((e,v)=>{e.value=v;e.dispatchEvent(new Event('input'))},v);
 const effects=v=>slide('Громкость игровых эффектов',v);
 async function expect(started,active,left,right=left){
   await p.waitForFunction(([n,count,l,r])=>{
     const [sources,playing,x,y]=window.read();
     return sources===n&&playing===count&&Math.abs(x-l)<0.00001&&Math.abs(y-r)<0.00001;
   },[started,active,left,right],{timeout:1800});
   console.log(width,await p.evaluate(()=>window.read()));
 }
 if(partial){
   await waitForUsp;
   assert.equal(reads,0);
   const seek=t=>p.locator('#tick').evaluate((e,t)=>{e.value=t;e.dispatchEvent(new Event('input'))},t);
   await seek(1);
   await p.getByRole('button',{name:'Звук: выкл'}).click({timeout:3000});
   await p.waitForFunction(()=>window.snapshot().includes('glock'));
   await drive(2);await expect(1,1,.25*.22/Math.sqrt(2));
   await p.evaluate(()=>window.stopAll());
   await drive(6);await expect(1,0,0);
   const delayed=exporting('hegrenade');
   resume.resolve();await delayed;
   // Both samples were published, but the final unrelated export is still blocked.
   await p.waitForFunction(()=>window.ready(),null,{timeout:3500}).catch(e=>{
     console.error('still blocked',calls,batches);throw e;
   });
   assert.deepEqual(calls,['agents','usps','step','glock-18','usp-s','hegrenade']);
   await p.evaluate(()=>document.getElementById('copy-support').onclick());
   const sources=await p.locator('#support-data').inputValue();
   assert.match(sources,/glock · WAV из кэша · из VPK · glock_02, вариант в матче неизвестен/);
   assert.match(sources,/usps · WAV из кэша · из VPK · usp_03, глушитель в матче не подтверждён/);
   assert.match(sources,/step · WAV из кэша · из VPK · пример шага, поверхность неизвестна/);
   await drive(6);await expect(1,0,0); // no backfill
   await effects(50);await slide('Громкость голосов',0);
   await drive(7);await drive(7);await expect(2,1,.5*.08/2/Math.sqrt(2));
   await seek(5);await expect(2,0,0);
   await drive(6,2n);await expect(3,1,0,.125*.22/4);
   await seek(6);await drive(6);await expect(3,0,0);
   await drive(70);await expect(3,0,0);
   next.resolve();
   await p.waitForFunction(()=>!document.getElementById('asset-controls').disabled);
   assert.equal(await p.locator('#tick').inputValue(),'6');
   assert.deepEqual(await p.evaluate(()=>window.snapshot()),['glock','usps','step']);
   assert.deepEqual(batches,[['glock','usps','step','hegrenade'],['usps'],['step']]);
   assert.deepEqual(unexpected,[]);
   console.log('partial',width,calls,batches);
   await page.close();
   return;
 }
 await p.waitForFunction(()=>document.querySelector('#prepare-progress').textContent.includes('6/6'),null,{timeout:6000})
   .catch(async e=>{console.error(calls,await p.locator('body').innerText().then(s=>s.slice(0,650)));throw e});
 assert.deepEqual(calls,['agents','glock','usps','step','glock-18','usp-s','hegrenade']);
 assert.equal(keys,undefined);
 await p.locator('#tick').evaluate(e=>{e.value='1';e.dispatchEvent(new Event('input'))});
 await p.getByRole('button',{name:'Звук: выкл'}).click({timeout:3000});
 await p.waitForFunction(()=>window.ready(),null,{timeout:3000});
 assert.deepEqual(keys,['glock','usps','step','hegrenade']);
 assert.ok(await p.evaluate(()=>[...document.querySelectorAll('.volume')].length===2&&
   [...document.querySelectorAll('.volume')].every(e=>e.getBoundingClientRect().right<=innerWidth&&e.getBoundingClientRect().bottom<=innerHeight)));
 const detail=async key=>{
   await p.locator('#asset-effect').selectOption(key,{force:true,timeout:2000});
   return p.locator('#effect-source').textContent();
 };
 assert.match(await detail('glock'),/glock · WAV из кэша · по ключу Glock/);
 assert.match(await detail('usps'),/глушитель не подтверждён/);
 assert.match(await detail('step'),/поверхность неизвестна/);
 assert.match(await detail('hegrenade'),/нет в кэше · без звука/);
 const glock=.25*.22/Math.sqrt(2);
 await drive(2);await expect(1,1,glock);
 await slide('Громкость голосов',0);await expect(1,1,glock);
 await effects(50);await expect(1,1,glock/2);
 await effects(0);await expect(1,1,0);
 await effects(100);await drive(2);await expect(1,1,glock);
 await p.evaluate(()=>window.stopAll());await expect(1,0,0);
 await drive(6);await expect(2,1,glock/2);
 await p.evaluate(()=>window.stopAll());await drive(7);await drive(8);await drive(9);await expect(3,1,.5*.08/Math.sqrt(2));
 await drive(1);await expect(3,0,0);
 // Rewind, listener 900 units away at hard right. A new cue also inherits the setting.
 await effects(50);await drive(2,2n);await expect(4,1,0,.25*.22/4);
 await p.locator('#speed').selectOption('4');await expect(4,1,0,.25*.22/4);
 await p.locator('#tick').evaluate(e=>{e.value='1';e.dispatchEvent(new Event('input'))});
 await expect(4,0,0);
 // Re-run the actual full preparation handler. Keep the second WAV response
 // pending while playing. A missed detonation must never play retroactively.
 const initialCalls=calls.length;
 const waiting=page.waitForRequest(host+'/api/3d-viewer/effects/cache',{timeout:12000});
 await p.evaluate(()=>{window.preparation=document.getElementById('plan-auto').onclick()});
 await waiting;
 await effects(100);
 await drive(2);await expect(5,1,glock);
 await p.evaluate(()=>window.stopAll());await drive(6);await expect(6,1,glock/2);
 await p.evaluate(()=>window.stopAll());await drive(7);await expect(7,1,.5*.08/Math.sqrt(2));
 await p.evaluate(()=>window.stopAll());await drive(10);await expect(7,0,0);
 resume.resolve();
 await p.evaluate(()=>window.preparation);
 assert.deepEqual(await p.evaluate(()=>window.snapshot()),['glock','usps','step','hegrenade']);
 assert.match(await detail('step'),/прежний WAV из памяти .нет ключа в ответе/);
 assert.match(await detail('glock'),/ошибка декодирования/);
 assert.match(await detail('usps'),/прежний WAV из памяти .лимит/);
 await p.evaluate(()=>document.getElementById('copy-support').onclick());
 const report=await p.locator('#support-data').inputValue();
 assert.match(report,/step · прежний WAV из памяти .нет ключа в ответе/);
 assert.doesNotMatch(report.split('запусков Web Audio').at(-1),/Glock-18|USP-S/);
 await drive(10);await expect(7,0,0);
 await drive(9);await drive(10);await expect(8,1,.125*.08/Math.sqrt(2));
 await drive(1);await expect(8,0,0);
 await p.evaluate(()=>window.refresh()); // transient read error
 await drive(2);await expect(9,1,glock);
 await p.evaluate(()=>window.stopAll());await drive(6);await expect(10,1,glock/2);
 await p.evaluate(()=>window.stopAll());await drive(7);await expect(11,1,.5*.08/Math.sqrt(2));
 revision='v4-'+'3'.repeat(20);
 await p.evaluate(()=>window.checkPlan());
 assert.deepEqual(await p.evaluate(()=>window.snapshot()),[]);
 await expect(11,0,0);
 await p.evaluate(()=>window.refresh());
 await drive(1);await drive(2);await expect(12,1,glock);
 // Twelve reloads have no sample. The grounded step at the end of the same
 // update must play once. A direct seek to that tick must stay silent.
 const seek=t=>p.locator('#tick').evaluate((e,t)=>{e.value=t;e.dispatchEvent(new Event('input'))},t);
 await seek(16);await drive(29);await drive(29);await expect(13,1,.5*.08/Math.sqrt(2));
 await p.evaluate(()=>window.stopAll());await seek(29);await drive(29);await expect(13,0,0);
 await p.evaluate(()=>window.refresh()); // installation conflict
 assert.deepEqual(await p.evaluate(()=>window.snapshot()),[]);
 await expect(13,0,0);
 await drive(1);await drive(2);await expect(13,0,0);
 assert.equal(await detail('step'),'step · WAV не загружен');
 await p.locator('input[accept=".wav"]').setInputFiles([
   {name:'Glock-18.wav',mimeType:'audio/wav',buffer:Buffer.from(pcm(4096).pcm,'base64')},
   {name:'private-custom.wav',mimeType:'audio/wav',buffer:Buffer.from(pcm(4096).pcm,'base64')}
 ]);
 await p.waitForFunction(()=>window.manualCount()===2);
 assert.match(await detail('glock'),/ручной WAV/);
 await p.evaluate(()=>document.getElementById('copy-support').onclick());
 const manual=await p.locator('#support-data').inputValue();
 assert.match(manual,/glock · ручной WAV/);
 assert.doesNotMatch(manual,/private|\.wav/i);
 await drive(1);await drive(2);await expect(14,1,glock/2);
 assert.equal(reads,5);
 assert.deepEqual(calls.slice(initialCalls),['agents',...items.map(i=>i.key)]);
 revision=identity;
 const beforeReopen=calls.length;
 // Recreate the desktop frame with a still-cold inventory. No automatic retry.
 await page.evaluate(()=>{document.getElementById('viewerFrame').src='/3d-viewer/?session=1&demo=test&again=1'});
 await p.waitForURL('**/*again=1');
 await p.waitForFunction(()=>!document.getElementById('prepare-inline').disabled &&
    document.getElementById('prepare-detail').textContent.includes('POV и WAV · 6'),null,{timeout:6000});
 assert.equal(calls.length,beforeReopen);
 assert.equal(reads,5);
 assert.deepEqual(unexpected,[]);
 await page.close();
}
module.exports={html,bundle,fixture};
if(require.main===module)(async()=>{const b=await chromium.launch({executablePath:process.env.CHROME_BIN||'/usr/bin/chromium',args:['--disable-gpu','--disable-webgl','--disable-background-networking','--mute-audio']});
try{const js=await bundle();for(const size of [[1366,768],[1920,1080]]){await test(b,js,...size,true);await test(b,js,...size)}}finally{await b.close()}})().catch(e=>{console.error(e);process.exitCode=1});
