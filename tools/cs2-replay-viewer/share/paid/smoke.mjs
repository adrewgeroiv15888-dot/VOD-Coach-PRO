// Fixed loopback only. No account credentials or Cloudflare token.
import {chromium} from 'playwright-core';
import {join} from 'node:path';
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
const [dir,seed,auth,shots]=process.argv.slice(2);
const origin='https://127.0.0.1:8792';
const browser=await chromium.launch({executablePath:process.env.CHROMIUM||'/usr/bin/chromium',
  args:['--disable-background-networking','--enable-unsafe-swiftshader','--use-angle=swiftshader']});
const errors=[],latency=[];
let scene=0;
try{
  async function page(){
    const ctx=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:960,height:580}});
    const p=await ctx.newPage();
    p.setDefaultTimeout(25000);
    await p.route('**/*',r=>new URL(r.request().url()).origin===origin?r.continue():r.abort());
    await p.setExtraHTTPHeaders({'Cf-Access-Jwt-Assertion':readFileSync(join(auth,'assertion'),'utf8')});
    p.on('request',r=>{
      const {pathname,origin:host}=new URL(r.url());
      if(host!==origin||pathname.startsWith('/api/')||pathname==='/owner/start')errors.push('unexpected endpoint');
    });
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
  async function layout(page,screen){
    await page.mouse.move(1,1);
    await page.waitForFunction(()=>document.querySelector('nav img')?.naturalWidth===2048);
    for(const [width,height] of [[1366,768],[1920,1080]]){
      await page.setViewportSize({width,height});
      await page.waitForTimeout(100);
      assert(await page.evaluate(()=>[document.documentElement,document.querySelector('main'),document.querySelector('footer')]
        .every(el=>el.scrollWidth<=el.clientWidth)),screen+' overflow at '+width);
      if(shots)await page.screenshot({path:join(shots,screen+'-'+width+'.png')});
    }
    await page.setViewportSize({width:960,height:580});
    console.log('layout OK',screen);
  }
  const owner=await page(),guest=await page();
  await owner.goto(origin);
  await layout(owner,'login');
  assert(await owner.isDisabled('#archive'));
  await owner.fill('#credential',readFileSync(join(seed,'one'),'utf8'));
  await owner.click('#login');
  await owner.waitForSelector('#account');
  await owner.click('#menu');await owner.click('#archive');
  assert(await owner.isHidden('#prepared'));
  await owner.click('#menu');await owner.click('#upload');
  assert(await owner.isVisible('#prepared'));
  await owner.click('#menu');await owner.click('#overview');
  await owner.setInputFiles('#prepared',{name:'fixture.zq2',mimeType:'application/octet-stream',buffer:Buffer.alloc(32)});
  await owner.check('#consent');
  await owner.click('#send');
  await owner.getByText(/Разрешён только неизменённый/).waitFor();
  assert.equal(latency.length,0);
  await owner.setInputFiles('#prepared',join(dir,'fixture.zq2'));
  await owner.check('#consent');
  const start=Date.now();
  await owner.click('#send');
  await owner.waitForFunction(()=>!document.querySelector('#owner-actions').disabled,null,{timeout:360000});
  console.log('upload ms',Date.now()-start,await owner.textContent('#owner-status'));
  assert.equal(await owner.inputValue('#link'),'');
  await owner.click('#menu');await owner.click('#archive');
  await layout(owner,'history');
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
    assert.equal(await guest.textContent('#position'),'Тик '+t);
    assert.equal(await guest.inputValue('#player'),'7');
    assert.equal(await guest.inputValue('#speed'),'2');
  };
  for(const flat of [false,true]){
    await guest.goto('about:blank');await guest.goto(url);
    assert(guest.url()===origin+'/');
    // Sample once at the first visible layout, after the viewer's ResizeObserver.
    // Merely checking CSS visibility and a live context misses a cleared canvas.
    await guest.evaluate(flat=>{
      const controls=document.querySelector('#controls');
      const activation=new MutationObserver(()=>{
        if(controls.hidden)return;
        activation.disconnect();
        const canvas=document.querySelector(flat?'#flat':'#scene');
        const first=new ResizeObserver(()=>{
          first.disconnect();
          const ratio=flat?1:Math.min(2,devicePixelRatio);
          const sized=canvas.width===Math.floor(canvas.clientWidth*ratio)&&
            canvas.height===Math.floor(canvas.clientHeight*ratio);
          const sample=document.createElement('canvas');
          sample.width=64;sample.height=36;
          const ctx=sample.getContext('2d');
          ctx.drawImage(canvas,0,0,64,36);
          const pixels=ctx.getImageData(0,0,64,36).data;
          window.firstFrame={sized,drawn:new Set(new Uint32Array(pixels.buffer)).size>1,
            tick:document.querySelector('#tick').value,player:document.querySelector('#player').value};
        });
        first.observe(canvas);
      });
      activation.observe(controls,{attributes:true,attributeFilter:['hidden']});
    },flat);
    await guest.click(flat?'#open-flat':'#open');
    try{await guest.waitForSelector('#controls');await ready()}catch(e){console.error(await guest.textContent('#status'));throw e}
    await guest.waitForFunction(()=>!!window.firstFrame);
    assert.deepEqual(await guest.evaluate(()=>window.firstFrame),{sized:true,drawn:true,tick:'321',player:'1'});
    assert.equal(await guest.locator('#owner').count(),0);
    assert.equal(await guest.locator('#round option').count(),24);
    assert.equal(await guest.locator('#player option').count(),10);
    if(flat){
      await layout(guest,'xy');
      assert(await guest.isDisabled('#view3'));
      await guest.route('**/private/window/3',async r=>{await new Promise(done=>setTimeout(done,300));await r.continue()});
      const trace=await guest.evaluate(async()=>{
        const el=id=>document.getElementById(id);
        const canvas=el('flat'),ctx=canvas.getContext('2d'),start=performance.now();
        const records=[];
        const sample=()=>{
          const waiting=document.querySelector('main').classList.contains('waiting');
          if(records.at(-1)?.waiting===waiting)return;
          records.push({waiting,ms:Math.round(performance.now()-start),tick:Number(el('tick').value),
            visible:getComputedStyle(canvas).visibility==='visible',
            drawn:ctx.getImageData(0,0,canvas.width,canvas.height).data.some(x=>x)});
        };
        const observer=new MutationObserver(sample);
        observer.observe(document.querySelector('main'),{attributes:true,attributeFilter:['class']});
        sample();el('play').click();
        await new Promise(done=>setTimeout(done,6500));
        el('play').click();observer.disconnect();
        return records;
      });
      console.log('start and first window',trace);
      assert(trace.some(r=>r.waiting)&&trace.every(r=>r.visible&&r.drawn));
      assert(!trace.at(-1).waiting&&trace.at(-1).tick>=565);
      assert.equal(await guest.textContent('#play'),'Играть');
    }
    if(!flat){
      await guest.setViewportSize({width:800,height:500});
      await guest.selectOption('#speed','2');
      const startup=await guest.evaluate(async()=>{
        const canvas=document.getElementById('scene'),play=document.getElementById('play');
        const state=()=>[Number(document.getElementById('tick').value),getComputedStyle(canvas).visibility,
          document.querySelector('main').classList.contains('waiting'),!canvas.getContext('webgl2').isContextLost()];
        const changes=[state()];
        const observer=new MutationObserver(()=>changes.push(state()));
        observer.observe(document.querySelector('main'),{attributes:true,attributeFilter:['class']});
        play.click();await new Promise(done=>setTimeout(done,5500));play.click();observer.disconnect();
        changes.push(state());return changes;
      });
      console.log('3D startup tick/visibility/waiting/context',startup);
      assert(startup.every(([,visibility,,valid])=>visibility==='visible'&&valid));
      await ready();
      await guest.click('#menu');await guest.click('#view2');
      assert(await guest.isVisible('#flat'));
      await guest.click('#menu');await guest.click('#view3');
      assert(await guest.isVisible('#scene'));
      await guest.setViewportSize({width:960,height:580});
    }
    await guest.selectOption('#player','7');await guest.selectOption('#speed','2');
    await seek(23,202569);
    if(!flat){
      console.log(await guest.evaluate(()=>{
        const gl=document.querySelector('#scene').getContext('webgl2');
        return gl.getParameter(gl.getExtension('WEBGL_debug_renderer_info').UNMASKED_RENDERER_WEBGL);
      }));
      await guest.click('#mode');
      assert.equal(await guest.inputValue('#player'),'7');
      assert.equal(await guest.inputValue('#speed'),'2');
      assert.equal(await guest.textContent('#play'),'Играть');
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
  console.log('PASS revoke, uploaded parts',latency.length);
  if(latency.length)console.log('part responseStart p95/max ms',latency[Math.ceil(.95*latency.length)-1],latency.at(-1));
}finally{await browser.close()}
