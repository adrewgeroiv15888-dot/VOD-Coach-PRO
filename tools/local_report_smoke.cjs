// Run through local_report_bundle.py smoke. Loopback cookie mock only. No Access credentials.
const assert = require('node:assert/strict');
const {chromium} = require('playwright-core');
const {createHash,randomUUID} = require('node:crypto');
const {createServer} = require('node:http');
const {readFileSync,readdirSync} = require('node:fs');
const {join,extname} = require('node:path');
const root=process.argv[2], token=randomUUID(), marker='canary'+randomUUID().replaceAll('-','');
const entry='/local-report/', index=entry+'index.html';
const types={'.html':'text/html','.css':'text/css','.js':'text/javascript','.png':'image/png'};
const files=new Map(readdirSync(root,{recursive:true}).filter(f=>types[extname(f)])
  .map(f=>['/'+f.replaceAll('\\','/'),readFileSync(join(root,f))]));
assert.equal(files.size,4);
const policy=files.get(index).toString().match(/Content-Security-Policy" content="([^"]+)"/)[1];
assert(policy.includes("connect-src 'none'"));
let requests=0;
const server=createServer((req,res)=>{
  requests++;
  assert(!JSON.stringify([req.url,req.headers]).includes(marker));
  assert.equal(req.method,'GET');
  assert(!req.headers['content-length']&&!req.headers['transfer-encoding']);
  res.setHeader('Cache-Control','no-store');
  res.setHeader('Content-Security-Policy',policy+"; frame-ancestors 'none'");
  res.setHeader('Referrer-Policy','no-referrer');
  res.setHeader('X-Content-Type-Options','nosniff');
  if(req.headers.cookie!=='mock='+token)return res.writeHead(403).end();
  const path=req.url===entry?index:req.url;
  assert(files.has(path));
  res.writeHead(200,{'Content-Type':types[extname(path)]}).end(files.get(path));
});
function synthetic(version=4,extra={}){
  const data={
    map:'de_mirage',rate:64,rounds:[[1,0,64,500,true,'CT'],[2,520,null,700,false,'T']],
    lessons:[["flash",1,128,192,null,null,null]],methods:[200,198,0,2,2],players:[[2,1,0,0,100,100,1,0,1,0],[1,0,1,0,0,0,0,0,0,0]],
    events:[[1,192,0,1]],
    frames:[63,128,191,192,256].flatMap(t=>[[1,t,0,t,0,1,1],[1,t,1,t,0,2,t<192?1:0]]),
    cards:[['kill',1,192,20,256,[marker],'','',[],false],['kill',1,55,20,90,['Buy'],'','',[],false]]
  };
  if(version===1){
    delete data.events;
    delete data.lessons;
    delete data.methods;
  }
  const body=Buffer.from(JSON.stringify({...data,...extra}));
  return {name:marker+'.aqreport',mimeType:'application/octet-stream',
    buffer:Buffer.concat([Buffer.from('AQREPORT'+version+'\n'),createHash('sha256').update(body).digest(),body])};
}
async function clean(page,url){
  assert.equal(page.url(),url);
  assert.deepEqual(await page.evaluate(async()=>[
    localStorage.length,sessionStorage.length,(await indexedDB.databases()).length,
    (await caches.keys()).length,(await navigator.serviceWorker.getRegistrations()).length,
    !!navigator.serviceWorker.controller,document.cookie,history.state
  ]),[0,0,0,0,0,false,'',null]);
  assert.deepEqual((await page.context().cookies()).map(c=>[c.name,c.value]),[['mock',token]]);
}
async function check(browser,origin,width){
  const context=await browser.newContext({viewport:{width,height:width===1366?768:1080}});
  const url=origin+entry;
  await context.addCookies([{name:'mock',value:token,url:origin,httpOnly:true}]);
  let attempts=0,violations=0,errors=0;
  context.on('request',req=>{
    attempts++;
    assert.equal(new URL(req.url()).origin,origin);
    assert(!req.url().includes(marker));
  });
  context.on('response',res=>{
    assert.equal(res.status(),200);
    assert.equal(res.headers()['cache-control'],'no-store');
  });
  context.on('serviceworker',()=>errors++);
  const page=await context.newPage();
  page.on('pageerror',()=>errors++);
  page.on('websocket',()=>attempts++);
  page.on('framenavigated',frame=>assert.equal(frame.url(),url));
  const probes=new Set();
  await page.exposeFunction('recordViolation',(url,directive)=>{
    violations++;
    probes.add(directive+' '+url);
  });
  await page.addInitScript(()=>{
    document.addEventListener('securitypolicyviolation',e=>window.recordViolation(e.blockedURI,e.effectiveDirective));
  });
  await page.goto(url,{waitUntil:'networkidle'});
  assert(await page.evaluate(()=>navigator.onLine&&document.images[0].naturalWidth>0&&document.styleSheets.length===1));
  await clean(page,url);
  const before=requests;
  attempts=0;
  const chooser=page.waitForEvent('filechooser');
  await page.click('#choose');
  await (await chooser).setFiles(synthetic());
  await page.waitForSelector('#view:not([hidden])',{timeout:5000});
  assert((await page.innerText('#view')).includes(marker));
  assert.equal(await page.locator('nav button:enabled').count(),10);
  await page.click('.aq-methods summary',{timeout:4000});
  assert.match(await page.innerText('.aq-methods'),/198\/2 = 99.0.*2\/2 = 100.0%/s);
  for(const [i,t] of [128,192].entries()){
    await page.getByRole('button',{name:'Разбор без AI',exact:true}).click();
    assert.match(await page.innerText('.lesson'),/Фраг под флешку/);
    await page.locator('.lesson button').nth(i).click();
    assert.equal(await page.locator('input[type=range]').inputValue(),String(t));
  }
  assert.equal(await page.locator('.team.t button span').innerText(),'Погиб');
  assert.equal(await page.locator('.speeds button').count(),6);
  await page.locator('.events button').click();
  assert.equal(await page.locator('input[type=range]').inputValue(),'192');
  await page.locator('input[type=range]').press('ArrowLeft');
  assert.equal(await page.locator('.team.t button span').innerText(),'Жив');
  assert.equal(await page.locator('.events button').count(),0);
  for(let i=1;i<=8;i++)await page.locator('nav button').nth(i).click();
  const viewer=page.locator('nav button').filter({hasText:'3D Replay'});
  assert(await viewer.isDisabled());
  await page.locator('#view details summary').click();
  assert.match(await page.innerText('#view details'),/Истории матчей.*→ 3D.*← 2D/s);
  assert.equal(await page.locator('iframe, #view details a').count(),0);
  const slider=page.locator('input[type=range]');
  assert.equal(await slider.inputValue(),'64');
  const pick=page.waitForEvent('filechooser');
  await page.getByRole('button',{name:'Подключить PNG'}).click();
  await (await pick).setFiles({name:marker+'.png',mimeType:'image/png',buffer:Buffer.from(marker)});
  await page.getByText(/Не подошёл файл/).waitFor();
  assert.equal(await slider.inputValue(),'64');
  await page.selectOption('#view select','2');
  assert.equal(await slider.inputValue(),'520');
  assert.equal(await slider.getAttribute('aria-valuetext'),'Время неизвестно');
  for(const [i,pos] of [192,64,256].entries()){
    await page.locator('nav button').nth(1).click();
    assert.equal(await page.locator('article').filter({hasText:'Buy'}).locator('button').count(),0);
    await page.locator('article button').nth(i).click();
    assert.equal(await slider.inputValue(),String(pos));
    assert.equal(await slider.getAttribute('min'),'64');
    if(pos===64)assert((await page.innerText('#view')).includes('Нет свежего кадра'));
    else{
      const image=()=>page.locator('canvas').evaluate(c=>c.toDataURL());
      // Focus survives episode jumps. Exercise both directions on the shared point.
      assert.equal(await page.getByRole('button',{name:i===0?'№1':'№2',exact:true}).getAttribute('aria-pressed'),'true');
      const first=await image();
      await page.getByRole('button',{name:i===0?'№2':'№1',exact:true}).click();
      assert((await image())!==first);
      assert.equal(await slider.inputValue(),String(pos));
      await slider.press('Home');
      assert.equal(await slider.inputValue(),'64');
    }
  }
  await clean(page,url);
  // Even a fresh digest over a file claiming a viewer session grants nothing.
  const replace=async file=>{
    const picking=page.waitForEvent('filechooser');
    await page.click('#choose');
    await (await picking).setFiles(file);
  };
  await replace(synthetic(4,{match_id:marker,session:marker,viewer:marker}));
  await page.getByText(/Отчёт не открыт/).waitFor();
  assert(await viewer.isDisabled());
  assert.equal(await page.locator('#view').textContent(),'');
  await replace(synthetic(1));
  await page.waitForSelector('#view:not([hidden])');
  assert(await viewer.isDisabled());
  assert.equal(page.frames().length,1);
  await page.click('#close');
  assert(await viewer.isDisabled());
  await page.waitForTimeout(300);
  assert(!(await page.content()).includes(marker));
  await clean(page,url);
  assert.deepEqual([attempts,requests-before,violations,errors],[0,0,0,0]);
  const start=requests,postSelection=attempts;
  await page.reload({waitUntil:'networkidle'});
  await clean(page,url);
  assert(!(await page.content()).includes(marker));
  assert.equal(await page.locator('nav button:enabled').count(),1);
  assert.equal(violations+errors,0);
  console.log({width,postSelection,cspViolations:violations,reloadGets:requests-start});
  // Positive control after the measured session. This must be blocked before HTTP.
  const count=requests;
  await page.evaluate(async()=>{
    const blocked=new Promise(resolve=>document.addEventListener('securitypolicyviolation',resolve,{once:true}));
    await fetch('/blocked-probe').catch(()=>{});
    await blocked;
  });
  // Header and meta policies may each report the same blocked request.
  assert.deepEqual([...probes],['connect-src '+origin+'/blocked-probe']);
  assert.equal(requests,count);
  await context.clearCookies();
  const signedOut=await context.request.get(url);
  assert.equal(signedOut.status(),403);
  assert.equal(await signedOut.text(),'');
  await context.close();
}
(async()=>{
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const origin='http://127.0.0.1:'+server.address().port;
  for(const path of [entry,...files.keys()]){
    const res=await fetch(origin+path);
    assert.equal(res.status,403);
    assert.equal(await res.text(),'');
  }
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM||'/usr/bin/chromium',
    args:['--disable-gpu','--disable-webgl','--disable-background-networking']});
  try{for(const width of [1366,1920])await check(browser,origin,width)}
  finally{await browser.close()}
})().finally(()=>server.close()).catch(e=>{console.error(e);process.exitCode=1});
