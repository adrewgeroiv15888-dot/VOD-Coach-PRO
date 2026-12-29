import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {JSDOM} from 'jsdom';

const html=readFileSync(new URL('../../vodcoach/web/index.html',import.meta.url),'utf8');
const setup=html.slice(html.indexOf('function setupStoragePanel()'),html.indexOf('const closeStoragePanel='));

test('settings scan is explicit, closes safely, supports retry and distinguishes missing from unknown',async t=>{
  const dom=new JSDOM(html,{runScripts:'outside-only'});
  t.after(()=>dom.window.close());
  const w=dom.window, $=s=>w.document.querySelector(s), calls=[];
  w.$=$;
  w.api=(url,options)=>{
    assert.equal(url,'/api/settings/storage');
    assert.equal(options.method,'POST');
    const req=Promise.withResolvers();
    calls.push({...req,signal:options.signal});
    return req.promise;
  };
  const close=w.eval(setup+'\nsetupStoragePanel()');
  const button=$('#storageRefresh');
  assert.equal(calls.length,0);
  const old=button.onclick();
  assert.ok(button.disabled);
  await button.onclick();
  assert.equal(calls.length,1);
  close();
  assert.ok(calls[0].signal.aborted && !button.disabled);
  const second=button.onclick();
  calls[0].resolve({});
  await old;
  assert.ok(button.disabled && $('#storageResult').hidden);
  calls[1].reject(Error('private/path'));
  await second;
  assert.equal(button.textContent,'Повторить');
  assert.doesNotMatch($('#storageStatus').textContent,/private/);
  const groups=Object.fromEntries(['history','aux','replay','maps','voice','agents','telemetry','backups']
    .map(k=>[k,{state:'missing',bytes:null,free:4096}]));
  groups.maps={state:'partial',bytes:1024,free:4096};
  groups.history={state:'ok',bytes:0,free:123};
  groups.telemetry={state:'unknown',bytes:null,free:null};
  const retry=button.onclick();
  calls[2].resolve({groups,limits:{tracks:16,reserve:200}});
  await retry;
  assert.equal($('#storageRows').rows.length,8);
  assert.equal($('#storageIncomplete').hidden,false);
  for(const label of ['частично','Неизвестно','Отсутствует','0 Б'])assert.ok($('#storageRows').textContent.includes(label));
  assert.match($('#storageStatus').textContent,/минут/);
  close();
  assert.ok($('#storageResult').hidden);
  assert.equal(calls.length,3);
});
