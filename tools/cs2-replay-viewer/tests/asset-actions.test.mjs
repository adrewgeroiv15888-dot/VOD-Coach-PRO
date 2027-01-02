import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {stripTypeScriptTypes} from 'node:module';
import {runInNewContext} from 'node:vm';
import {AssetActions} from '../src/lib/replay/asset-actions.ts';

// Exercise the viewer's registered click handlers without booting WebGL.
const main=readFileSync(new URL('../frontend/src/main.ts',import.meta.url),'utf8');
const handlers=stripTypeScriptTypes(main.slice(main.indexOf('const actions = new AssetActions'),
  main.indexOf('const graphics =')));
function viewer(){
  const nodes={}, calls=[], requests=[];
  const $=id=>nodes[id]??={};
  const defer=()=>{
    const request=Promise.withResolvers();
    requests.push(request);
    return request.promise; // intentionally ignores abort
  };
  const ctx={AssetActions,paintPreparation(){},refreshPlan(){},failureCode:()=>"сбой",graphics:{open:false},$,AbortSignal,postJson:defer,fetch:defer,
    weaponChoice:{value:'AWP'},effectChoice:{value:'awp'},audio:{},audioEnabled:true,
    assetInfo:{},assetStatus:'',status:{},restoreEffects:key=>calls.push(key),
    showCounters:()=>calls.push('HUD'),scene:{agentCoverage:()=>'coverage',
      loadPlayerModels:defer,viewModel:{retry:key=>calls.push(key)}}};
  const actions=runInNewContext(handlers+'\nactions',ctx);
  function open(path){
    actions.reset();
    ctx.replay={header:{mapName:'de_nuke'}};
    ctx.assetPath=path;
    ctx.assetMapKey="key-"+path;
    ctx.assetInfo.textContent=path;
    $('asset-controls').disabled=false;
  }
  open('A');
  return {ctx,calls,requests,open,click:id=>$('asset-'+id).onclick(),controls:$('asset-controls')};
}
const results={agents:{models:{ct:'ct'},warnings:[]},pov:{clips:{},missing:[]},sound:{ok:true}};
for(const [id,result] of Object.entries(results)){
  for(const fails of [false,true]) test(id+' A → B → A ignores old '+(fails?'failure':'success'),async()=>{
    const v=viewer();
    const old=v.click(id);
    v.open('B');
    v.open('A');
    const fresh=v.click('pov');
    const progress=v.ctx.assetInfo.textContent;
    if(fails)v.requests[0].reject(Error('old error'));
    else v.requests[0].resolve(result);
    await old;
    assert.deepEqual(v.calls,[]);
    assert.equal(v.ctx.assetInfo.textContent,progress);
    assert.equal(v.controls.disabled,true);
    v.requests[1].resolve(results.pov);
    await fresh;
    assert.deepEqual(v.calls,['AWP']);
    assert.equal(v.controls.disabled,false);
  });
}
test('switch during model load preserves new status, error allows manual retry, mute skips restore',async()=>{
  const v=viewer();
  const agents=v.click('agents');
  v.requests[0].resolve(results.agents);
  await new Promise(resolve=>setImmediate(resolve));
  v.open('B');
  v.requests[1].resolve({ct:true});
  await agents;
  assert.equal(v.ctx.assetInfo.textContent,'B');
  assert.equal(v.ctx.assetStatus,'');
  const failed=v.click('sound');
  v.requests[2].reject(Error('disk'));
  await failed;
  assert.match(v.ctx.assetInfo.textContent,/disk/);
  const retry=v.click('sound');
  v.ctx.audioEnabled=false;
  v.requests[3].resolve(results.sound);
  await retry;
  assert.match(v.ctx.assetInfo.textContent,/WAV сохранён/);
  assert.deepEqual(v.calls,[]);
});
test('reset stops progress immediately, including while discarding WAV response body',async t=>{
  t.mock.timers.enable({apis:['setInterval']});
  const v=viewer(), body=Promise.withResolvers();
  const old=v.click('sound');
  v.requests[0].resolve({ok:true,body:{cancel:()=>body.promise}});
  await new Promise(resolve=>setImmediate(resolve));
  v.open('B');
  t.mock.timers.tick(3000);
  assert.equal(v.ctx.assetInfo.textContent,'B');
  body.resolve();
  await old;
  assert.deepEqual(v.calls,[]);
  assert.equal(v.controls.disabled,false);
});

test('model preparation pins the map displayed after switching installation',async()=>{
  const v=viewer();
  const keys=[];
  v.ctx.postJson=async(url,body)=>{keys.push(body.map_key);return results.pov};
  await v.click('pov');
  v.open('B');
  await v.click('pov');
  assert.deepEqual(keys,['key-A','key-B']);
});
