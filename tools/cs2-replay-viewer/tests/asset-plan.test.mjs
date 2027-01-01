import test from 'node:test';
import assert from 'node:assert/strict';
import {assetPanel,claimPreparation} from '../frontend/src/asset-plan.ts';
import {eventCues,replayEffects} from '../src/lib/replay/effects.ts';
import {AssetActions} from '../src/lib/replay/asset-actions.ts';

test('only observed footsteps, weapon shots and detonations become candidates',()=>{
  const noisy=['running','footstep','shooting','shooting','shooting','weapon_reload'];
  const cues=eventCues({noises:noisy.map((noiseType,tick)=>({noiseType,tick,steamId:1n})),
    bombs:[{tick:7}],nades:[{nadeType:'hegrenade',detonationTick:8,effectRadius:0},
      {nadeType:'flashbang',detonationTick:9,effectRadius:250}]});
  const effects=replayEffects(cues,e=>e.tick===2?'': 'Dual Berettas');
  assert.deepEqual([...effects.keys()],['step','elite','flashbang']);
  assert.equal(replayEffects(cues.filter(e=>e.kind==='shot'),()=> '').size,0);
});

function element(){
  return {children:[],append(...nodes){this.children.push(...nodes)},replaceChildren(){this.children=[]}};
}
function setup(exportOne){
  const nodes={}, calls=[], retry=[], revisions=[], actions=new AssetActions();
  const doc={createElement:element,getElementById:id=>nodes[id]??=element()};
  const panel=assetPanel(doc,async(url,body)=>{
    if(url.endsWith('/asset-plan'))return {identity:'v4-A',items:body.weapons.map(key=>({
      names:[key],kind:key==='step'?'effect':'pov',key,detail:'',
      status:key==='cached'?'ready':key==='partial'?'partial':'missing',selectable:key!=='cached'}))};
    calls.push(body);
    return exportOne(body);
  },w=>retry.push(w),id=>revisions.push(id));
  const refresh=keys=>panel.refresh({},keys,new Map(),actions.signal);
  const run=()=>panel.run({},actions.signal);
  const check=i=>nodes['plan-list'].children[i].children[0];
  const select=i=>{check(i).checked=true;check(i).onchange()};
  return {nodes,actions,refresh,run,check,select,calls,retry,panel,revisions};
}
const success=body=>({kind:body.weapon==='step'?'effect':'pov',key:body.weapon,status:'ready',selectable:false,detail:''});

test('one serial queue, cache skipped, six maximum, failures retried explicitly',async()=>{
  let failed=false,busy=0,max=0;
  const ui=setup(async body=>{
    busy++;max=Math.max(max,busy);
    await Promise.resolve();
    busy--;
    if(!failed&&body.weapon==='b'){failed=true;throw Error('disk')}
    return success(body);
  });
  await ui.refresh(['cached','a','b','c','d','e','step','g']);
  assert.equal(ui.calls.length,0);
  assert.ok(ui.check(0).disabled);
  for(let i=1;i<=6;i++)ui.select(i);
  assert.ok(ui.check(7).disabled);
  ui.select(7);
  await assert.rejects(ui.run(),/6/);
  ui.check(7).checked=false;
  assert.equal((await ui.run()).sound,true);
  assert.equal(max,1);
  assert.deepEqual(ui.calls.map(c=>c.weapon),['a','b','c','d','e','step']);
  assert.ok(ui.calls.every(c=>c.identity==='v4-A'&&c.extract===true));
  assert.deepEqual(ui.retry,['a','c','d','e']);
  assert.equal(ui.check(2).checked,true);
  await ui.run();
  assert.equal(ui.calls.length,7);
  assert.equal(ui.retry.at(-1),'b');
});

test('stop waits for current export, then a changed identity blocks remaining items',async()=>{
  const pending=Promise.withResolvers();
  let first=true;
  const ui=setup(async b=>{
    if(first){first=false;await pending.promise;return success(b)}
    throw Object.assign(Error('identity'),{status:409});
  });
  await ui.refresh(['a','b','c']);
  [0,1,2].forEach(ui.select);
  const task=ui.run();
  ui.nodes['plan-stop'].onclick();
  pending.resolve();
  await task;
  assert.deepEqual(ui.retry,['a']);
  await ui.run();
  assert.equal(ui.calls.length,2);
  assert.deepEqual(ui.revisions,['v4-A',null]);
  assert.equal(ui.nodes['plan-start'].disabled,true);
});

test('A → B → A discards a late result without starting more exports or disabling retry',async()=>{
  const pending=Promise.withResolvers();
  const ui=setup(()=>pending.promise);
  await ui.refresh(['a','b']);
  ui.select(0);ui.select(1);
  const task=ui.run();
  for(const name of ['b','a']){
    ui.actions.reset();ui.panel.reset();
    await ui.refresh([name]);
  }
  ui.select(0);
  pending.resolve(success({weapon:'a'}));
  await task;
  assert.deepEqual(ui.retry,[]);
  assert.equal(ui.calls.length,1);
  assert.ok(!ui.nodes['plan-start'].disabled);
});

test('automatic local plan skips cached, goes beyond manual batch, stops between items',async()=>{
  const ui=setup(success);
  await ui.refresh(['cached','step',...Array.from({length:54},(_,i)=>'gun'+i)]);
  const result=await ui.panel.run({},ui.actions.signal,true);
  assert.equal(result.sound,true);
  assert.equal(ui.calls.length,55);
  assert.equal(ui.calls[0].weapon,'step');
  assert.equal(ui.calls.some(x=>x.weapon==='cached'),false);
  const stop=setup(body=>{stop.nodes['plan-stop'].onclick();return success(body)});
  await stop.refresh(['a','b']);
  await stop.panel.run({},stop.actions.signal,true);
  assert.equal(stop.calls.length,1);
});

test('one consent pins agents, tolerates missing resources and retries partial before SFX',async()=>{
  const ui=setup(body=>{
    if(body.weapon.startsWith('bad'))throw Object.assign(Error('missing'),{status:422});
    return success(body);
  });
  await ui.refresh(['bad1','bad2','bad3','bad4','partial','step']);
  let pinned;
  await ui.panel.run({},ui.actions.signal,true,async key=>{pinned=key});
  assert.equal(pinned,'v4-A');
  assert.deepEqual(ui.retry,['partial']);
  assert.equal(ui.calls.at(-1).weapon,'step');
  assert.match(ui.nodes['plan-summary'].textContent,/ошибок: 4/);
  await ui.refresh(['other']);
  await ui.panel.run({},ui.actions.signal,true,async()=>ui.nodes['plan-stop'].onclick());
  assert.equal(ui.calls.length,6);
  await assert.rejects(ui.panel.run({},ui.actions.signal,true,async()=>{
    throw Object.assign(Error('changed'),{status:409});
  }),/changed/);
  assert.equal(ui.calls.length,6);
});

test('resource limits stop the automatic queue immediately',async()=>{
  const ui=setup(()=>{throw Object.assign(Error('limit'),{status:422,limited:true})});
  await ui.refresh(['first','second']);
  await ui.panel.run({},ui.actions.signal,true);
  assert.equal(ui.calls.length,1);
  assert.match(ui.nodes['plan-summary'].textContent,/Остановлено/);
});

test('missing index remains visible and stops automatic preparation',async()=>{
  const nodes={},signal=new AbortController().signal;
  const doc={createElement:element,getElementById:id=>nodes[id]??=element()};
  const panel=assetPanel(doc,async()=>({identity:null,items:[],detail:'Нет pak01_dir.vpk'}),assert.fail);
  await panel.refresh({},[],new Map(),signal);
  assert.match(nodes['plan-summary'].textContent,/pak01_dir\.vpk/);
  await assert.rejects(panel.run({},signal,true,assert.fail),/pak01_dir\.vpk/);
});

test('quick test requests only observed core POV and effects, then full plan can resume',async()=>{
  const ui=setup(success);
  await ui.refresh(['ak-47','awp','desert eagle','step','p250','m4a1-s','m4a4']);
  const agents=[];
  assert.equal(ui.panel.brief().remaining,7);
  await ui.panel.run({},ui.actions.signal,'quick',async key=>{
    assert.match(ui.panel.brief().progress,/CT\/T/);
    agents.push(key);
  });
  assert.equal(ui.panel.brief().progress,'');
  assert.equal(ui.panel.brief().remaining,1);
  assert.equal(ui.panel.brief().wav,1);
  assert.deepEqual(agents,['v4-A']);
  assert.deepEqual(ui.calls.map(c=>c.weapon),['ak-47','awp','desert eagle','step','m4a1-s','m4a4']);
  assert.deepEqual(ui.retry,['ak-47','awp','desert eagle','m4a1-s','m4a4']);
  assert.ok(ui.calls.every(c=>c.identity==='v4-A'&&c.extract));
  assert.match(ui.nodes['plan-coverage'].textContent,/POV в кэше · ak-47, awp, desert eagle, m4a1-s, m4a4.*1\nWAV в кэше · step/);
  await ui.panel.run({},ui.actions.signal,'quick');
  assert.equal(ui.calls.length,6);
  await ui.panel.run({},ui.actions.signal,true);
  assert.deepEqual(ui.calls.slice(6).map(c=>c.weapon),['p250']);
  ui.panel.reset();
  assert.equal(ui.nodes['plan-coverage'].textContent,'');
});

test('quick plan does not invent absent weapons or report a missing WAV as ready',async()=>{
  const ui=setup(()=>{throw Object.assign(Error('missing'),{status:422})});
  await ui.refresh(['other','step']);
  await ui.panel.run({},ui.actions.signal,'quick');
  assert.deepEqual(ui.calls.map(c=>c.weapon),['step']);
  assert.match(ui.nodes['plan-coverage'].textContent,/WAV в кэше · нет/);
  assert.match(ui.nodes['plan-summary'].textContent,/ошибок: 1/);
  await ui.refresh(['awp','step']);
  await assert.rejects(ui.panel.run({},ui.actions.signal,'quick',async()=>{
    throw Object.assign(Error('changed'),{status:409});
  }),/changed/);
  assert.equal(ui.calls.length,1);
  assert.equal(ui.nodes['plan-coverage'].textContent,'');
});

test('cached M4A1 audio does not establish a matching shot variant',async()=>{
  const nodes={},signal=new AbortController().signal;
  const doc={createElement:element,getElementById:id=>nodes[id]??=element()};
  const panel=assetPanel(doc,async(_,body)=>({identity:'rev',items:body.effects.map(key=>({
    kind:'effect',names:[key],key,status:'ready',detail:'PCM WAV',selectable:false
  }))}),assert.fail);
  await panel.refresh({},[],new Map([['m4a1','M4A1']]),signal);
  assert.match(nodes['plan-coverage'].textContent,/M4A1 · звук предположительный/);
  await panel.refresh({},[],new Map([['usps','USP-S'],['smoke','smoke'],['hegrenade','HE']]),signal);
  assert.match(nodes['plan-coverage'].textContent,/Состояние глушителя не записано/);
  assert.match(nodes['plan-coverage'].textContent,/нет подтверждённого WAV для SmokeGrenade/);
  assert.match(nodes['plan-coverage'].textContent,/пример детонации/);
  await panel.refresh({},[],new Map([['awp','AWP']]),signal);
  assert.doesNotMatch(nodes['plan-coverage'].textContent,/M4A1/);
});

test('portable report preserves previous failure across reopening without echoing private strings',async()=>{
  const secret='D:/private/Player_123.dem';
  const ui=setup(()=>{throw Object.assign(Error('Нет подходящего VSND '+secret),{status:422})});
  await ui.refresh(['step',secret]);
  assert.match(ui.panel.snapshot(),/не запускалась/);
  await ui.panel.run({},ui.actions.signal,'quick',async()=>{throw Error(secret)});
  await ui.refresh(['step',secret]);
  assert.match(ui.panel.snapshot(),/CT\/T сбой, WAV 422 нет VSND/);
  assert.doesNotMatch(JSON.stringify(ui.panel.brief()),/private|Player_123|dem/);
  assert.doesNotMatch(ui.panel.snapshot(),/private|Player_123|dem/);
  ui.panel.reset();
  assert.doesNotMatch(ui.panel.snapshot(),/422/);
});

test('portable report identifies fatal stop before POV and WAV, no raw CLI output',async()=>{
  const ui=setup(assert.fail);
  await ui.refresh(['awp','step']);
  await assert.rejects(ui.panel.run({},ui.actions.signal,'quick',async()=>{
    throw Object.assign(Error('Истекло время C:/user/data'),{limited:true,status:422});
  }));
  assert.match(ui.panel.snapshot(),/остановлена · POV\/WAV 0\/2 · CT\/T лимит CLI/);
  assert.doesNotMatch(ui.panel.snapshot(),/user/);
});

test('quick retry uses the active PB label, not the canonical M4 cache key',async()=>{
  const nodes={},retry=[],calls=[];
  const doc={createElement:element,getElementById:id=>nodes[id]??=element()};
  const signal=new AbortController().signal;
  const panel=assetPanel(doc,async(url,body)=>{
    if(url.endsWith('/asset-plan'))return {identity:'v4-A',items:[
      {kind:'pov',key:'m4a1-s',names:['M4A1'],status:'invalid',selectable:true},
      {kind:'pov',key:'m4a4',names:['M4A4'],status:'ready',selectable:false}
    ]};
    calls.push(body.weapon);
    return {...success(body),status:'partial',selectable:false};
  },w=>retry.push(w));
  await panel.refresh({},['M4A1','M4A4'],new Map(),signal);
  assert.equal(panel.brief().remaining,1);
  await panel.run({},signal,'quick');
  assert.equal(panel.brief().remaining,0);
  assert.match(panel.snapshot(),/POV полностью 1 · частично 1/);
  assert.match(panel.snapshot(),/M4A1-S Частично · M4A4 В кэше/);
  await panel.run({},signal,'quick');
  assert.deepEqual(calls,['m4a1-s']);
  assert.deepEqual(retry,['M4A1']);
});

test('primary preparation includes pistol POV after quick WAV preparation and retries only unresolved work',async()=>{
  const nodes={},calls=[],retry=[],signal=new AbortController().signal;
  const doc={createElement:element,getElementById:id=>nodes[id]??=element()};
  const entries=[
    ['pov','glock-18','Glock-18','missing'],['pov','usp-s','USP-S','invalid'],
    ['pov','p250','P250','partial'],['pov','awp','AWP','ready'],
    ['effect','usps','USP-S','missing'],['effect','glock','Glock-18','missing'],
    ['effect','step','step','missing'],['effect','smoke','smoke','unsupported']
  ].map(([kind,key,name,status])=>({kind,key,names:[name],status,selectable:!['ready','unsupported'].includes(status)}));
  let fail=true;
  const panel=assetPanel(doc,async(url,body)=>{
    if(url.endsWith('/asset-plan'))return {identity:'rev',items:entries};
    const item=entries.find(e=>e.key===body.weapon);
    assert.equal(body.identity,'rev');
    assert.equal(body.extract,true);
    assert.equal(url,'/api/3d-viewer/'+(item.kind==='effect'?'effect':'viewmodel'));
    calls.push(item.key);
    if(fail&&item.key==='glock-18'){fail=false;throw Object.assign(Error('VPK'),{status:422})}
    return {...item,status:item.key==='usp-s'?'partial':'ready',selectable:false};
  },name=>retry.push(name));
  let checked=0,done;
  doc.getElementById('plan-auto').click=()=>{done=panel.run({},signal,true)};
  panel.prepareInline(()=>checked++);
  assert.equal(checked,1);
  assert.equal(done,undefined);
  const effects=replayEffects(eventCues({noises:['shooting','shooting','footstep','running']
    .map((noiseType,i)=>({tick:i+1,steamId:1n,noiseType})),bombs:[],nades:[]}),
    cue=>cue.tick===1?'USP-S':'Glock-18');
  assert.deepEqual([...effects.keys()],['usps','glock','step']);
  await panel.refresh({},['Glock-18','USP-S','P250','AWP'],effects,signal);
  assert.deepEqual(calls,[]);
  await panel.run({},signal,'quick');
  assert.deepEqual(calls,['usps','glock','step']);
  assert.equal(panel.brief().remaining,3);
  panel.prepareInline(assert.fail);
  await done;
  assert.deepEqual(calls.slice(3),['glock-18','usp-s','p250']);
  assert.match(panel.snapshot(),/Glock-18 422 VPK/);
  assert.equal(panel.brief().remaining,1);
  panel.prepareInline(assert.fail);
  await done;
  assert.deepEqual(calls.slice(6),['glock-18']);
  assert.deepEqual(retry,['USP-S','P250','Glock-18']);
  assert.equal(panel.brief().remaining,0);
  assert.match(panel.snapshot(),/Glock-18 В кэше · USP-S Частично/);
});

test('only a confirmed desktop frame may claim a replay once per map and installation revision across iframe replacements',()=>{
  const frame={},parent={document:{getElementById:id=>id==='viewerFrame'?frame:null}};
  const view={parent,top:parent,frameElement:frame,location:{protocol:'http:',hostname:'127.0.0.1'}};
  const match='1234567890abcdef',identity='v4-'+'1'.repeat(20);
  const start=(frame,id=match,key=identity)=>claimPreparation(frame,id,'map',key);
  for(const other of [{frameElement:null},{frameElement:{}},{top:{}},{location:{protocol:'http:',hostname:'example.com'}}])
    assert.equal(start({...view,...other}),false);
  assert.equal(start(view,'bad'),false);
  assert.equal(start(view,match,''),false);
  assert.equal(claimPreparation(view,match,undefined,identity),false);
  assert.equal(start(view),true);
  assert.equal(start({...view},'1234567890abcde0'),true);
  assert.equal(start({...view}),false);
  assert.equal(claimPreparation(view,match,'map-r1',identity),true);
  assert.equal(claimPreparation(view,match,'map-r1',identity),false);
  assert.equal(start(view),false);
  assert.equal(start(view,match,'v4-'+'2'.repeat(20)),true);
});

test('unverified installation stays manual, switching to 2D stops automatic work after the current item',async()=>{
  const nodes={},doc={createElement:element,getElementById:id=>nodes[id]??=element()};
  const calls=[],signal=new AbortController().signal,first=Promise.withResolvers();
  let verified;
  const panel=assetPanel(doc,async(url,body)=>{
    if(verified==='broken')return {identity:'rev',auto_ready:true,items:null};
    if(url.endsWith('/asset-plan'))return {identity:'rev',auto_ready:verified,detail:'missing gameinfo.gi',
      items:['glock','usps','step'].map(key=>({kind:'effect',key,status:'missing',selectable:true}))};
    calls.push(body.weapon);
    await first.promise;
    return {kind:'effect',key:body.weapon,status:'ready',selectable:false};
  },assert.fail);
  const refresh=()=>panel.refresh({},[],new Map(),signal);
  await refresh();
  assert.equal(panel.automaticIdentity(),undefined);
  verified=false;await refresh();
  assert.equal(panel.automaticIdentity(),undefined);
  assert.match(panel.installationIssue(),/gameinfo/);
  verified='broken';await refresh();
  assert.equal(panel.automaticIdentity(),undefined);
  assert.equal(panel.brief().identified,false);
  verified=true;await refresh();
  assert.equal(panel.automaticIdentity(),'rev');
  const run=panel.run({},signal,true);
  panel.requestStop();
  first.resolve();
  await run;
  assert.deepEqual(calls,['glock']);
  assert.match(panel.brief().lastRun,/остановлена/);
  assert.equal(panel.automaticIdentity(),undefined);
  await panel.run({},signal,true);
  assert.deepEqual(calls,['glock','usps','step']);
});

test('verified desktop startup publishes only ready observed WAVs before unrelated POV work',async()=>{
  const nodes={},doc={createElement:element,getElementById:id=>nodes[id]??=element()};
  const items=[['pov','awp'],['pov','glock-18'],['pov','usp-s'],['pov','knife'],
    ['effect','step'],['effect','usps'],['effect','glock'],['effect','smoke'],['effect','mp9']]
    .map(([kind,key])=>({kind,key,names:[key],selectable:!['glock','smoke','usp-s'].includes(key),
      status:key==='smoke'?'unsupported':key==='glock'?'ready':key==='usp-s'?'partial':'missing'}));
  const calls=[], signal=new AbortController().signal;
  let verified=false;
  const panel=assetPanel(doc,async(url,{weapon})=>{
    if(url.endsWith('/asset-plan'))return {identity:'rev',items,auto_ready:verified};
    calls.push(weapon);
    const item=items.find(e=>e.key===weapon);
    if(weapon==='mp9')throw Object.assign(Error('conflict'),{status:409});
    return {...item,status:weapon==='usps'?'partial':'ready',selectable:false};
  },gun=>calls.push('rig '+gun),revision=>calls.push(revision));
  const start=()=>panel.run({},signal,true,undefined,{effectReady:(key,rev)=>calls.push(rev+' '+key)});
  await panel.refresh({},[],new Map(),signal);
  await assert.rejects(start(),/проверенной установки/);
  verified=true;
  await panel.refresh({},[],new Map(),signal);
  await start();
  assert.deepEqual(calls,['rev','rev','step','rev step','usps','glock-18','rig glock-18',
    'awp','rig awp','knife','rig knife','mp9',null]);
  assert.equal(panel.brief().identified,false);
});
