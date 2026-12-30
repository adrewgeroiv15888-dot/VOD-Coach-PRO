// Fixed loopback only. No account credentials or Cloudflare token.
import {chromium} from 'playwright-core';
import {join} from 'node:path';
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
const [dir,seed,auth]=process.argv.slice(2);
const origin='https://127.0.0.1:8792';
const browser=await chromium.launch({executablePath:process.env.CHROMIUM||'/usr/bin/chromium',
  args:['--disable-background-networking','--enable-unsafe-swiftshader','--use-angle=swiftshader']});
const errors=[],latency=[];
let scene=0;
try{
  async function page(){
    const ctx=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:960,height:580}});
    const p=await ctx.newPage();
    p.setDefaultTimeout(12000);
    await p.route('**/*',r=>new URL(r.request().url()).origin===origin?r.continue():r.abort());
    await p.setExtraHTTPHeaders({'Cf-Access-Jwt-Assertion':readFileSync(join(auth,'assertion'),'utf8')});
    p.on('pageerror',()=>errors.push('pageerror'));
    p.on('response',r=>{
      const path=new URL(r.url()).pathname;
      if(path==='/private/scene')scene++;
      if(!r.ok())console.log(path.split('/').at(-1),r.status());
      if(path.includes('/part/')&&r.ok()){
        latency.push(r.request().timing().responseStart);
        if(latency.length%60===0)console.log('uploaded',latency.length);
      }
    });
    return p;
  }
  const owner=await page(),guest=await page();
  await owner.goto(origin);
  await owner.fill('#credential',readFileSync(join(seed,'one'),'utf8'));
  await owner.click('#login');
  await owner.setInputFiles('#prepared',join(dir,'fixture.zq2'));
  await owner.check('#consent');
  const start=Date.now();
  await owner.click('#send');
  await owner.waitForFunction(()=>!document.querySelector('#owner-actions').disabled,null,{timeout:195000});
  console.log('upload ms',Date.now()-start,await owner.textContent('#owner-status'));
  await owner.getByText('Создать ссылку').first().click();
  await owner.waitForFunction(()=>document.querySelector('#link').value);
  const url=await owner.inputValue('#link');
  assert(url.startsWith(origin+'/#'));
  const ready=async()=>{
    await guest.waitForFunction(()=>!document.querySelector('main').classList.contains('waiting'));
    assert(!(await guest.textContent('#time')).includes('недоступно'));
  };
  const seek=async(i,t)=>{
    await guest.selectOption('#round',String(i));
    await ready();
    await guest.evaluate(t=>{const el=document.querySelector('#tick');el.value=t;el.dispatchEvent(new Event('input'))},t);
    await ready();
    assert.equal(await guest.inputValue('#tick'),String(t));
    assert.equal(await guest.inputValue('#player'),'7');
    assert.equal(await guest.inputValue('#speed'),'2');
  };
  for(const flat of [false,true]){
    await guest.goto('about:blank');await guest.goto(url);
    assert(guest.url()===origin+'/');
    await guest.click(flat?'#open-flat':'#open');
    try{await guest.waitForSelector('#controls');await ready()}catch(e){console.error(await guest.textContent('#status'));throw e}
    assert.equal(await guest.locator('#round option').count(),24);
    await guest.selectOption('#player','7');await guest.selectOption('#speed','2');
    await seek(23,202569);
    if(!flat){
      console.log(await guest.evaluate(()=>{
        const gl=document.querySelector('#scene').getContext('webgl2');
        return gl.getParameter(gl.getExtension('WEBGL_debug_renderer_info').UNMASKED_RENDERER_WEBGL);
      }));
      await guest.click('#mode');
      assert.equal(await guest.inputValue('#tick'),'202569');
    }
    await seek(11,95001);
    assert(await guest.locator('#flat').evaluate(e=>e.getContext('2d').getImageData(0,0,e.width,e.height).data.some(x=>x)));
    if(!flat)await guest.click('#mode');
    await seek(0,401);
    console.log(flat?'2D':'3D + 2D','seek 24/12/1 OK');
  }
  assert.equal(scene,1);
  await owner.getByText('Отозвать все').first().click();
  await owner.waitForFunction(()=>!document.querySelector('#history').textContent.includes('Отозвать все'));
  await guest.goto('about:blank');await guest.goto(url);await guest.click('#open');
  await guest.getByText(/Ссылка недоступна/).waitFor();
  assert.deepEqual(errors,[]);
  latency.sort((a,b)=>a-b);
  console.log('PASS revoke, part responseStart p95/max ms',latency[Math.ceil(.95*latency.length)-1],latency.at(-1));
}finally{await browser.close()}
