// Node 24, local HTTP only. Run on a fresh output of build.py.
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {readFile,readdir} from 'node:fs/promises';
import {resolve} from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {execFileSync} from 'node:child_process';
import {createRequire} from 'node:module';
import {fixture,sha} from './fixture.mjs';

const {chromium}=createRequire(import.meta.url)('playwright');
// Generate the existing two-round canary in memory. No replay file argument.
const {buildSync}=createRequire(new URL('../frontend/package.json',import.meta.url))('esbuild');
const {outputFiles}=buildSync({entryPoints:[fileURLToPath(new URL('../local-import/launch-fixture.mjs',import.meta.url))],
  platform:'node',format:'esm',bundle:true,write:false});
const replay=execFileSync(process.execPath,['--input-type=module'],{input:outputFiles[0].contents});
const dir=resolve(process.argv[2]);
assert.deepEqual((await readdir(dir)).sort(),['assets','entry.mjs','private-replay','share']);
for(const [folder,name] of [['assets','shell.bin'],['private-replay','gate.mjs'],['share','access-jwt.mjs']]){
  assert.deepEqual(await readdir(resolve(dir,folder)),[name]);
}
const page=await readFile(new URL('../local-import/dist/Replay-Local.html',import.meta.url));
const asset=await readFile(resolve(dir,'assets/shell.bin'));
assert.ok(asset.equals(page));
const {default:worker}=await import(pathToFileURL(resolve(dir,'entry.mjs')));
const f=fixture(),host=f.env.REPLAY_HOST;
let identity,reads=0,corrupt=false,requests=0;
const env={...f.env,ASSETS:{fetch(req){
  reads++;
  assert.equal(req.url,'https://assets.invalid/shell.bin');
  assert.deepEqual([...req.headers],[]);
  const bytes=Buffer.from(asset);
  if(corrupt)bytes[bytes.length-1]^=1;
  return new Response(bytes);
}}};
// Only the test process controls identity. The client cannot select a role.
// Emulate the HTTPS edge and assets binding, not Cloudflare login or routing.
const server=createServer(async(req,res)=>{
  requests++;
  if(req.headers.host!==authority||!req.url.startsWith('/'))return res.writeHead(403).end();
  const headers=new Headers(req.headers);
  headers.set('Host',host);
  headers.delete('Cf-Access-Jwt-Assertion');
  if(identity)headers.set('Cf-Access-Jwt-Assertion',identity);
  const input=new Request('https://'+host+req.url,{method:req.method,headers});
  const out=await worker.fetch(input,env);
  res.writeHead(out.status,Object.fromEntries(out.headers));
  res.end(Buffer.from(await out.arrayBuffer()));
});
await new Promise(r=>server.listen(0,'127.0.0.1',r));
const authority='127.0.0.1:'+server.address().port,url='http://'+authority+'/';
let browser;
try{
  async function check(expected,path='',options={}){
    const res=await fetch(url+path,{redirect:'manual',...options});
    assert.equal(res.status,expected);
    assert.match(res.headers.get('cache-control'),/no-store/);
    assert.equal(res.headers.get('access-control-allow-origin'),null);
    const bytes=Buffer.from(await res.arrayBuffer());
    if(expected===200&&options.method!=='HEAD')assert.ok(bytes.equals(page));
    else assert.equal(bytes.length,0);
  }
  for(const token of [null,f.guest,f.wrongAudience,f.expired,f.wrongIssuer]){
    identity=token;
    await check(403);
  }
  identity=f.owner;
  for(const path of ['shell.bin','assets/shell.bin','Replay-Local.html','?cache=1','api','entry.mjs'])await check(403,path);
  await check(403,'',{method:'POST',body:'synthetic'});
  assert.equal(reads,0);
  corrupt=true;await check(503);corrupt=false;
  await check(200);await check(200,'',{method:'HEAD'});
  console.log('HTTP: 12 denied before asset, changed byte 503, GET/HEAD OK',page.length,sha(page));
  browser=await chromium.launch({executablePath:process.env.CHROMIUM,args:[
    '--disable-background-networking','--disable-sync','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1']});
  for(const [width,height] of [[1366,768],[1920,1080]]){
    const ctx=await browser.newContext({viewport:{width,height},serviceWorkers:'block'});
    const tab=await ctx.newPage();
    const failures=[];
    ctx.on('request',r=>{if(!r.url().startsWith('blob:')&&r.url()!==url)failures.push('request')});
    tab.on('pageerror',()=>failures.push('script'));
    tab.on('websocket',()=>failures.push('socket'));
    await tab.addInitScript(()=>{window.violations=0;addEventListener('securitypolicyviolation',()=>window.violations++)});
    identity=f.owner;
    const before=requests;
    const res=await tab.goto(url,{waitUntil:'networkidle'});
    assert.equal(res.status(),200);
    assert.ok((await res.body()).equals(page));
    const csp=res.headers()['content-security-policy'];
    for(const rule of ["default-src 'none'","worker-src blob:","connect-src blob:","frame-ancestors 'none'","form-action 'none'"])assert.ok(csp.includes(rule));
    const start=requests;
    assert.equal(start-before,1);
    identity=null;
    await tab.setInputFiles('#file',{name:'synthetic.zq2',mimeType:'application/octet-stream',buffer:replay});
    await tab.click('#start');
    await tab.waitForSelector('#report:visible');
    await tab.selectOption('#analysisPlayer','3');
    await tab.click('#openFlat');
    await tab.selectOption('#round','1');
    assert.equal(await tab.inputValue('#who'),'3');
    assert.equal(await tab.inputValue('#seek'),'145');
    await tab.keyboard.press('Escape');
    await tab.setInputFiles('#file',{name:'test.dem',mimeType:'application/octet-stream',buffer:Buffer.from('invalid')});
    await tab.click('#start');
    await tab.waitForSelector('#stop:disabled');
    assert.match(await tab.innerText('#status'),/Нужен Source 2 DEM.*предыдущий/);
    await tab.waitForTimeout(300);
    assert.ok(await tab.evaluate(async()=>!window.violations&&document.documentElement.scrollWidth<=innerWidth&&
      !localStorage.length&&!sessionStorage.length&&!(await indexedDB.databases()).length&&!(await caches.keys()).length));
    assert.equal(requests,start);
    assert.deepEqual(failures,[]);
    await ctx.close();
    console.log(width,height,'synthetic ZQ2 + bad DEM OK, zero post-selection HTTP/storage/CSP errors');
  }
}finally{
  await browser?.close();
  server.close();
  server.closeAllConnections();
}
