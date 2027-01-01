import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {mountRadar,radarBounds} from '../local-import/radar.mjs';
import {viewport} from '../local-import/scheme.mjs';

const sample={map:'de_mirage',left:-500,right:600,top:600,bottom:-200};
test('standalone and pinned reader use exactly the same local PNG contract',()=>{
  const source=path=>readFileSync(new URL(path,import.meta.url),'utf8').replaceAll('\r','');
  const reader=source('../../../vodcoach/web/local-report/report.js');
  const contract=reader.slice(reader.indexOf('const radars='),reader.indexOf('let speed=1,radar=')).trim();
  assert.ok(contract.includes('crypto.subtle.digest')&&contract.includes('createImageBitmap'));
  assert.ok(source('../local-import/radar.mjs').includes(contract));
});

test('world bounds agree with reader pixel coordinates through zoom and pan',()=>{
  for(const [map,x,y,k] of [['de_mirage',-3230,1713,5],['de_dust2',-2476,3239,4.4],['de_ancient',-2953,2164,5]]){
    const bounds=radarBounds({...sample,map});
    for(const level of [0,1,4]){
      const view=viewport(bounds,760,410,level,{x:-424,y:738});
      const origin=view.project({x,y}),point=view.project({x:219,y:-146});
      assert.ok(Math.abs((point.x-origin.x)/(k*view.scale)-(219-x)/k)<1e-9);
      assert.ok(Math.abs((point.y-origin.y)/(k*view.scale)-(y+146)/k)<1e-9);
    }
  }
  for(const change of [{map:'unknown'},{map:'constructor'},{map:['de_mirage']},{left:-3231},{right:1891},{bottom:-3408},{top:1714},{left:NaN}])
    assert.equal(radarBounds({...sample,...change}),null);
});

test('wrong bytes never decode, pending local bitmap cannot survive A/B/A or removal',async t=>{
  const controls={},el=k=>controls[k]??={};
  const radar=mountRadar(el,()=>{},()=>{});
  const bytes=new DataView(new ArrayBuffer(24));
  bytes.setUint32(0,0x89504e47);bytes.setUint32(16,1024);bytes.setUint32(20,1024);
  const load=async file=>{
    el('radarFile').files=[file??new Blob([bytes])];
    return el('radarFile').onchange();
  };
  radar.bind(sample);
  await load();
  assert.match(el('radarStatus').textContent,/проверенный PNG/);
  // Simulate only the decode lifecycle, no radar bytes in tests.
  const hash=Buffer.from('af139a92cf929214f7c0ac35e2d8c82bad385d83e71eeaf7b955dac96467a136','hex');
  const digest=t.mock.method(crypto.subtle,'digest',async()=>hash);
  await load({size:1048577});
  bytes.setUint32(20,512);
  await load();
  assert.equal(digest.mock.callCount(),0);
  bytes.setUint32(20,1024);
  let release,closed=0;
  const image={width:1024,height:1024,close(){closed++}};
  globalThis.createImageBitmap=async()=>image;
  t.after(()=>delete globalThis.createImageBitmap);
  await load();
  assert.equal(radar.layer.image,image);
  el('clearRadar').onclick();
  assert.equal(closed,1);
  const ready=new Promise(resolve=>{globalThis.createImageBitmap=()=>new Promise(done=>{release=done;resolve()})});
  const old=load();
  await ready;
  radar.bind({...sample,map:'de_ancient'});
  radar.bind(sample);
  release(image);
  await old;
  assert.equal(closed,2);
  assert.equal(radar.layer,null);
  assert.equal(el('clearRadar').hidden,true);
});
