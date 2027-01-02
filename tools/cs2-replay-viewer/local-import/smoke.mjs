// Test operator-supplied local file against a native projection. Never print identities.
import {chromium} from 'playwright-core';
import assert from 'node:assert/strict';
import {readFileSync,existsSync} from 'node:fs';
import {createHash} from 'node:crypto';
const [file,ref,standalone]=process.argv.slice(2);
const browser=await chromium.launch({executablePath:process.env.CHROMIUM||'/usr/bin/chromium',args:['--disable-dev-shm-usage','--enable-unsafe-swiftshader']});
try {
 const p=await browser.newPage({viewport:{width:1366,height:768},serviceWorkers:'block'});
 const unexpected=[];
 await p.route('**/*',route=>{
   const r=route.request();
   if(standalone && r.url()===standalone)return route.continue();
   if(!standalone && r.method()==='GET' && /^http:\/\/127\.0\.0\.1:8745\/(index.html|worker.js|wasm_exec.js|parser.wasm|app.js|review.css|local.css|favicon.ico)?$/.test(r.url()))return route.continue();
   unexpected.push(r.method());return route.abort();
 });
 await p.addInitScript(()=>{
   window.glContexts=new Set();
   const original=HTMLCanvasElement.prototype.getContext;
   HTMLCanvasElement.prototype.getContext=function(...args){
     const result=original.apply(this,args);
     if(args[0]==='webgl2'&&result)window.glContexts.add(result);
     return result;
   };
   window.Worker=class extends Worker{
     constructor(...args){
       super(...args);
       const start=performance.now(),elapsed=()=>Math.round(performance.now()-start);
       const stages=window.importStages={};
       this.addEventListener('message',({data})=>{
         // Percent measures input consumption interleaved with parsing, not CPU time.
         if([0,25,50,75,100].includes(data.percent))stages['read'+data.percent]=elapsed();
         if(data.packing)stages.packing=elapsed();
         if(data.frames){
           window.output=data;
           stages.message=elapsed();
           requestAnimationFrame(()=>{stages.raf=elapsed()});
         }
       });
     }
   };
 });
 await p.goto(standalone||'http://127.0.0.1:8745/');
 if(standalone)await p.context().setOffline(true);
 const input=p.locator('#file'),start=p.locator('#start');
 assert.ok(await start.isDisabled());
 await input.setInputFiles({name:'example.zq2',mimeType:'application/octet-stream',buffer:Buffer.from('x')});
 assert.equal(await start.innerText(),'Открыть ZQ2');
 assert.match(await p.innerText('#status'),/Открыть ZQ2/);
 await start.focus();
 await input.setInputFiles([]);
 assert.ok(await input.evaluate(e=>document.activeElement===e));
 assert.ok(await start.isDisabled());
 assert.match(await p.innerText('#status'),/Выберите локальный файл/);
 await input.setInputFiles({name:'invalid.dem',mimeType:'application/octet-stream',buffer:Buffer.from('bad')});
 await start.click();
 await p.waitForFunction(()=>document.querySelector('#start').disabled===false);
 assert.match(await p.innerText('#status'),/Source 2/);
 await input.setInputFiles(file);
 await start.focus();
 await p.keyboard.press('Enter');
 assert.ok(await p.locator('#stop').evaluate(e=>document.activeElement===e));
 assert.ok(await p.isVisible('#progress'));
 await p.keyboard.press('Enter');
 assert.ok(await start.evaluate(e=>document.activeElement===e));
 assert.ok(await p.isHidden('#progress'));
 assert.match(await p.innerText('#status'),/отменён/);
 const since=Date.now();
 await start.click();
 await p.waitForFunction(()=>!document.querySelector('#start').disabled,null,{timeout:610000});
 console.log('import ms',Date.now()-since,await p.innerText('#status'));
 assert.ok(await p.isVisible('#report'));
 await p.waitForFunction(()=>window.importStages.raf!==undefined);
 console.log('cumulative ms from worker creation',await p.evaluate(()=>window.importStages));
 const result=await p.evaluate(async()=>{
   const {frames,meta,memory}=window.output;
   const byID=new Map();
   const bytes=new Uint8Array(frames);
   for(let i=0;i<bytes.length;i+=20){
     const id=bytes[i+16];
     if(!byID.has(id))byID.set(id,[]);
     byID.get(id).push(i);
   }
   const ordered=new Uint8Array(bytes.length);
   let pos=0;
   for(const id of [...byID.keys()].sort((a,b)=>a-b)){
     for(const i of byID.get(id)){ordered.set(bytes.subarray(i,i+20),pos);pos+=20}
   }
   const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',ordered)),n=>n.toString(16).padStart(2,'0')).join('');
   return {hash,memory,meta};
 });
 const native=JSON.parse(readFileSync(ref+'.json'));
 assert.ok(JSON.stringify(native)===JSON.stringify(result.meta),'metadata differs');
 assert.equal(await p.locator('tbody tr').count(),native.Players.length);
 console.log('WASM bytes',result.memory,'rows',native.Players.length,'rounds',native.Rounds.length,await p.innerText('#score'));
 assert.equal(await p.locator('#outcomes button').count(),native.Rounds.length);
 await p.locator('#standings button').nth(1).click();
 const selected=await p.inputValue('#who');
 assert.ok(await p.evaluate(()=>document.querySelector('#focusName').textContent===
   document.querySelector('#standings [aria-pressed=true]').textContent));
 await p.locator('#outcomes button').nth(7).click();
 assert.equal(await p.inputValue('#round'),'7');
 assert.equal(await p.inputValue('#who'),selected);
 const {Start,Live,End}=native.Rounds[7];
 const earliest=Live>Start&&Live<End?Live:Start;
 assert.equal(+await p.inputValue('#seek'),earliest);
 assert.equal(+await p.getAttribute('#seek','min'),earliest);
 await p.locator('#seek').press('End');
 await p.locator('#seek').press('Home');
 assert.equal(+await p.inputValue('#seek'),earliest);
 assert.equal(await p.textContent('#fragmentTime'),'0:00,000');
 assert.doesNotMatch(await p.getAttribute('#seek','aria-valuetext'),/тик/i);
 await p.click('#showStats');
 assert.equal(await p.locator('#metrics b').count(),5);
 assert.equal(await p.inputValue('#who'),selected);
 if(await p.locator('#roundStats button').count()){
   await p.locator('#roundStats button').first().click();
   assert.equal(await p.inputValue('#round'),'0');
   await p.locator('#roundStats button').nth(7).click();
   assert.equal(await p.inputValue('#round'),'7');
   assert.equal(await p.inputValue('#who'),selected);
 }
 await p.click('#showWeapons');
 const firstEvent=p.locator('#weaponEvents button:enabled').first();
 if(await firstEvent.count()){
   const tick=Number(await firstEvent.getAttribute('data-tick'));
   const target=await firstEvent.getAttribute('data-round');
   await p.selectOption('#linkMode','space');
   await firstEvent.click();
   assert.ok(await p.isVisible('#space'));
   assert.equal(await p.inputValue('#round'),target);
   assert.equal(+await p.inputValue('#seek'),tick);
   assert.equal(await p.inputValue('#who'),selected);
   assert.equal(await p.textContent('#play'),'Пуск');
   await p.click('#expandReplay');
   await p.click('#backToEvent');
   assert.ok(await firstEvent.evaluate(b=>b===document.activeElement));
   await p.selectOption('#linkMode','flat');
   await firstEvent.click();
   assert.ok(await p.isHidden('#space'));
   assert.equal(await p.inputValue('#round'),target);
   assert.equal(+await p.inputValue('#seek'),tick);
   assert.equal(await p.inputValue('#who'),selected);
   await p.locator('#outcomes button').nth(7).click();
 }
 await p.click('#showUtility');
 const utility=p.locator('#utilityEvents button:enabled').first();
 if(await utility.count()){
   const tick=Number(await utility.getAttribute('data-tick'));
   const target=await utility.getAttribute('data-round');
   await utility.click();
   assert.equal(await p.inputValue('#round'),target);
   assert.equal(+await p.inputValue('#seek'),tick);
   assert.equal(await p.inputValue('#who'),selected);
   assert.equal(await p.isVisible('#space'),false);
   await p.locator('#outcomes button').nth(7).click();
 }
 await p.click('#showTactics');
 const opening=p.locator('#tacticList button:enabled').first();
 if(await opening.count()){
   const tick=Number(await opening.getAttribute('data-tick'));
   await opening.click();
   assert.equal(+await p.inputValue('#seek'),tick);
   assert.equal(await p.inputValue('#who'),selected);
   assert.equal(await p.isVisible('#space'),false);
   await p.locator('#outcomes button').nth(7).click();
 }
 await p.click('#showEpisodes');
 const episode=p.locator('#episodeList section').first();
 if(await episode.count()){
   const event=episode.locator('button').first();
   const tick=await event.getAttribute('data-tick');
   await event.click();
   assert.equal(await p.inputValue('#round'),await episode.getAttribute('data-round'));
   assert.equal(await p.inputValue('#seek'),tick);
   assert.equal(await p.inputValue('#who'),selected);
   assert.equal(await p.textContent('#play'),'Пуск');
   assert.equal(await p.isVisible('#space'),false);
   await p.locator('#outcomes button').nth(7).click();
 }
 await p.click('#showOverview');
 await p.click('#play');await p.waitForTimeout(300);await p.click('#play');
 assert.ok(+await p.inputValue('#seek')>native.Rounds[7].Live);
 assert.ok(await p.evaluate(()=>{const c=document.querySelector('canvas');return c.getContext('2d').getImageData(0,0,c.width,c.height).data.some(x=>x)}));
 await p.selectOption('#who','2');await p.selectOption('#speed','2');
 const state=()=>p.evaluate(()=>['round','who','seek','speed'].map(id=>document.getElementById(id).value));
 const before=await state();
 const slots=()=>p.locator('.roster button').evaluateAll(nodes=>nodes.map(n=>n.dataset.slot));
 const order=await slots();
 assert.equal(new Set(order).size,native.Players.length);
 const choose=async(slot,key)=>{
   const button=p.locator('.roster [data-slot="'+slot+'"]');
   await button.press(key);
   assert.equal(await button.getAttribute('aria-pressed'),'true');
   assert.deepEqual(await state(),[before[0],slot,before[2],before[3]]);
   assert.deepEqual(await slots(),order);
 };
 await choose('1','Enter');
 await choose('2','Space');
 assert.ok(await p.evaluate(()=>['#replayView','#ctRoster','#tRoster'].every(selector=>{
   const node=document.querySelector(selector);
   return node.scrollWidth<=node.clientWidth+1;
 })));
 for(let i=0;i<2;i++){
   await p.click('#mode');assert.ok(await p.isVisible('#space'));
   assert.ok(await p.isVisible('#ctRoster')&&await p.isVisible('#tRoster'));
   assert.deepEqual(await state(),before);
   await p.click('#mode');assert.deepEqual(await state(),before);
   assert.ok(await p.isVisible('#ctRoster'));
 }
 assert.equal(await p.evaluate(()=>window.glContexts.size),1);
 await p.selectOption('#round','0');
 assert.ok(await p.isVisible('#save'));
 const info=await p.evaluate(()=>{const {blob,...info}=window.output.archive;return info});
 console.log(info);
 p.once('dialog',d=>d.accept());
 const [download]=await Promise.all([p.waitForEvent('download'),p.click('#save')]);
 const bytes=readFileSync(await download.path());
 const sha=data=>createHash('sha256').update(data).digest('hex');
 assert.equal(sha(bytes),info.sha);
 assert.equal(sha(bytes.subarray(0,info.index)),info.root);
 await download.delete();
 if(existsSync(ref+'.summary')){
   const expected=JSON.parse(readFileSync(ref+'.summary'));
   for(const key of ['rawRoot','parts','kills','bombs','rounds','frames','raw','complexity'])assert.equal(info[key],expected[key],key);
   console.log('identical compressed archive',info.sha===expected.sha);
 }
 assert.equal(unexpected.length,0);
 const b=readFileSync(ref+'.bin'),hash=createHash('sha256');
 for(let id=0;id<=native.Players.length;id++)for(let i=0;i<b.length;i+=20)if(b[i+16]===id)hash.update(b.subarray(i,i+20));
 assert.equal(result.hash,hash.digest('hex'));
 console.log('PASS per-player frames, metadata, 2D and local-only requests');
}finally{await browser.close()}
