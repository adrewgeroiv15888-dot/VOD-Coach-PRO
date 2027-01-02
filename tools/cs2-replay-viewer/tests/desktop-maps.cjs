// Run from tools/cs2-replay-viewer. Real desktop entry, offline transport and renderer double.
const {chromium}=require('playwright-core'),assert=require('node:assert/strict');
const {html,bundle,fixture}=require('./desktop-audio.cjs');

async function transitions(browser,js,width,height){
 const page=await browser.newPage({viewport:{width,height},offline:true});
 const host='http://127.0.0.1:9175', identity='v4-'+'1'.repeat(20);
 const a='0123456789abcdef', b='123456789abcdef0', requests=[],errors=[];
 let input,serial=0;
 page.on('pageerror',error=>errors.push(error.message));
 await page.route('**/*',async route=>{
   const req=route.request(),path=req.url().slice(host.length);
   if(path==='/')return route.fulfill({contentType:'text/html',body:`
    <style>body{margin:0}iframe{border:none;width:100vw;height:100vh}</style>
    <script>onmessage=e=>{if(e.data.type==='replay-ready')e.source.postMessage({type:'replay-visible',session:'1',visible:true},location.origin)}</script>
    <iframe id="viewerFrame"></iframe>`});
   if(path.startsWith('/3d-viewer/?'))return route.fulfill({contentType:'text/html',body:html+'<script src="/viewer.js"></script>'});
   if(path==='/viewer.js')return route.fulfill({contentType:'text/javascript',body:js});
   const {id,map,key,ready,verified,fail}=input,data=req.postDataJSON();
   if(path.endsWith('/parse'))return route.fulfill({body:fixture(map),headers:{'X-VOD-Match-ID':id}});
   assert.equal(data.map_name,map);
   if(path.endsWith('/map'))return route.fulfill({json:{status:'ready',url:'/maps/'+key,cache_key:key}});
   assert.equal(data.map_key,key);
   if(path.endsWith('/asset-plan'))return route.fulfill({json:{identity,items:[],auto_ready:verified}});
   if(path.endsWith('/agents')){
     if(data.extract){
       assert.equal(data.identity,identity);
       requests.push([id,key]);
       if(fail)return route.fulfill({status:409,json:{detail:'changed'}});
     }
     const available=ready||!!data.extract;
     return route.fulfill({json:{available,models:available?{ct:'ct',t:'t'}:{},warnings:[]}});
   }
   errors.push(path);return route.abort();
 });
 await page.goto(host);
 async function open(id,rev,ready,verified=true,fail=false){
   const key='v4-'+rev.repeat(20);
   input={id,map:id===a?'de_mirage':'de_dust2',key,ready,verified,fail};
   const url='/3d-viewer/?session=1&demo=test&n='+(++serial);
   await page.evaluate(url=>document.getElementById('viewerFrame').src=url,url);
   const frame=page.frames().find(f=>f.parentFrame());
   await frame.waitForURL(host+url);
   await frame.waitForFunction(()=>window.settled?.(),null,{timeout:6000});
   const text=await frame.locator('#prepare-state').textContent();
   console.log(width,serial,requests.length,text.includes('CT/T загружены'));
   return text.includes('CT/T загружены');
 }
 assert.ok(await open(a,'2',true));
 assert.ok(await open(b,'3',true));
 assert.equal(requests.length,0);
 assert.equal(await open(a,'2',false,false),false);
 assert.equal(requests.length,0);
 const restored=await open(a,'2',false);
 const changed=await open(a,'4',false);
 assert.ok(await open(a,'4',true));
 assert.equal(await open(b,'3',false,true,true),false);
 assert.equal(await open(b,'3',false),false);
 assert.deepEqual(errors,[]);
 assert.deepEqual(requests,[[a,'v4-'+'2'.repeat(20)],[a,'v4-'+'4'.repeat(20)],[b,'v4-'+'3'.repeat(20)]]);
 assert.ok(restored&&changed);
 await page.close();
}
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_BIN||'/usr/bin/chromium',
   args:['--disable-gpu','--disable-webgl','--disable-background-networking']});
 try{
   const js=await bundle('window.settled=()=>bridgeReady&&foreground&&!prepareBar.hidden&&!planCheck&&!controls.disabled&&!pendingPreparation;');
   for(const size of [[1366,768],[1920,1080]])await transitions(browser,js,...size);
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
