// Test operator-supplied local file against a native projection. Never print identities.
import {chromium} from 'playwright-core';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
const [file,ref,standalone]=process.argv.slice(2);
const browser=await chromium.launch({executablePath:process.env.CHROMIUM||'/usr/bin/chromium',args:['--disable-dev-shm-usage']});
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
   window.Worker=class extends Worker{
     constructor(...args){super(...args);this.addEventListener('message',({data})=>{
       if(data.frames)window.output=data;
     })}
   };
 });
 await p.goto(standalone||'http://127.0.0.1:8745/');
 if(standalone)await p.context().setOffline(true);
 const input=p.locator('#file'),start=p.locator('#start');
 await input.setInputFiles({name:'invalid.dem',mimeType:'application/octet-stream',buffer:Buffer.from('bad')});
 await start.click();
 await p.waitForFunction(()=>document.querySelector('#start').disabled===false);
 assert.match(await p.innerText('#status'),/Source 2/);
 await input.setInputFiles(file);
 await start.click();await p.click('#stop');
 assert.match(await p.innerText('#status'),/отменён/);
 const since=Date.now();
 await start.click();
 await p.waitForFunction(()=>!document.querySelector('#start').disabled,null,{timeout:610000});
 console.log('import ms',Date.now()-since,await p.innerText('#status'));
 assert.ok(await p.isVisible('#report'));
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
 await p.selectOption('#round','7');
 await p.click('#play');await p.waitForTimeout(300);await p.click('#play');
 assert.ok(+await p.inputValue('#seek')>native.Rounds[7].Live);
 assert.ok(await p.evaluate(()=>{const c=document.querySelector('canvas');return c.getContext('2d').getImageData(0,0,c.width,c.height).data.some(x=>x)}));
 await p.selectOption('#round','0');
 assert.equal(unexpected.length,0);
 const b=readFileSync(ref+'.bin'),hash=createHash('sha256');
 for(let id=0;id<=native.Players.length;id++)for(let i=0;i<b.length;i+=20)if(b[i+16]===id)hash.update(b.subarray(i,i+20));
 assert.equal(result.hash,hash.digest('hex'));
 console.log('PASS per-player frames, metadata, 2D and local-only requests');
}finally{await browser.close()}
