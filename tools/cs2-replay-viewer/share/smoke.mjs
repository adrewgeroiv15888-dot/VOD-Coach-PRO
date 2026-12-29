// Local-only browser test. No remote URL option.
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import assert from 'node:assert/strict';
import {chromium} from 'playwright-core';
const root='http://127.0.0.1:8787';
const dir=process.argv[2],windows=process.argv.includes('--windows');
const browser=await chromium.launch({executablePath:process.env.CHROMIUM || '/usr/bin/chromium',
 args:['--enable-unsafe-swiftshader','--use-angle=swiftshader','--disable-background-networking']});
try{
 const make=async()=>{
   const context=await browser.newContext({viewport:{width:800,height:540}});
   const p=await context.newPage();
   p.setDefaultTimeout(9000);
   await p.route('**/*',r=>new URL(r.request().url()).origin===root?r.continue():r.abort());
   p.on('pageerror',e=>console.error(e.message.slice(0,100)));
   p.on('response',r=>console.log(new URL(r.url()).pathname.split('/').at(-1),r.status()));
   return p;
 };
 const a=await make(),g=await make();
 await a.goto(root);
 await a.fill('#credential',readFileSync(join(dir,'one'),'utf8'));
 await a.click('#login');
 await a.setInputFiles('#prepared',join(dir,'fixture.zqr'));
 if(windows)await a.check('#windows');
 await a.check('#consent');await a.click('#send');
 await a.waitForFunction(()=>document.querySelector('#owner-status').textContent.includes('Создайте ссылку.')||document.querySelector('#owner-status').textContent.startsWith('Матч сохранён'));
 await a.getByText('Создать ссылку').first().click();
 await a.waitForFunction(()=>document.querySelector('#link').value);
 const url=await a.inputValue('#link');
 assert(url.startsWith(root+'/#'));
 await g.goto(url);
 assert.equal(g.url(),root+'/');
 await g.click('#open');
 try{await g.waitForSelector('#controls')}catch(e){console.error(await g.textContent('#status'));throw e}
 console.log(await g.evaluate(()=>{
   const gl=document.querySelector('#scene').getContext('webgl2');
   return gl.getParameter(gl.getExtension('WEBGL_debug_renderer_info').UNMASKED_RENDERER_WEBGL);
 }));
 await g.selectOption('#round','1');await g.selectOption('#player','2');
 await g.click('#mode');await g.click('#play');
 await g.waitForFunction(()=>Number(document.querySelector('#tick').value)>196);
 await g.evaluate(()=>{const e=document.querySelector('#tick');e.value='248';e.dispatchEvent(new Event('input'))});
 await g.click('#mode');assert.equal(await g.inputValue('#tick'),'248');
 assert.equal(await g.inputValue('#player'),'2');
 if(windows){
   const seek=async tick=>{
     await g.evaluate(t=>{const e=document.querySelector('#tick');e.value=t;e.dispatchEvent(new Event('input'))},tick);
     await g.waitForFunction(()=>!document.querySelector('main').classList.contains('waiting'));
     assert.equal(await g.inputValue('#tick'),String(tick));
     assert.equal(await g.inputValue('#player'),'2');
   };
   await seek(15300);await g.click('#mode');await seek(7000);await seek(248);
   await g.click('#mode');
 }
 let reads=0;
 g.on('request',req=>{if(new URL(req.url()).pathname==='/private/scene')reads++});
 await g.goto('about:blank');await g.goto(url);await g.click('#open-flat');await g.waitForSelector('#flat');
 assert.equal(reads,0);
 assert.equal(await g.locator('#flat').evaluate(e=>e.getContext('2d').getImageData(0,0,e.width,e.height).data.some(x=>x)),true);
 await a.getByText('Отозвать все').first().click();
 await a.waitForFunction(()=>!document.querySelector('#history').textContent.includes('Отозвать все'));
 await g.goto('about:blank');await g.goto(url);await g.click('#open');
 await g.getByText(/Ссылка недоступна/).waitFor();
 console.log('PASS');
}finally{await browser.close()}
