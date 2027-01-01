// Offline Chromium fault injection against the built v2 shell. No credentials or live requests.
import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import worker from '../worker.mjs';
const {chromium}=createRequire(import.meta.url)('playwright-core');
const origin='https://127.0.0.1:8792';
const html=readFileSync(new URL('./dist/index.html',import.meta.url),'utf8');
const files=new Map([['/',html]]);
for(const [,path] of html.matchAll(/"(\/assets\/index-[\w-]+\.(?:js|css))"/g))
  files.set(path,readFileSync(new URL('./dist'+path,import.meta.url)));
assert.equal(files.size,3);
const browser=await chromium.launch({executablePath:process.env.CHROMIUM||'/usr/bin/chromium'});
try{
  for(const fault of ['guest','owner','delay.js','delay.css','404.js','404.css','mime.js',
    'mixed.js','mixed.css','404.both','fresh']){
    const page=await browser.newPage({serviceWorkers:'block'});
    const requests=[],errors=[];
    page.on('pageerror',()=>errors.push('error'));
    const gate=Promise.withResolvers();
    let held=false;
    await page.route('**/*',async route=>{
      const url=new URL(route.request().url());
      const path=url.pathname;
      requests.push(path);
      if(url.origin!==origin||url.search||!files.has(path))return route.abort();
      const response=await worker.fetch(new Request(url),{ASSETS:{fetch:async()=>{
        const ext=path.split('.').pop();
        if(fault==='delay.'+ext){held=true;await gate.promise}
        if(fault==='404.'+ext||(fault==='404.both'&&path!=='/'))return new Response(null,{status:404});
        const mime=ext==='css'?'text/css':ext==='js'&&fault!=='mime.js'?'text/javascript':'text/html';
        // Still valid JS/CSS, including the v2 stylesheet marker, but different bytes.
        const body=fault==='mixed.'+ext?Buffer.concat([files.get(path),Buffer.from('\n/* other build */')]):files.get(path);
        return new Response(body,{headers:{'Content-Type':mime}});
      }}});
      assert.match(response.headers.get('cache-control'),/no-store/);
      await route.fulfill({status:response.status,headers:Object.fromEntries(response.headers),
        body:Buffer.from(await response.arrayBuffer())});
    });
    const owner=fault==='owner';
    const snapshot=()=>page.evaluate(()=>({
      ms:Math.round(performance.now()),fragment:!!location.hash,nav:!!document.querySelector('nav'),
      state:document.body.dataset.boot,visible:!!document.querySelector('#boot')?.offsetWidth,
      enabled:['open','open-flat'].every(id=>!document.getElementById(id).disabled)
    }));
    await page.goto(origin+'/'+(owner?'':'#'+'a'.repeat(64)),{waitUntil:'commit'});
    if(fault.startsWith('delay')){
      await page.waitForTimeout(3500);
      const before=await snapshot();
      console.log(fault,'held',before);
      gate.resolve();
      assert.ok(held&&!before.nav&&!before.enabled&&before.fragment);
      assert.equal(before.state,'loading');
    }
    await page.waitForLoadState('load',{timeout:10000});
    const s=await snapshot();
    console.log(fault,s);
    assert.deepEqual(requests.sort(),[...files.keys()].sort());
    if(/^(404|mime|mixed)/.test(fault)){
      assert.ok(!s.nav&&s.visible&&!s.enabled);
      assert.equal(s.state,fault.endsWith('css')?'failed':'loading');
      if(fault.endsWith('.js'))assert.ok(s.fragment);
      if(fault==='404.both'){
        assert.ok(s.fragment&&await page.locator('#pending').isHidden());
        assert.match(await page.innerText('#boot'),/30 секунд/);
      }
      if(fault==='404.js'){
        await page.locator('#timeout').waitFor({state:'visible',timeout:35000});
        const expired=await snapshot();
        assert.ok(expired.ms>=29900&&!expired.nav&&!expired.enabled&&expired.fragment);
        console.log('timeout',expired.ms);
      }
    }else{
      assert.ok(!s.fragment&&s.nav&&!s.visible&&s.enabled&&!errors.length);
      assert.equal(s.state,'ready');
      for(const selector of owner?['#login','#upload:disabled']:['#open','#open-flat','#view2','#view3'])
        assert.ok(await page.locator(selector).isVisible());
    }
    await page.close();
  }
}finally{await browser.close()}
