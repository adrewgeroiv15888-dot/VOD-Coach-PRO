import test from 'node:test';
import assert from 'node:assert/strict';
import {voiceSession} from '../src/lib/replay/voice-session.ts';

const A='0123456789abcdef', B='fedcba9876543210', sid='76561198000000000';
const route='/api/3d-viewer/voice';
const ready=(id=A)=>({status:'ready',match_id:id,tracks:[{steam_id:sid,url:route+'/'+id+'/'+sid}]});

function fixture(t){
  const audio=[],requests=[];
  const button={setAttribute(){},addEventListener(_,fn){this.click=fn}};
  const state={playing:true,allowed:()=>true,speed:1,seconds:10,volume:0.5};
  const globals={location:{origin:'http://localhost',search:''},
    Audio:class {
      paused=true;
      plays=0;
      constructor(){audio.push(this)}
      play(){this.paused=false;this.plays++;this.pending=Promise.withResolvers();return this.pending.promise}
      pause(){this.paused=true}
      removeAttribute(key){delete this[key]}
      load(){this.released=true}
    },
    fetch(url,options){
      assert.equal(url,route);
      assert.equal(options.redirect,'error');
      const p=Promise.withResolvers();
      requests.push({...p,options,respond:value=>p.resolve({ok:true,json:async()=>value})});
      return p.promise; // deliberately ignores abort
    }
  };
  for(const [name,value] of Object.entries(globals)){
    const old=Object.getOwnPropertyDescriptor(globalThis,name);
    Object.defineProperty(globalThis,name,{value,configurable:true});
    t.after(()=>{if(old)Object.defineProperty(globalThis,name,old);else delete globalThis[name]});
  }
  const voice=voiceSession(button,()=>state);
  function open(id=A){
    location.search='?match_id='+id;
    const c=new AbortController();
    voice.bind(id,'local.dem',c.signal);
    return c;
  }
  return {button,voice,open,requests,audio,state};
}

test('two explicit actions, pause, release on stop and no resume after close',async t=>{
  const {button,voice,open,requests,audio,state}=fixture(t);
  assert.ok(button.disabled);
  const c=open();
  voice.sync();
  assert.equal(requests.length,0);
  const first=button.click();
  assert.equal(JSON.parse(requests[0].options.body).match_id,A);
  requests[0].respond(ready());
  await first;
  voice.sync();
  assert.equal(audio.length,0);
  state.playing=false;
  await button.click();
  const a=audio[0];
  assert.equal(a.src,location.origin+ready().tracks[0].url);
  assert.equal(a.plays,0);
  state.playing=true;
  voice.sync();
  assert.equal(a.plays,1);
  voice.pause();
  assert.ok(a.paused);
  voice.stop();
  voice.sync();
  assert.ok(a.paused && a.released && !a.src && !a.onerror);
  assert.equal(a.plays,1);
  c.abort();
  assert.ok(button.disabled);
});

test('A → B → A rejects late success, failure and detached audio callbacks',async t=>{
  const {button,voice,open,requests,audio}=fixture(t);
  const a=open();
  const old=button.click();
  a.abort();
  assert.ok(requests[0].options.signal.aborted);
  open(B);
  const b=button.click();
  open(A);
  const current=button.click();
  requests[2].respond(ready());
  await current;
  await button.click();
  requests[0].respond(ready());
  requests[1].reject(Error('late failure'));
  await Promise.all([old,b]);
  assert.equal(button.textContent,'Выключить голоса');
  assert.equal(audio.length,1);
  const detached=audio[0].onerror;
  open(B);
  assert.ok(audio[0].paused && audio[0].released);
  detached();
  audio[0].pending.reject(Error('late play failure'));
  await new Promise(resolve=>setImmediate(resolve));
  voice.sync();
  assert.equal(button.textContent,'Загрузить голоса');
  assert.equal(audio.length,1);
});

test('stop while waiting and validate URL, match, Steam ID and track set before audio',async t=>{
  const {button,open,requests,audio}=fixture(t);
  open();
  const pending=button.click();
  await button.click();
  assert.ok(requests[0].options.signal.aborted);
  requests[0].respond(ready());
  await pending;
  assert.equal(button.textContent,'Загрузить голоса');
  const row=ready().tracks[0];
  for(const value of [ready(B),{...ready(),tracks:[row,row]},{...ready(),tracks:Array(17).fill(row)},
    ...['https://example.invalid/x',route+'/'+B+'/'+sid,row.url+'?x',row.url+'1'].map(url=>({...ready(),tracks:[{...row,url}]})),
    {...ready(),tracks:[{steam_id:'11111111111111111',url:route+'/'+A+'/11111111111111111'}]}]){
    const p=button.click();
    requests.at(-1).respond(value);
    await p;
    assert.match(button.textContent,/повторить/);
    assert.ok(!button.disabled);
  }
  const p=button.click();
  location.search='?match_id='+B;
  requests.at(-1).respond(ready());
  await p;
  assert.ok(button.disabled);
  assert.equal(audio.length,0);
});

test('no voice, missing module and manual retry remain local',async t=>{
  const {button,open,requests,audio}=fixture(t);
  open();
  for(const status of ['extractor_missing','source_missing','no_voice']){
    const p=button.click();
    requests.at(-1).respond({status,match_id:A,tracks:[]});
    await p;
    assert.equal(button.disabled,status==='no_voice');
  }
  assert.equal(audio.length,0);
  open(B);
  assert.equal(button.disabled,false);
});
