import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {JSDOM} from 'jsdom';

const web=new URL('../../vodcoach/web/',import.meta.url);
const html=readFileSync(new URL('index.html',web),'utf8');
const tactical=readFileSync(new URL('tactical.js',web),'utf8');
const flush=()=>new Promise(resolve=>setImmediate(resolve));
function report(match_id,steamid='1'){
  return {match_id,steamid,analysis_version:5,map_name:'de_nuke',players:{[steamid]:{name:'player'}},
    rounds:[{round:1,start_tick:10,end_tick:900,player_side:'CT'}],personal_stats:{},
    kills:[{attacker:steamid,victim:'9',round:1,tick:100,weapon:'AWP'}]};
}
async function viewer(t){
  const dom=new JSDOM(html,{url:'http://localhost/',runScripts:'outside-only',pretendToBeVisual:true});
  const w=dom.window,$=s=>w.document.querySelector(s),calls=[];
  t.after(()=>w.close());
  w.scrollTo=w.HTMLElement.prototype.scrollIntoView=()=>{};
  w.fetch=async()=>({ok:true,json:async()=>[]});
  w.mock=(url,options={})=>{
    if(url==='/api/analyses')return Promise.resolve([report('A'),report('B','2')]);
    if(url.startsWith('/api/captain?'))return Promise.resolve({total:1,items:[{
      id:'card',title:'Contact',kind:'fact',contact:{match_id:'P'},event:{round:1,tick:100}
    }]});
    if(!/^\/api\/(3d-viewer\/map|captain\/|analyses\/|explain-|faceit\/|development\/.*proof|jobs)/.test(url))return Promise.resolve([]);
    const p=Promise.withResolvers();
    calls.push({url,...options,...p});
    return p.promise; // deliberately ignores abort
  };
  w.eval($('script:not([src])').textContent+'\n'+tactical.replace('  function browserCopy()', '  window.project=browserLessons;function browserCopy()')+`
    const realApi=api;
    api=(url,opts)=>opts?.overview?realApi(url,opts):window.mock(url,opts);
    renderAnalysis=()=>{window.rendered=analysis.match_id; window.tactical.refresh()};
    window.drawClock=(n,t)=>{roundNum=n;drawGlobalHud([],t,20);return document.querySelector(".map-hud-clock").textContent};
    window.coachSamples=rows=>{snapshotsByRound=Map.groupBy(rows,p=>p.round)};
    window.state=()=>({analysis,selected,faceitNames});
    window.localFocus=()=>page("3d","episode",new URLSearchParams({focus:"1",round:1,tick:100,speed:1}));
    window.pinPractice=(a,r)=>reportRevisions.set(a,r);
    window.bindLocal=(report,id)=>{
      reportContexts.set(report,id);
      installReport(report,report.match_id,report.steamid);
    };
    window.renderMatchCenter=renderMatchCenter;window.buildMatchTeamContext=buildMatchTeamContext;
  `);
  const click=s=>{assert.ok($(s),s);$(s).click()};
  const nav=name=>click('#nav [data-page="'+name+'"]');
  const open=id=>click('[data-match="'+id+'"]');
  const requests=kind=>calls.filter(c=>c.url.includes(kind));
  const latest=kind=>requests(kind).at(-1);
  nav('history');await flush();
  return {w,$,nav,open,click,requests,latest};
}

test('last history click wins even after abort and FACEIT cannot overwrite newer names',async t=>{
  const {w,nav,open,latest}=await viewer(t);
  open('A');open('B');
  latest('analyses/B').resolve(report('B','2'));await flush();
  const names=latest('faceit');
  latest('analyses/A').resolve(report('A'));await flush();
  assert.equal(w.rendered,'B');
  nav('history');await flush();open('A');
  latest('analyses/A').resolve(report('A'));await flush();
  latest('faceit').resolve({players:{1:{nickname:'new'}}});await flush();
  names.resolve({players:{2:{nickname:'old'}}});await flush();
  assert.deepEqual(Object.keys(w.state().faceitNames),['1']);
});

test('A B A, closed page and mismatched history responses cannot select a report',async t=>{
  const {w,$,open,latest,nav}=await viewer(t);
  open('A');const first=latest('analyses/A');
  open('B');open('A');
  assert.ok(first.signal.aborted);
  first.reject(Error('old'));
  latest('analyses/B').resolve(report('B','2'));await flush();
  assert.ok($('[data-match="A"]').disabled);
  latest('analyses/A').resolve(report('A','2'));await flush();
  assert.equal(w.state().analysis,null);
  assert.match($('[data-match="A"]').textContent,/Повторить/);
  open('A');nav('review');latest('analyses/A').resolve(report('A'));await flush();
  assert.equal(w.state().analysis,null);
});

const answer=(text,player='1')=>({text,episodes:[{source:'kills',player,round:1,tick:100,index:0}]});
async function coach(t){
  const v=await viewer(t);
  v.open('A');v.latest('analyses/A').resolve(report('A'));await flush();
  v.nav('coach');
  return v;
}

test('general Coach stale rejection never changes new pending action or links',async t=>{
  const {w,$,click,nav,open,latest,requests}=await coach(t);
  click('#coachBtn');click('#coachBtn');
  const a=latest('explain-demo');
  assert.equal(requests('explain-demo').length,1);
  assert.equal(a.signal,undefined);
  nav('history');await flush();open('B');latest('analyses/B').resolve(report('B','2'));await flush();
  nav('coach');click('#coachBtn');
  const b=latest('explain-demo');
  assert.equal(b.body.analysis.steamid,'2');
  a.reject(Error('late failure'));await flush();
  assert.ok($('#coachBtn').disabled);
  assert.doesNotMatch($('#coachOutput').textContent,/late failure/);
  b.resolve(answer('for B','2'));await flush();
  const links=$('#coachOutput').querySelectorAll('button');
  assert.equal(links.length,2);
  assert.match($('#coachOutput').textContent,/for B/);
  w.state().analysis.revision='changed';
  for(const button of links)button.click();
  assert.equal($('#page-coach').hidden,false);
  click('#coachBtn');latest('explain-demo').reject(Error('retry'));await flush();
  assert.equal($('#coachBtn').disabled,false);
  click('#coachBtn');latest('explain-demo').resolve({...answer('wrong','2'),match_id:'A'});await flush();
  assert.doesNotMatch($('#coachOutput').textContent,/wrong/);
});

test('same report after navigation cannot revive a pending Coach operation',async t=>{
  const {w,$,click,nav,latest,requests}=await coach(t);
  click('#coachBtn');nav('review');nav('coach');click('#coachBtn');
  assert.equal(requests('explain-demo').length,1);
  latest('explain-demo').resolve(answer('stale'));await flush();
  assert.doesNotMatch($('#coachOutput').textContent,/stale/);
  click('#coachBtn');assert.equal(requests('explain-demo').length,2);
  w.dispatchEvent(new w.Event('pagehide'));
  latest('explain-demo').reject(Error('closed'));await flush();
  assert.doesNotMatch($('#coachOutput').textContent,/closed/);
});

test('episode role A B A discards stale result and allows explicit retry',async t=>{
  const {w,$,click,nav,latest,requests}=await coach(t);
  nav('episodes');click('[data-review]');
  const first=latest('explain-moment');
  assert.equal(first.body.finding.match_id,'A');
  nav('coach');
  for(const value of ['anchor','']){
    const role=$('[data-assignment="R1"]');
    role.value=value;role.dispatchEvent(new w.Event('change',{bubbles:true}));
  }
  nav('episodes');click('[data-review]');
  assert.equal(requests('explain-moment').length,1);
  first.resolve({text:'obsolete'});await flush();
  assert.doesNotMatch($('#coachEpisodes').textContent,/obsolete/);
  click('[data-review]');latest('explain-moment').reject(Error('failure'));await flush();
  assert.equal($('[data-review]').disabled,false);
  click('[data-review]');latest('explain-moment').resolve({text:'valid response'});await flush();
  assert.match($('#coachEpisodes').textContent,/valid response/);
  nav('coach');click('[data-coach-episode-tick]');
  assert.equal(readyViewer(w,'A').at(-1).target.focus,'1');
});

test('proof and history compete for a single opening, stale proof failure stays silent',async t=>{
  const {w,$,nav,open,latest}=await coach(t);
  nav('history');await flush();
  const proof=w.document.createElement('button');
  Object.assign(proof.dataset,{proof:'3D',reportId:'P',revision:'rev',round:'1',tick:'100',signal:'kill'});
  const row=w.document.createElement('div');
  row.append(proof,w.document.createElement('output'));
  $('#page-history').append(row);
  open('B');proof.click();
  const late=latest('/proof/');
  assert.ok(latest('analyses/B').signal.aborted);
  latest('analyses/B').resolve(report('B','2'));await flush();
  assert.equal(w.rendered,'A');
  open('A');late.reject(Error('obsolete proof'));await flush();
  assert.doesNotMatch($('#jobStatus').textContent,/obsolete proof/);
  assert.equal(proof.disabled,false);
  proof.click();latest('/proof/').resolve(report('P'));await flush();
  assert.equal(readyViewer(w,'P').at(-1).target.tick,'100');
  latest('analyses/A').resolve(report('A'));await flush();
  assert.equal(w.rendered,'P');
});

test('analysis starts after a history click, later history supersedes result without cancelling job',async t=>{
  const {w,$,open,latest,click,nav}=await viewer(t);
  $('#demoPath').value='fixture.dem';
  click('#scanBtn');latest('jobs').resolve({job_id:'s'});await flush();
  latest('jobs/s').resolve({status:'done'});await flush();
  latest('jobs/s/result').resolve({result:{match_id:'C',players:[{steamid:'3',name:'P'}]}});await flush();
  click('#players .player');
  open('A');click('#analyzeSelected');
  const job=latest('jobs');
  assert.equal(job.body.steamid,'3');
  latest('analyses/A').resolve(report('A'));job.resolve({job_id:'a'});await flush();
  assert.equal(w.state().analysis,null);
  latest('jobs/a').resolve({status:'done'});await flush();
  const result=latest('jobs/a/result');
  nav('history');await flush();open('B');latest('analyses/B').resolve(report('B','2'));await flush();
  result.resolve({result:report('C','3')});await flush();
  assert.equal(w.rendered,'B');
  assert.equal(w.state().selected,'2');
  assert.equal($('#scanBtn').disabled,false);
});

test('Captain labels only the exact revision clock and separates the note from the verified contact',async t=>{
  const {w,$,nav,click}=await coach(t),report=w.state().analysis,original=w.mock;
  const revision='a'.repeat(64);
  w.pinPractice(report,revision);
  report.tick_rate=10;report.rounds[0].freeze_end_tick=20;
  const card={id:'card',title:'Учебный пример',note:'Личная трактовка',kind:'observation',
    category:'position',source:'kills[0]',status:'check',revision,
    contact:{match_id:'A',index:0,round:1,tick:100},
    event:{round:1,tick:100,index:0,player:'1',action:'kill',source:'kills'}};
  w.mock=(url,opts)=>url.startsWith('/api/captain?')?
    Promise.resolve(url.includes('q=missing')?{total:0,items:[]}:{total:1,items:[card]}):original(url,opts);
  const show=async()=>{nav('review');nav('knowledge');await flush();return $('#cap-results').textContent};
  assert.match(await show(),/Личное наблюдение.*Позиция.*не подтверждает вывод автора.*Раунд 1 · 00:08/s);
  assert.doesNotMatch($('#cap-results').textContent,/kills\[|кадр|тик /i);
  $('#cap-filter [name=q]').value='missing';click('#cap-filter button');await flush();
  assert.match($('#cap-results').textContent,/Нет совпадений/);
  click('#cap-reset');await flush();assert.ok($('#cap-results [data-mode]'));
  card.revision='b'.repeat(64);assert.match(await show(),/время неизвестно/);
  card.revision=revision;card.event.player='2';assert.match(await show(),/время неизвестно/);
  card.event.player='1';report.rounds[0].time_known=false;assert.match(await show(),/время неизвестно/);
  card.kind='fact';card.status='stale';
  const stale=await show();
  assert.match(stale,/Контакт не подтверждён/);
  assert.doesNotMatch(stale,/Личная трактовка|00:08/);
  assert.equal($('#cap-results [data-mode]'),null);
});

test('Captain source cannot open after navigation or redirect to another report',async t=>{
  const {w,$,nav,click,latest}=await coach(t);
  const selector='[data-card="card"][data-mode="3D"]';
  nav('knowledge');await flush();click(selector);
  const req=latest('captain/');
  nav('history');await flush();
  req.resolve({report:report('P'),event:{player:'1',round:1,tick:100}});await flush();
  assert.ok(req.signal.aborted);
  assert.equal(w.rendered,'A');
  nav('knowledge');await flush();click(selector);
  latest('captain/').resolve({report:report('wrong'),event:{player:'1',round:1,tick:100}});await flush();
  assert.equal(w.rendered,'A');
  assert.equal($(selector).disabled,false);
  click(selector);
  latest('captain/').resolve({report:report('P'),event:{player:'1',round:1,tick:100}});await flush();
  assert.equal(w.rendered,'P');
  assert.equal(readyViewer(w,'P').at(-1).target.tick,'100');
});

test('general role change while pending and valid 2D link use current report',async t=>{
  const {w,$,click,latest}=await coach(t);
  click('#coachBtn');
  const role=$('[data-assignment="R1"]');
  role.value='anchor';role.dispatchEvent(new w.Event('change',{bubbles:true}));
  latest('explain-demo').resolve(answer('obsolete'));await flush();
  assert.equal($('#coachBtn').disabled,false);
  assert.doesNotMatch($('#coachOutput').textContent,/obsolete/);
  click('#coachBtn');
  assert.equal(latest('explain-demo').body.analysis.round_roles[1],'anchor');
  latest('explain-demo').resolve(answer('new'));await flush();
  click('#coachOutput button');await flush();
  assert.equal($('#page-replay').hidden,false);
  assert.equal(w.state().analysis.match_id,'A');
});

test('revision changes while pending and scan player cannot replace report identity',async t=>{
  const {w,$,click,latest}=await coach(t);
  click('#coachBtn');
  w.state().analysis.revision='updated';
  latest('explain-demo').resolve(answer('obsolete'));await flush();
  assert.doesNotMatch($('#coachOutput').textContent,/obsolete/);
  assert.equal($('#coachBtn').disabled,false);
  $('#demoPath').value='fixture.dem';
  click('#scanBtn');latest('jobs').resolve({job_id:'s'});await flush();
  latest('jobs/s').resolve({status:'done'});await flush();
  latest('jobs/s/result').resolve({result:{match_id:'C',players:[{steamid:'3',name:'P'}]}});await flush();
  const names=latest('faceit');
  click('#players .player');
  names.resolve({players:{3:{nickname:'stale'}}});await flush();
  assert.ok($('#players .player').classList.contains('active'));
  assert.equal($('#players .player').textContent,'P');
  assert.equal(w.state().selected,'1');
  click('#coachBtn');
  assert.equal(latest('explain-demo').body.analysis.steamid,'1');
});

async function tacticsFixture(t,freezeClock=false){
  const v=await coach(t);
  const {w,nav,click,$,latest}=v;
  const report=w.state().analysis;
  report.smoke_effects=[];
  report.map_snapshots=[{steamid:'1',eye:true,view_recorded:true}];
  let now=0;
  Object.defineProperty(w.performance,'now',{value:()=>freezeClock?0:now});
  t.mock.timers.enable({apis:['setTimeout']});
  w.setTimeout=setTimeout;
  w.clearTimeout=clearTimeout;
  const advance=async ms=>{now+=ms;t.mock.timers.tick(ms);await flush()};
  const enter=()=>nav('tactical');
  const start=()=>click('#ti-refresh-tactics');
  const label=()=>$('#ti-map-health').textContent;
  const busy=()=>$('#ti-refresh-tactics').disabled;
  enter();
  assert.match(latest('viewer/map').url,/status_only/);
  return {...v,advance,enter,start,label,busy,report};
}
const ready={status:'ready',cache_key:'key'};
const prepared={tactical_map_key:'key',tactical_episodes:[]};

test('tactical status timeout, bounded preparing and manual retry',async t=>{
  const {latest,advance,label,busy,start,requests,report}=await tacticsFixture(t);
  const initial=latest('viewer/map');
  await advance(30000);
  assert.ok(initial.signal.aborted);
  assert.match(label(),/истекло/);
  start();latest('viewer/map').resolve({status:'preparing'});await flush();
  await advance(5000);
  assert.match(latest('viewer/map').url,/status_only/);
  latest('viewer/map').resolve({status:'preparing'});await flush();
  await advance(65*60000);
  assert.equal(requests('viewer/map').length,3);
  assert.equal(requests('/tactics?').length,0);
  assert.equal(busy(),false);
  start();latest('viewer/map').resolve(ready);await flush();
  latest('/tactics?').resolve(prepared);await flush();
  assert.equal(report.tactical_map_key,'key');
  assert.match(label(),/Обновлено/);
});

test('leaving tactics clears delay and aborts status, late ready never submits refresh',async t=>{
  const {latest,nav,enter,start,advance,requests,busy}=await tacticsFixture(t);
  start();latest('viewer/map').resolve({status:'preparing'});await flush();
  nav('coach');await advance(5000);
  assert.equal(requests('viewer/map').length,2);
  enter();start();latest('viewer/map').resolve({status:'preparing'});await flush();
  await advance(5000);
  const old=latest('viewer/map');
  nav('coach');enter();
  assert.ok(old.signal.aborted);
  assert.match(latest('viewer/map').url,/status_only/);
  latest('viewer/map').resolve(ready);old.resolve(ready);await flush();
  assert.equal(requests('/tactics?').length,0);
  assert.equal(busy(),false);
});

test('submitted tactical POST may finish after departure or timeout without mutating A after return',async t=>{
  const {latest,nav,enter,start,advance,requests,busy,label,report}=await tacticsFixture(t);
  start();latest('viewer/map').resolve(ready);await flush();
  const old=latest('/tactics?');
  assert.equal(old.signal,undefined);
  nav('coach');enter();latest('viewer/map').resolve(ready);await flush();
  assert.match(label(),/Сервер может/);
  assert.equal(requests('/tactics?').length,1);
  start();old.resolve(prepared);await flush();
  assert.ok(busy());
  assert.equal(report.tactical_map_key,undefined);
  latest('viewer/map').resolve(ready);await flush();
  const second=latest('/tactics?');
  await advance(120000);
  assert.equal(busy(),false);
  assert.match(label(),/истекло.*Сервер может/);
  start();second.reject(Error('obsolete'));await flush();
  assert.ok(busy());
  assert.doesNotMatch(label(),/obsolete/);
});

test('tactical polling also stops by count if the monotonic clock does not advance',async t=>{
  const {start,latest,advance,requests,label,busy}=await tacticsFixture(t,true);
  start();
  for(let i=0;i<=780;i++){
    latest('viewer/map').resolve({status:'preparing'});
    await flush();
    await advance(5000);
  }
  assert.equal(requests('viewer/map').length,2+780);
  assert.equal(requests('/tactics?').length,0);
  assert.match(label(),/Лимит проверок/);
  assert.equal(busy(),false);
});

function fromViewer(w,matchId,message,origin=w.location.origin){
  const frame=w.document.querySelector('#viewerFrame');
  w.dispatchEvent(new w.MessageEvent('message',{source:frame.contentWindow,origin,
    data:{matchId,session:new URL(frame.src).searchParams.get('session'),...message}}));
}
function readyViewer(w,matchId){
  const frame=w.document.querySelector('#viewerFrame'),commands=[];
  assert.equal(new URL(frame.src).searchParams.get('match_id'),matchId);
  frame.contentWindow.postMessage=(d,origin)=>{
    assert.equal(origin,w.location.origin);
    if(d.type==='replay-seek')commands.push(d);
  };
  fromViewer(w,matchId,{type:'replay-ready'});
  return commands;
}

test('normal, episodes, Coach and sidebar reuse one document with last intent and ack',async t=>{
  const {w,$,nav,click,latest}=await coach(t);
  const frame=$('#viewerFrame'), changes=[];
  new w.MutationObserver(records=>changes.push(...records)).observe(frame,{attributes:true,attributeFilter:['src']});
  nav('3d');
  const first=frame.contentWindow;
  nav('episodes');click('[data-key-moment-tick]');
  const commands=readyViewer(w,'A');
  assert.equal(commands.length,1);
  const episode=commands[0];
  assert.equal(episode.target.tick,'100');
  assert.equal(episode.target.player,'1');
  nav('review');nav('3d');
  assert.equal(commands.at(-1).target,null);
  nav('coach');click('#coachBtn');latest('explain-demo').resolve(answer('ok'));await flush();
  $('#coachOutput').querySelectorAll('button')[1].click();
  const focus=commands.at(-1);
  assert.equal(focus.target.focus,'1');
  assert.equal(focus.target.resume,'0');
  assert.equal(frame.contentWindow,first);
  assert.equal(changes.length,1);
  const back={type:'return-2d',round:1,tick:100,player:'1',speed:2,seq:focus.seq};
  fromViewer(w,'A',back);
  assert.equal($('#page-3d').hidden,false);
  fromViewer(w,'A',{type:'replay-ack',seq:focus.seq,ok:true});
  fromViewer(w,'A',back,'https://wrong.invalid');
  fromViewer(w,'A',{...back,seq:episode.seq});
  assert.equal($('#page-3d').hidden,false);
  fromViewer(w,'A',back);await flush();
  assert.equal($('#page-replay').hidden,false);
});

test('different report revision and A B A require new sessions, old ready cannot seek',async t=>{
  const {w,$,nav,open,latest}=await coach(t);
  nav('3d');
  const frame=$('#viewerFrame');
  const old=readyViewer(w,'A')[0];
  w.state().analysis.revision='updated';
  nav('3d');
  assert.notEqual(new URL(frame.src).searchParams.get('session'),old.session);
  for(const [id,sid] of [['B','2'],['A','1']]){
    nav('history');await flush();open(id);latest('analyses/'+id).resolve(report(id,sid));await flush();
    nav('3d');
    assert.equal(new URL(frame.src).searchParams.get('match_id'),id);
  }
  const sent=[];
  frame.contentWindow.postMessage=d=>sent.push(d);
  fromViewer(w,'A',{type:'replay-ready',session:old.session});
  assert.equal(sent.length,0);
  assert.equal(readyViewer(w,'A').length,1);
});

test('local 3D checks the open owner after load and cancels stale A B A even on one match',async t=>{
  const {w,$,nav,click}=await coach(t);
  const pending=[],frame=$('#viewerFrame');
  w.fetch=(url,options)=>{
    if(!options?.headers?.['X-VOD-Report-Context'])return Promise.resolve({ok:true,json:async()=>[]});
    const p=Promise.withResolvers();
    pending.push({url,options,end:context=>p.resolve({ok:true,json:async()=>({context})})});
    return p.promise; // simulate a response arriving even after abort
  };
  function launch(sid,handle,focus=false){
    w.bindLocal(report('A',sid),handle);
    if(focus)w.localFocus();else nav('3d');
    assert(!frame.src.includes(handle));
    const commands=[];
    frame.contentWindow.postMessage=d=>{if(d.type==='replay-seek')commands.push(d)};
    fromViewer(w,'A',{type:'replay-ready',context:'bound-pb'});
    assert.equal(pending.at(-1).url,'/api/analyses/A/'+sid);
    assert.equal(pending.at(-1).options.headers['X-VOD-Replay-Context'],'bound-pb');
    return commands;
  }
  const a=launch('1','first-report'),first=frame.src;
  const b=launch('2','other-report');
  assert.notEqual(frame.src,first);
  const again=launch('1','reopened-report');
  pending[0].end('matched');pending[1].end('matched');await flush();
  assert.deepEqual([a.length,b.length,again.length],[0,0,0]);
  pending[2].end('matched');await flush();
  assert.equal(again.length,1);
  assert.equal(again[0].owner,'1');
  assert.doesNotMatch($('#viewerContext').textContent,/совпадают/);
  const seq=again[0].seq;
  fromViewer(w,'A',{type:'replay-ack',seq,player:'1',ok:true});
  assert.match($('#viewerContext').textContent,/совпадают/);
  fromViewer(w,'A',{type:'replay-player',seq,player:'2'});
  assert.match($('#viewerContext').textContent,/другого/);
  fromViewer(w,'A',{type:'replay-player',seq:seq-1,player:'1'});
  assert.doesNotMatch($('#viewerContext').textContent,/совпадают/);
  const closing=launch('1','close-report');
  click('#close3d');
  assert(pending[3].options.signal.aborted);
  pending[3].end('matched');await flush();
  assert.equal(closing.length,0);
  assert.equal(frame.src,'about:blank');
  const stale=launch('1','stale-report');
  pending[4].end('stale');await flush();
  assert.equal(stale.length,0);
  assert.equal(frame.src,'about:blank');
  assert.match($('#viewerContext').textContent,/заново/);
  for(const mismatch of [{player:'2'},{tick:101},{round:2}]){
    const sent=launch('1','bad-result',true);
    pending.at(-1).end('matched');await flush();
    fromViewer(w,'A',{type:'replay-ack',seq:sent[0].seq,ok:true,player:'1',round:1,tick:100,...mismatch});
    assert.equal(frame.src,'about:blank');
    assert.doesNotMatch($('#viewerContext').textContent,/совпадают/);
  }
});

test('round review has a distinct local action and output',async t=>{
  const {nav,click,latest,$}=await coach(t);
  nav('episodes');click('[data-round-review]');
  const req=latest('explain-moment');
  assert.equal(req.body.finding.scope,'round');
  assert.equal(req.body.finding.time_in_round,null);
  req.resolve({local:true,text:'round facts'});await flush();
  assert.match($('.round-answer').textContent,/round facts/);
  assert.doesNotMatch($('.ti-moment output').textContent,/round facts/);
});

test('tactical equipment belongs to selected player and cannot anticipate a late buy',async t=>{
  const {w,nav,$}=await coach(t);
  const a=w.state().analysis;
  a.tick_rate=64;
  a.rounds[0].freeze_end_tick=60;
  const buy=(steamid,tick,weapon)=>({event:'round_buy',round:1,tick,
    fields:{steamid,weapons:[weapon,'Flashbang'],armor:90,helmet:true,defuse_kit:true}});
  a.item_events=[buy('9',65,'Deagle'),buy('1',120,'AWP')];
  a.tactical_episodes=[100,121].map(tick=>({round:1,tick,kind:'test',context:{},evidence:{},
    participants:['1'],title:'fixture',side:'CT',conclusion:'ok',hypothesis:'?',start:60,end:150}));
  nav('tactical');
  const el=$('#ti-evidence');
  assert.equal(el.children[0].querySelectorAll('img').length,0);
  assert.deepEqual([...el.children[1].querySelectorAll('img')].map(img=>img.alt),
    ['AWP','Flashbang','Броня и шлем · 90','Набор для обезвреживания']);
});

test('economy distinguishes selected cash debit from team valuation and free spawn',async t=>{
  const {w,nav,$}=await coach(t);
  const a=w.state().analysis;
  a.rounds[0].own_equipment=850;
  a.item_events=[{event:'round_buy',round:1,fields:{steamid:'1',side:'CT',spent:650,weapons:['USP-S']}},
    {event:'round_buy',round:1,fields:{steamid:'9',side:'T',spent:200,weapons:['Glock-18']}}];
  nav('economy');
  const cells=$('[data-econ]').cells;
  assert.equal(cells[3].textContent,'650');
  assert.equal(cells[4].textContent,'850');
  for(const entry of a.item_events)assert.match(w.tactical.loadout(entry.fields),/бесплатно \(\$0\)/);
  assert.doesNotMatch(w.tactical.loadout({side:'CT',weapons:['Glock-18']}),/бесплатно/);
});

test('whole-match Coach needs no role or episode and all-round links check the selected player',async t=>{
  const {w,$,click,latest,requests}=await coach(t);
  assert.equal($('#page-coach [data-assignment]'),null);
  assert.equal(requests('explain-demo').length,0);
  click('#coachBtn');
  const req=latest('explain-demo');
  assert.equal(req.body.analysis.structured_review,true);
  const event={round:1,tick:100,index:0,source:'kills',action:'kill',player:'1'};
  req.resolve({local:true,text:'offline',facts:'match facts',round_reviews:[
    {round:1,reason:'round facts',alternative:'option',replies:[],
      events:[event,{...event,player:'2'}],timeline:['+0:01 AWP','foreign']}
  ]});
  await flush();
  const card=$('#coachOutput article');
  assert.match(card.textContent,/round facts.*option.*AWP/);
  assert.doesNotMatch(card.textContent,/foreign/);
  assert.equal(card.querySelectorAll('button').length,2);
  assert.match($('#coachState').textContent,/Локально/);
  w.state().analysis.revision='changed';
  card.querySelector('button').click();await flush();
  assert.equal($('#page-replay').hidden,true);
});

test('same-tick opening multikill keeps both filters, both victims and the local drill',async t=>{
  const {w,$,nav,click,latest}=await coach(t);
  const a=w.state().analysis;
  a.kills.push({...a.kills[0],victim:'8'});
  const events=a.kills.map((k,index)=>({index,player:'1',round:1,tick:100,action:'kill',source:'kills'}));
  const card={round:1,reason:'two confirmed kills',drill:'10 attempts',alternative:'option',
    replies:[],events,timeline:['first victim','second victim']};
  a.local_coach={reviews:[card]};
  nav('profile');
  assert.doesNotMatch($('.review-copy').textContent,/10 attempts|тик |\?/);
  assert.equal($('.review-copy').querySelectorAll('[data-proof="2D"]').length,2);
  nav('episodes');
  for(const id of [2,4]){
    click('[data-cat="'+id+'"]');
    const item=$('.ti-moment:not([hidden])');
    assert.ok(item);
    assert.match(item.textContent,/two confirmed kills/);
  }
  click('[data-round-review]');
  const req=latest('explain-moment');
  assert.deepEqual(Array.from(req.body.finding.evidence,k=>k.victim),['9','8']);
  req.resolve({local:true,text:'round evidence'});await flush();
  nav('coach');click('#coachBtn');
  latest('explain-demo').resolve({local:false,text:'model selection',facts:'local sequence',round_reviews:[card]});
  await flush();
  assert.match($('#coachOutput article').textContent,/10 attempts.*first victim.*second victim/s);
  assert.equal($('#coachOutput article').querySelectorAll('button').length,4);
  assert.doesNotMatch($('.coach-answer').textContent,/model selection/);
});

test('five-frag round exposes the middle shared tick with both victims and excludes unrelated events',async t=>{
  const {w,$,nav,click,latest}=await coach(t);
  const a=w.state().analysis;
  a.tick_rate=20;
  a.rounds[0].freeze_end_tick=50;
  a.kills=[100,150,150,300,610].map((tick,i)=>({...a.kills[0],tick,victim:String(i+2)}));
  a.kills.push({...a.kills[0],tick:150,attacker:'7',victim:'8'},
               {...a.kills[0],tick:150,phase:'post'}, {...a.kills[0],tick:150,teamkill:true},
               {...a.kills[0],tick:20});
  nav('episodes');
  assert.ok($('[data-kind="Эйс"]'));
  click('[data-cat="2"]');
  const item=$('.ti-moment:not([hidden])');
  assert.match(item.textContent,/одном кадре/);
  item.querySelector('[data-review]').click();
  const request=latest('explain-moment');
  const f=request.body.finding;
  assert.equal(f.metrics.tick,150);
  assert.deepEqual(Array.from(f.evidence,k=>k.victim),['3','4']);
  request.resolve({local:true,text:'offline evidence'});await flush();
  assert.match(item.querySelector('output').textContent,/offline evidence/);
});

test('weapon and trajectory filters stay within the current report and player',async t=>{
  const {open,latest,nav,click,$,w}=await viewer(t);
  const a=report('A');
  const b=report("B","2");
  for (const r of [a,b]) Object.assign(r.kills[0],{attacker_side:"CT",victim_side:"T"});
  a.kills.push({...a.kills[0],weapon:'weapon_m4a1_silencer',tick:161});
  const path={thrower_steamid:'1',points:[{x:1,y:2}],round:1,start_tick:18};
  a.grenade_trajectories=[{...path,type:'smoke'},{...path,type:'flash'},
    {...path,type:'enemy',thrower_steamid:'9'}];
  open('A');latest('analyses/A').resolve(a);await flush();
  nav('weapons');click('[data-choice=rifle]');
  assert.match($('#ti-weapons').textContent,/m4a1/i);
  assert.doesNotMatch($('#ti-weapons').textContent,/AWP/);
  assert.equal(w.state().analysis.kills.length,2);
  nav('utility');click('[data-choice=flash]');
  assert.equal($('[data-choice=enemy]'),null);
  assert.equal($('#ti-utility [data-throw]').dataset.throw,'1');
  nav('history');await flush();open('B');latest('analyses/B').resolve(b);await flush();
  nav('weapons');
  assert.equal($('#ti-weapons [aria-pressed=true]').dataset.choice,'');
  assert.match($('#ti-weapons').textContent,/AWP/);
});

test('utility separates unavailable effects, confirmed zeroes, summary and exact owner moments',async t=>{
  const {open,latest,nav,$,w}=await viewer(t);
  const a=report('A'),b=report('B','2');
  a.tick_rate=64;
  a.rounds[0].freeze_end_tick=50;
  const path={thrower_steamid:'1',round:1,type:'smoke',start_tick:114,points:[{x:1,y:2}]};
  a.grenade_trajectories=[path,{...path,start_tick:49},{...path,start_tick:901},
    {...path,round:2},{...path,thrower_steamid:'2'},{...path,thrower_steamid:null}];
  a.personal_stats.utility={available:true,throws:3,throws_source:'parser_stats',utility_damage:0,
    utility_damage_known:true,flash_assists:0,flash_assists_known:false,enemies_flashed:0};
  b.personal_stats.utility={available:true,throws:4,throws_source:'weapon_fire',by_type:{flashbang:4}};
  open('A');latest('analyses/A').resolve(a);await flush();nav('utility');
  const values=()=>Array.from(w.document.querySelectorAll('#ti-utility .ti-kpis strong'),n=>n.textContent);
  assert.deepEqual(values(),['3','0','—','—']);
  assert.match($('#ti-utility').textContent,/неполная/);
  assert.equal($('#ti-utility .ti-bar b').textContent,'2');
  assert.match($('.aq-throws').textContent,/00:01/);
  assert.equal($('.aq-throws').querySelectorAll('button').length,2);
  for(const el of $('.aq-throws').querySelectorAll('button')){
    const d=el.dataset;
    assert.deepEqual([d.reportId,d.focus,d.round,d.tick],['A','1','1','114']);
  }
  nav('history');await flush();open('B');latest('analyses/B').resolve(b);await flush();nav('utility');
  assert.deepEqual(values(),['4','—','—','—']);
  assert.equal($('#ti-utility .ti-bar b').textContent,'4');
  assert.equal($('#ti-utility [data-proof]'),null);
});

test('episode filters share one verified anchor, reject foreign evidence and expose unknown results',async t=>{
  const {w,$,nav,click}=await coach(t),a=w.state().analysis;
  a.tick_rate=10;Object.assign(a.rounds[0],{freeze_end_tick:20,winner_side:'CT',won:true});
  a.observations=[{kind:'awp_shot',round:1,tick:100,player:'1'},
    {kind:'awp_shot',round:1,tick:200,player:'1'},{kind:'throw',round:1,tick:300,player:'9'}];
  a.shot_events=[100,200].map(tick=>({round:1,tick,event:'weapon_fire',
    fields:{steamid:tick===100?'1':'9',weapon:'awp'}}));
  a.personal_stats.death_reviews=[{round:1,tick:200,review_category:'Ошибка'}];
  a.error_timeline=[{round:1,tick:100,is_error:true,replay:{match_id:'B',steamid:'1',tick:100,round:1}}];
  const show=()=>{nav('review');nav('episodes')};
  show();
  for(const id of [4,9]){
    click('[data-cat="'+id+'"]');
    assert.equal($('#aq-playlist').children.length,1);
    assert.match($('#aq-playlist').textContent,/Первый фраг.*AWP.*Победа.*00:08/);
    assert.equal($('.ti-moment:not([hidden])').dataset.tick,'100');
  }
  assert.match($('[data-cat="5"]').textContent,/· 0/);
  assert.match($('[data-cat="6"]').textContent,/· 0/);
  a.timeline={status:'partial'};a.rounds[0].won=false;
  show();
  assert.match($('#episodeOwner').textContent,/Неполная/);
  assert.match($('#aq-playlist').textContent,/Итог неизвестен/);
  assert.doesNotMatch($('#aq-playlist').textContent,/Первый фраг/);
  a.shot_events=[];a.kills=[];show();
  assert.equal($('#deathReviews [data-flat]'),null);
  assert.match($('#deathReviews').textContent,/Нет подтверждённых/);
});

test('playlist preserves one selected tick on return but resets on another report',async t=>{
  const {w,$,nav,click,open,latest}=await coach(t);
  const a=w.state().analysis;
  a.kills.push({...a.kills[0],tick:222,victim:'8'},{...a.kills[0],tick:222,victim:'7'});
  nav('episodes');click('[data-cat="2"]');
  assert.equal($('.ti-moment:not([hidden])').dataset.tick,'222');
  assert.equal($('.ti-moment:not([hidden]) .aq-feed').children.length,2);
  nav('review');nav('episodes');
  assert.equal($('#aq-playlist [aria-pressed=true] small').textContent,'—');
  assert.equal($('[data-cat="2"]').getAttribute('aria-pressed'),'true');
  nav('history');await flush();open('B');latest('analyses/B').resolve(report('B','2'));await flush();
  nav('episodes');
  assert.equal($('[data-cat="0"]').getAttribute('aria-pressed'),'true');
  assert.equal($('.ti-moment:not([hidden])').dataset.tick,'100');
});

test('comparison rejects identical players and clears stale selections and missing statistics',async t=>{
  const {w,$,nav}=await coach(t);
  const a=w.state().analysis;
  a.players['1'].match_team='A';
  a.players['9']={name:'peer',match_team:'B'};
  Object.assign(a.kills[0],{attacker_side:'T',victim_side:'CT'});
  a.kills.push({...a.kills[0],victim:'8'});
  nav('compare');
  assert.equal($('#compareResult .trend-proof').querySelectorAll('[data-focus="1"][data-proof="2D"]').length,2);
  assert.equal($('#compareResult .duel-chart'),null);
  assert.doesNotMatch($('.aq-ratios').textContent,/Рейтинг/);
  assert.equal($('.aq-ratios .aq-pair i'),null);
  assert.equal($('#compareResult .aq-rival:last-child .aq-kda').textContent,'— / — / —');
  $('#compareB').value=$('#compareA').value;$('#compareB').onchange();
  assert.match($('#compareResult').textContent,/двух разных/);
  delete a.players['9'];
  nav('review');nav('compare');
  assert.equal($('#compareA').disabled,true);
  assert.equal($('#compareB').value,'');
  assert.equal($('#compareResult .aq-pair'),null);
});

test('patterns count distinct rounds and filter evidence without touching library filters',async t=>{
  const {w,$,nav,click}=await coach(t);
  const a=w.state().analysis;
  a.rounds.push({round:2,start_tick:901,end_tick:1200,player_side:'CT'});
  a.tactical_episodes=[100,124,940,1000].map((tick,i)=>({tick,round:tick>900?2:1,kind:i===3?'other':'duel',
    title:'Test',player:'1',side:'CT',participants:['1'],context:{},evidence:{},start:tick-1,end:tick+1}));
  nav('tactical');
  assert.match($('[data-pattern=duel]').textContent,/2 р/);
  click('[data-pattern=duel]');
  assert.equal($('#ti-evidence article[data-kind=other]').hidden,true);
  assert.equal($('#ti-evidence article[data-kind=duel]').hidden,false);
});

test('comparison 3D anchors the selected opponent and excludes invalid and friendly kills',async t=>{
  const {w,$,nav,click}=await coach(t);
  const a=w.state().analysis;
  a.players['1'].match_team='A';
  a.players['9']={name:'peer',match_team:'B'};
  const duel={...a.kills[0],attacker_side:'T',victim_side:'CT',tick:750};
  a.kills=[{...duel,tick:5},{...duel,tick:200,teamkill:true},duel];
  nav('compare');
  const btn='.trend-proof [data-proof="3D"][data-focus="9"]';
  assert.equal($(btn).dataset.tick,'750');
  click(btn);await flush();
  const [{target}]=readyViewer(w,'A');
  assert.deepEqual([target.player,target.round,target.tick,target.anchor],['9','1','750','1']);
});

test('a foreign tactical event cannot become a selected player link',async t=>{
  const {w,$,nav}=await coach(t);
  const a=w.state().analysis;
  a.tactical_episodes=['2','1'].map(player=>({player,round:1,tick:100,title:'Test',kind:'test',context:{},evidence:{},participants:[player]}));
  nav('tactical');
  assert.equal($('#ti-evidence [data-tactic="0"]'),null);
  assert.ok($('#ti-evidence [data-tactic="1"]'));
});

test('Coach round switch isolates the timeline and rejects unknown actions',async t=>{
  const {w,$,click,latest}=await coach(t);
  const a=w.state().analysis;
  a.rounds.push({round:2,start_tick:901,end_tick:1200,player_side:'T'});
  a.kills.push({attacker:'9',victim:'1',round:2,tick:950});
  click('#coachBtn');
  const e={source:'kills',round:2,tick:950,index:1,player:'1',action:'death'};
  latest('explain-demo').resolve({local:true,text:'offline',facts:'summary',round_reviews:[
    {round:1,replies:[],events:[],timeline:[]},
    {round:2,replies:[],events:[e,{...e,action:'missing'}],timeline:['+0:07 · confirmed','invalid']}
  ]});
  await flush();
  const scope='#coachOutput .aq-rounds ';
  assert.equal($(scope+'article:not([hidden]) b').textContent,'Раунд 1 · CT');
  click(scope+'> .ti-row button:nth-child(2)');
  const card=$(scope+'article:not([hidden])');
  assert.match(card.textContent,/Раунд 2.*confirmed.*—/s);
  assert.equal(card.querySelector('button').dataset.anchor,'950');
  assert.doesNotMatch(card.textContent,/invalid|\+0:07/);
  assert.equal(card.querySelectorAll('button').length,2);
});

function practiceReport(id){
  const a=report(id);
  a.role_used='rifler';
  a.personal_stats.opening={wins:1,attempts:2};
  a.rounds.push({...a.rounds[0],round:2,start_tick:901,end_tick:1300});
  Object.assign(a.kills[0],{attacker_side:'CT',victim_side:'T'});
  a.kills.push({round:2,tick:950,attacker:'9',victim:'1',attacker_side:'T',victim_side:'CT'});
  a.local_coach={partial:false,duel_indices:[0,1],uncertain_rounds:[]};
  return a;
}

test('weekly marks follow an exact saved report and require a click',async t=>{
  const {w,$,nav,click}=await coach(t);
  const show=(id,revision)=>{
    const a=practiceReport(id);
    w.bindLocal(a,revision);
    w.pinPractice(a,revision.repeat(64));
    nav('training');
    return a;
  };
  const checked=()=>!!$('[data-plan]')?.checked;
  const a=show('A','a');
  assert.equal(checked(),false);
  assert.match($('#ti-training').textContent,/недоступна/);
  assert.equal($('#trainingPlan button').dataset.trainingTick,'950');
  click('[data-plan]');
  assert.equal($('#trainingFocus .ti-ring').textContent,'14%');
  assert.equal($('[data-complete-drill]'),null);
  nav('goals');nav('training');
  assert.ok(checked());
  show('B','b');assert.equal(checked(),false);
  show('A','c');assert.equal(checked(),false);
  const back=show('A','a');assert.ok(checked());
  click('[data-plan]');nav('training');assert.equal(checked(),false);
  back.personal_stats.opening.wins=3;
  back.personal_stats.utility={available:true,throws:3};
  nav('training');assert.equal($('[data-plan]'),null);
  assert.equal($('#trainingPlan button'),null);
  back.personal_stats=a.personal_stats;
  back.local_coach.uncertain_rounds=[1];
  nav('training');assert.equal($('[data-plan]'),null);
  back.local_coach.uncertain_rounds=[];
  back.kills[1].victim='2';
  nav('training');assert.equal($('[data-plan]'),null);
});

test('opening goal pools later same-side opportunities, never unknown results or other revisions',()=>{
  const sample=new Function(tactical.slice(tactical.indexOf('  function openingSample('),tactical.indexOf('  function sessionTasks('))+'return openingSample;')();
  const report=practiceReport('A'),revision='a'.repeat(64);
  const row=(match_id,seen,wins,total)=>({match_id,steamid:'1',revision:match_id.toLowerCase().repeat(64),
    seen,openings:wins+5,attempts:total+5,map_name:report.map_name,role_used:'rifler',first:{CT:[wins,total],T:[5,5]},opportunities:{CT:{opening_loss:total}}});
  const data={steamid:'1',groups:[{map:report.map_name,role:'rifler'}],matches:{
    A:row('A',2,1,2),B:row('B',3,0,1),C:row('C',4,3,3),D:row('D',1,0,2),
    E:row('E',5,null,3),F:row('F',6,0,0)}};
  const read=()=>sample(data,report,revision,'CT',1,2);
  assert.deepEqual(read(),{matches:2,wins:3,total:4});
  data.matches.B.attempts=null;
  assert.deepEqual(read(),{matches:1,wins:3,total:3});
  data.matches.B.attempts=6;
  data.matches.B.steamid='2';data.matches.C.role_used='awper';
  assert.deepEqual(read(),{matches:0,wins:0,total:0});
  data.matches.C.role_used='rifler';data.matches.C.map_name='de_mirage';
  assert.equal(read().matches,0);
  data.matches.A.revision='b'.repeat(64);
  assert.equal(read(),null);
});
test('owner catalogue combines map, type and evidence search and survives unavailable catalogue',async t=>{
  const {w,$,nav}=await coach(t);
  nav('knowledge');await flush();
  await w.tactical.library(['alpha','beta'].flatMap(map=>['contact','round_context'].map(kind=>({
    map,kind,round:1,start_tick:25,episode_id:map+kind,attacker:'<svg>',weapon:'awp',victim:'target'
  }))));
  const filter=(id,value)=>{const input=$(id);input.value=value;input.dispatchEvent(new w.Event('input',{bubbles:true}))};
  filter('#ti-library-map','beta');filter('#ti-library-kind','contact');filter('#ti-query','AWP');
  assert.equal($('#ti-found').textContent,'Показано · 1 из 4');
  assert.equal($('[data-topic]:not([hidden])').dataset.mapName,'beta');
  assert.equal($('[data-topic] svg'),null);
  filter('#ti-query','nothing');
  assert.match($('#ti-found').textContent,/Нет совпадений/);
  await w.tactical.library(null);
  assert.match($('#ti-knowledge').textContent,/Каталог недоступен/);
  assert.ok($('#cap-create'));
});

test('local Coach uses checked indices for exact links and ignores uncertain same-tick copies',async t=>{
  const {w,$,nav,click,requests}=await coach(t);
  const a=w.state().analysis;
  const k=a.kills[0];
  a.kills=[k,{...k,attacker:'7'},{...k,victim:'8'}];
  Object.assign(a.rounds[0],{freeze_end_tick:20,time_known:false});
  a.tick_rate=10;
  const step={round:1,tick:100,index:2,player:'1',action:'kill',source:'kills',exercise:'verified'};
  a.local_coach={duel_indices:[2],uncertain_rounds:[1],steps:[
    {...step,index:0},{...step,action:'other'},{...step,player:'7'},step
  ]};
  nav('episodes');
  assert.equal($('[data-kind="Мультикилл"]'),null);
  assert.equal($('[data-kind="Первый фраг раунда"]'),null);
  nav('coach');
  assert.match($('#page-coach').textContent,/Недостаточно данных/);
  assert.equal($('#page-coach').querySelectorAll('[data-local-step]').length,2);
  assert.match($('[data-local-step="3"]').closest('article').textContent,/R1 · —/);
  const calls=[];
  w.jump2D=(e,id,exact)=>calls.push([e.round,e.tick,id,exact]);
  w.coach3D=(round,tick)=>calls.push([round,tick]);
  click('[data-local-step="3"]:not([data-spatial])');
  click('[data-local-step="3"][data-spatial]');
  assert.deepEqual(calls,[[1,100,'1',true],[1,100]]);
  a.kills[2].attacker='7';
  click('[data-local-step="3"][data-spatial]');
  assert.equal(calls.length,2);
  assert.equal(requests('explain-').length,0);
});

test('desktop scan and report retain substitutes, switch sides and reject stale A after A B A',async t=>{
  const {w,$,click,requests,latest}=await viewer(t);
  $('#demoPath').value='fixture.dem';
  click('#scanBtn');latest('jobs').resolve({job_id:'s'});await flush();
  latest('jobs/s').resolve({status:'done'});await flush();
  const players=Array.from({length:11},(_,i)=>({steamid:String(i+1),name:i===10?'11':'P'+(i+1)}));
  latest('jobs/s/result').resolve({result:{match_id:'A',players}});await flush();
  const select=i=>click('#players .player[data-id="'+i+'"]');
  assert.equal(w.document.querySelectorAll('#players .player').length,11);
  assert.equal($('#players [data-id="11"]').textContent,'Игрок без имени');
  const count=requests('jobs').length;
  select(1);select(6);select(1);
  assert.equal(requests('jobs').length,count);
  click('#analyzeSelected');assert.equal(latest('jobs').body.steamid,'1');
  latest('jobs').resolve({job_id:'old'});await flush();
  latest('jobs/old').resolve({status:'done'});await flush();
  select(6);select(1);
  latest('jobs/old/result').resolve({result:report('A')});await flush();
  assert.equal(w.state().analysis,null);
  click('#analyzeSelected');latest('jobs').resolve({job_id:'new'});await flush();
  latest('jobs/new').resolve({status:'done'});await flush();
  const a=report('A');
  a.players=Object.fromEntries(players.map(({steamid:id,name})=>[id,{name,match_team:id<=5||id==='11'?'A':'B'}]));
  a.rounds=[1,13,25,28].map(round=>({round,winner_side:'T'}));
  a.map_snapshots=[{steamid:'1',round:1,side:'T'},{steamid:'1',round:13,side:'CT'},
    {steamid:'11',round:25,side:'T'},{steamid:'6',round:28,side:'T'}];
  a.kills=[{round:28,attacker:'6',attacker_side:'T',victim:'1',victim_side:'CT'}];
  latest('jobs/new/result').resolve({result:a});await flush();
  assert.equal(w.state().selected,'1');
  w.renderMatchCenter();
  const tables=w.document.querySelectorAll('#matchSummary tbody');
  assert.deepEqual([...tables].map(x=>x.rows.length),[6,5]);
  assert.match(tables[0].textContent,/Игрок без имени/);
  assert.deepEqual([...w.buildMatchTeamContext().sideAByRound.values()],['T','CT','T','CT']);
});

test('desktop review binds selected kills and separates exact event from clipped context',async t=>{
  const {w,$,nav,click}=await coach(t);
  const a=w.state().analysis;
  a.tick_rate=64;
  Object.assign(a.rounds[0],{freeze_end_tick:30,winner_side:'CT',won:true,score:[1,0]});
  Object.assign(a.kills[0],{attacker_side:'CT',victim_side:'T',is_duel:true});
  a.kills.push({...a.kills[0],victim:'7'});
  const events=a.kills.map((k,index)=>({index,player:'1',round:1,tick:k.tick,action:'kill',source:'kills'}));
  a.local_coach={reviews:[{round:1,events}],duel_indices:[0,1]};
  nav('profile');
  const sel='.review-copy [data-review-facts]';
  assert.doesNotMatch($(sel).textContent,/тик |тики|\?/);
  assert.match($(sel).textContent,/Одновременные фраги · 2/);
  assert.equal($(sel+" > small"),null);
  assert.deepEqual([...$(sel).querySelectorAll('header button')].map(b=>[b.dataset.proof,b.dataset.tick]),
    [['2D','100'],['3D','100']]);
  assert.equal($(sel+' details.review-info').open,false);
  assert.equal($(sel+' details [data-review-start]').dataset.tick,'30');
  assert.equal($(sel+' [data-review-end]').dataset.tick,'420');
  click(sel+' [data-proof="2D"]');await flush();
  assert.equal($('#page-replay').hidden,false);
  assert.equal(Number($('#tickSlider').value)*64+30,100);
  nav('profile');click(sel+' [data-review-start]');await flush();
  assert.equal(Number($('#tickSlider').value),0);
  events[0].player='2';
  nav('profile');assert.equal($(sel),null);
  events[0].player='1';events[0].tick=101;
  nav('profile');assert.equal($(sel),null);
});

test('tactical cards use their own interval and never upgrade a mismatched kill to a fact',async t=>{
  const {w,$,nav}=await coach(t);
  const a=w.state().analysis;
  a.tick_rate=64;
  a.tactical_episodes=[{round:1,player:'1',tick:100,start:55,end:203,kind:'contact',title:'Контакт',
    evidence:{source:'kills',victim:'9',killer:'1'},context:{},participants:['1','9'],conclusion:'Видимость неизвестна'}];
  nav('tactical');
  const sel='#ti-evidence [data-review-facts]';
  assert.doesNotMatch($(sel).textContent,/тик |тики|\?/);
  assert.equal($(sel+' [data-review-end]').dataset.tick,'203');
  assert.match($(sel).textContent,/Итог раунда не подтверждён/);
  assert.doesNotMatch($(sel).textContent,/Вывод|Видимость неизвестна/);
  assert.equal($(sel+' [data-review-start]').dataset.tick,'55');
  a.tactical_episodes[0].evidence.victim='7';
  nav('profile');nav('tactical');
  assert.equal($(sel),null);
  assert.match($('#ti-evidence').textContent,/Недостаточно данных/);
});

test('flash review requires the selected thrower and exact recipient even on a shared tick',async t=>{
  const {w,$,nav}=await coach(t);
  const a=w.state().analysis;
  a.tick_rate=64;
  a.tactical_episodes=[{round:1,player:'1',tick:100,start:55,end:203,kind:'flash',title:'Флешка',
    evidence:{thrower:'1',victim:'9',duration_s:1.25},participants:['1','9']}];
  a.blind_events=[{round:1,tick:100,event:'player_blind',fields:{attacker_steamid:'1',victim_steamid:'2',duration:1.25}}];
  nav('tactical');
  assert.equal($('#ti-evidence [data-tactic]'),null);
  a.blind_events.push({...a.blind_events[0],fields:{attacker_steamid:'1',victim_steamid:'9',duration:1.25}});
  nav('profile');nav('tactical');
  assert.ok($('#ti-evidence [data-tactic]'));
  assert.match($('#ti-evidence').textContent,/Ослеплён/);
});

test('Coach starts locally without a request, validates the role and withholds unproved trade advice',async t=>{
  const {w,$,click,requests}=await coach(t);
  const a=w.state().analysis;
  click('#coachLocal');
  assert.match($('#coachOutput').textContent,/Недостаточно данных/);
  assert.equal($('#coachOutput button'),null);
  const e={source:'kills',index:0,round:1,tick:100,action:'kill',player:'1'};
  a.tick_rate=10;
  Object.assign(a.rounds[0],{freeze_end_tick:20,winner_side:'CT',won:true,score:[1,0]});
  const frames=[90,99].map(tick=>({round:1,steamid:'1',side:'CT',tick,is_alive:true,health:90}));
  w.coachSamples(frames);
  a.local_coach={duel_indices:[0],partial:true,steps:[e,e,{...e,action:'death'},{...e,tick:101},{...e,player:'9'}]};
  click('#coachLocal');
  assert.match($('#coachState').textContent,/Локально · без AI/);
  assert.match($('#coachOutput').textContent,/неполная/);
  const cards=$('.coach-picks');
  assert.equal(cards.children.length,1);
  assert.match(cards.textContent,/Фраг.*00:08.*победа.*1:0.*HP/s);
  assert.match($('#coachOutput').textContent,/подтверждены только отдельные события/);
  assert.equal(cards.querySelector('select,.trade-drill'),null);
  assert.doesNotMatch(cards.textContent,/проверь|пауз|метк|\?/i);
  assert.equal(requests('explain-').length,0);
  const calls=[];
  w.jump2D=(e,id,exact)=>calls.push([e.round,e.tick,id,exact]);
  w.coach3D=(round,tick)=>calls.push([round,tick]);
  const [flat,spatial]=cards.querySelectorAll('button');
  flat.click();spatial.click();
  assert.deepEqual(calls,[[1,100,'1',true],[1,100]]);
  a.kills[0].victim='8';
  flat.click();spatial.click();
  a.kills[0].attacker='7';
  flat.click();spatial.click();
  assert.equal(calls.length,2);
});

test('Coach provider fallback, rejection and cache are explicit and never automatically retried',async t=>{
  const {w,$,click,nav,requests,latest}=await coach(t);
  w.eval(`api=(url,opts)=>url==='/api/settings'?Promise.resolve({ai_provider:'deepseek',ai_key_configured:false}):window.mock(url,opts)`);
  nav('coach');await flush();
  assert.match($('#coachProvider').textContent,/DeepSeek.*платной.*ключ не сохранён/);
  assert.equal(requests('explain-demo').length,0);
  $('#coachQuery').value='review';
  click('#coachBtn');
  assert.equal(latest('explain-demo').body.analysis.question,'review');
  latest('explain-demo').resolve({...answer('no key'),local:true,episodes:[]});await flush();
  assert.match($('#coachState').textContent,/без ответа AI/);
  assert.equal(requests('explain-demo').length,1);
  click('#coachBtn');
  latest('explain-demo').reject(Error('unavailable'));await flush();
  assert.match($('#coachOutput').textContent,/unavailable.*вручную/);
  assert.equal(requests('explain-demo').length,2);
  click('#coachBtn');click('#coachBtn');
  const event=answer('fixture').episodes[0];
  latest('explain-demo').resolve({...answer('fixture'),facts:'verified',local:false,cache_hit:true,
    episodes:[{...event,action:'death'},{...event,action:'kill'}]});await flush();
  assert.equal(requests('explain-demo').length,3);
  assert.match($('#coachState').textContent,/AI · кэш/);
  assert.match($('.coach-picks').textContent,/R1 · Фраг/);
  assert.doesNotMatch($('.coach-picks').textContent,/Гибель|fixture/);
  assert.equal($('.coach-picks').children.length,1);
});

test('Coach local choice supersedes pending AI and A B A clears question and old response',async t=>{
  const {click,$,open,nav,latest,requests}=await coach(t);
  $('#coachQuery').value='A only';
  click('#coachBtn');const first=latest('explain-demo');
  click('#coachLocal');
  first.resolve(answer('late'));await flush();
  assert.match($('#coachState').textContent,/Локально/);
  assert.doesNotMatch($('#coachOutput').textContent,/late/);
  click('#coachBtn');const second=latest('explain-demo');
  for(const [id,sid] of [['B','2'],['A','1']]){
    nav('history');await flush();open(id);
    const data=report(id,sid);
    data.player_name='player-'+sid;
    data.timeline={status:id==='B'?'partial':'complete'};
    latest('analyses/'+id).resolve(data);await flush();nav('coach');
    assert.ok($('#coachPlayer').textContent.startsWith(data.player_name));
    assert.equal($('#coachCoverage').textContent.includes('неполная'),id==='B');
    assert.equal($('#coachQuery').value,'');
    assert.equal($('.coach-picks'),null);
  }
  click('#coachBtn');
  assert.equal(requests('explain-demo').length,2);
  second.resolve(answer('stale'));await flush();
  assert.doesNotMatch($('#coachOutput').textContent,/stale/);
  click('#coachBtn');
  assert.equal(requests('explain-demo').length,3);
  latest('explain-demo').resolve(answer('current'));await flush();
  assert.match($('#coachOutput').textContent,/current/);
});

test('Coach preserves verified events without a display roster but rejects contradictory sides',async t=>{
  const {w,$,click}=await coach(t);
  const a=w.state().analysis;
  a.players={};
  const e={source:'kills',index:0,round:1,tick:100,action:'kill',player:'1'};
  a.local_coach={duel_indices:[0],steps:[e]};
  a.kills[0].attacker_side='CT';
  a.rounds[0].time_known=false;
  click('#coachLocal');
  assert.match($('.coach-picks').textContent,/R1 · Фраг/);
  assert.doesNotMatch($('.coach-picks').textContent,/\+00:|победа|поражение/);
  a.kills[0].attacker_side='T';
  click('#coachLocal');
  assert.equal($('.coach-picks button'),null);
});

test('verified overview precedes full installation, survives tab changes and rejects stale or broken streams',async t=>{
  const {w,$,click,nav,latest}=await viewer(t);
  const dialog=$('#openingReport');
  Object.assign(w,{TransformStream,TextDecoder,Response});
  dialog.showModal=()=>{dialog.open=true};
  dialog.close=()=>{dialog.open=false};
  const type='application/x-ndjson; profile=aqviro-overview-v1';
  let stream,signal;
  w.fetch=async (url,opts)=>{
    assert.ok(url.endsWith('/result'));
    assert.equal(opts.headers.Accept,type);
    signal=opts.signal; // Ignore abort deliberately. Late data must be harmless.
    return new Response(new ReadableStream({start(c){stream=c}}),{headers:{'Content-Type':type}});
  };
  nav('review');
  $('#demoPath').value='fixture.dem';
  click('#scanBtn');latest('jobs').resolve({job_id:'s'});await flush();
  latest('jobs/s').resolve({status:'done'});await flush();
  const players=[{steamid:'1',name:'Тест'},{steamid:'2',name:'Другой'}];
  latest('jobs/s/result').resolve({result:{match_id:'M',players}});await flush();
  const votes=[{round:1,side:'T',tick:1,steamid:'1',count:1},{round:1,side:'CT',tick:2,steamid:'1',count:3}];
  const summary={...report('M'),player_name:'Тест',players:{'1':{name:'Тест',match_team:'A'},'2':{name:'B',match_team:'B'}},
    rounds:[{round:1,winner_side:'CT'}],player_stats:{'1':{adr:85.4}}};
  const full={...summary,map_snapshots:votes.flatMap(({count,...s})=>Array(count).fill(s))};
  async function start(id,overview=summary){
    click('#players [data-id="1"]');click('#analyzeSelected');
    latest('jobs').resolve({job_id:id});await flush();
    latest('jobs/'+id).resolve({status:'done'});await flush();
    const chunk=Buffer.from(JSON.stringify({job_id:id,overview,votes})+'\n{"result":');
    const split=chunk.indexOf('Тест')+1;
    stream.enqueue(chunk.subarray(0,split));await flush();
    assert.equal(dialog.open,false);
    stream.enqueue(chunk.subarray(split));await flush();
  }
  async function finish(data){
    stream.enqueue(Buffer.from(data));stream.close();await flush();await flush();
    assert.equal(dialog.open,false);
    assert.equal($('#openingSummary').textContent,'');
    assert.equal($('#scanBtn').disabled,false);
  }
  await start('old');
  assert.equal(dialog.open,true);
  assert.equal(w.state().analysis,null);
  assert.match($('#openingTitle').textContent,/Тест/);
  assert.equal($('#openingSummary .match-side-score').textContent,'1');
  click('#openingReport [data-stop]');
  assert.equal(signal.aborted,true);assert.equal(dialog.open,false);
  click('#players [data-id="2"]');click('#players [data-id="1"]');
  await finish(JSON.stringify(full)+'}');
  assert.equal(w.state().analysis,null);
  await start('broken');
  await finish('{"steamid":');
  assert.equal(w.state().analysis,null);assert.ok($('#jobStatus').classList.contains('error'));
  await start('other');
  await finish(JSON.stringify({...full,steamid:'2'})+'}');
  assert.equal(w.state().analysis,null);assert.ok($('#jobStatus').classList.contains('error'));
  await start('wrong',{...summary,match_id:'other'});await flush();
  assert.equal(dialog.open,false);assert.ok($('#jobStatus').classList.contains('error'));
  await start('current');
  const html=$('#openingSummary').innerHTML;
  click('#openingReport [data-view=kills]');assert.equal($('#openingKillFeed').hidden,false);
  click('#openingReport [data-view=rounds]');$('#openingRoundHistory details').open=true;
  const render=w.renderMatchCenter;
  w.renderAnalysis=render;
  await finish(JSON.stringify(full)+'}');
  assert.equal(w.state().analysis.map_snapshots.length,4);
  assert.equal($('#analysisOverview [data-sub=rounds]').classList.contains('active'),true);
  assert.equal($('#matchRoundHistory details').open,true);
  assert.equal($('#matchSummary').innerHTML,html);
  click('#analysisOverview [data-sub=summary]');
  assert.equal($('#sub-summary').classList.contains('hidden'),false);
});

test('Offline trade needs the same opponent, verified live events and both rosters, never proximity',async t=>{
  const {w,$,click,requests}=await coach(t);
  const a=w.state().analysis;
  const sides={'1':'CT','2':'T','3':'T','4':'CT'};
  const kills=[{attacker:'2',victim:'4',tick:100},{attacker:'1',victim:'2',tick:152}].map(k=>({
    ...k,round:1,attacker_side:sides[k.attacker],victim_side:sides[k.victim],is_duel:true}));
  const base={...report('A'),players:Object.fromEntries(Object.keys(sides).map(id=>[id,{name:'duplicate'}])),
    tick_rate:10,kills,bomb_events:[],kill_events:kills.map(k=>({...k,phase:'round'})),
    rounds:[{round:1,start_tick:10,freeze_end_tick:20,end_tick:220,player_side:'CT',time_known:true,
      kills:kills.map((k,i)=>({...k,traded:!i,trade_kill:!!i}))}],
    local_coach:{steps:[],duel_indices:[0,1],uncertain_rounds:[],partial:false,trade_window_ticks:52},
    map_snapshots:[99,153].flatMap(tick=>Object.entries(sides).map(([steamid,side])=>({
      round:1,tick,steamid,side,x:0,y:0,is_alive:tick===99||['1','3'].includes(steamid)})))};
  const load=mutate=>{
    Object.assign(a,structuredClone(base));
    mutate?.(a);
    w.coachSamples(a.map_snapshots);
    click('#coachLocal');
  };
  load();
  const initial=$('.coach-links').textContent;
  const fact=$('.coach-links .coach-fact');
  assert.equal(fact.closest('details'),null);
  assert.match(fact.textContent,/Раунд 1 · CT · Ты разменял напарника.*00:08.*00:13/s);
  assert.equal($('.coach-links details'),null);
  assert.doesNotMatch($('#coachOutput').textContent,/Главное за матч|ответный контакт|Как сыграть/);
  assert.equal($('.trade-action'),null);
  assert.match(initial,/2 в 2 → 1 в 2 → 1 в 1.*Твой размен/s);
  assert.doesNotMatch(initial,/мог убить|видел|видимость|прострела|проверь|пауз|метк|\?/i);
  const moves=[];
  w.jump2D=(e,id,exact)=>moves.push([e.round,e.tick,id,exact]);
  w.coach3D=(round,tick)=>moves.push([round,tick]);
  const buttons=[...$('.coach-links').querySelectorAll('button')];
  buttons.forEach(b=>b.click());
  assert.deepEqual(moves,[[1,100,'1',true],[1,100],[1,152,'1',true],[1,152]]);
  a.kill_events[0].victim='3';
  buttons.forEach(b=>b.click());
  assert.equal(moves.length,4);
  load(r=>{for(const f of r.map_snapshots){delete f.x;delete f.y}});
  assert.equal($('.coach-links').textContent,initial);
  const retake=(r,partner)=>{
    r.bomb_events=[{round:1,event_type:'planted',site:'B',tick:90}];
    for(const [steamid,side] of partner?[['5','T'],['6','CT']]:[['5','T']]){
      r.players[steamid]={name:'duplicate'};
      for(const tick of [99,153])r.map_snapshots.push({steamid,side,tick,round:1,is_alive:true});
    }
  };
  load(r=>retake(r,false));
  assert.match($('.trade-action').textContent,/Если успеваешь.*фейк/);
  assert.match($('.trade-fact').textContent,/на B.*1 в 2.*некому прикрыть/);
  assert.doesNotMatch($('.trade-action').textContent,/второй|вдвоём/);
  load(r=>retake(r,true));
  assert.match($('.trade-action').textContent,/кто садится на дефьюз.*Второй прикрывает/);
  assert.doesNotMatch($('.trade-action').textContent,/на фейк/);
  load(r=>{retake(r,true);r.bomb_events.push({round:1,event_type:'defused',tick:148})});
  assert.equal($('.trade-action'),null);
  for(const change of [
    r=>r.local_coach.partial=true,
    r=>r.local_coach.uncertain_rounds=[1],
    r=>r.local_coach.duel_indices=[1],
    r=>r.kill_events[1].phase='post',
    r=>r.kill_events[0].attacker='3',
    r=>r.kill_events[1].victim_side='CT',
    r=>r.kill_events.pop(),
    r=>r.rounds[0].time_known=false,
    r=>r.rounds[0].kills[1].trade_kill=false,
    r=>r.rounds[0].player_side='T',
    r=>r.rounds[0].freeze_end_tick=101,
    r=>r.local_coach.trade_window_ticks=51,
    r=>r.map_snapshots.splice(0,1),
    r=>r.map_snapshots.push({...r.map_snapshots[0]}),
    r=>r.map_snapshots[0].is_alive=false,
    r=>r.map_snapshots[0].health=0,
    r=>r.map_snapshots[1].side='CT',
    r=>r.map_snapshots[5].is_alive=true,
    r=>r.map_snapshots.forEach(f=>f.tick-=4),
    r=>{for(const rows of [r.kills,r.kill_events,r.rounds[0].kills])rows[1].victim='3'},
    r=>{for(const rows of [r.kills,r.kill_events,r.rounds[0].kills])rows[1].tick=100},
    r=>{for(const rows of [r.kills,r.kill_events,r.rounds[0].kills])rows.push({...rows[0],victim:'1'})},
  ]){
    load(change);
    assert.equal(w.tactical.coachMoments().length,0,String(change));
    assert.equal($('.coach-picks .evidence,.coach-links'),null,String(change));
  }
  assert.equal(requests('explain-').length,0);
});

test('A confirmed reply hit is distinct from a kill or a shot with no known target',async t=>{
  const {w,$,click,requests}=await coach(t);
  const a=w.state().analysis,side={'1':'CT','2':'T','3':'T','4':'CT'};
  const death={round:1,tick:100,attacker:'2',victim:'4',attacker_side:'T',victim_side:'CT',is_duel:true};
  const hit={round:1,tick:115,event:'player_hurt',fields:{attacker_steamid:'1',victim_steamid:'2',
    attacker_side:'CT',victim_side:'T',weapon:'M4A1',health_before:85,health_after:58,dmg_health_taken:27,dmg_health:27}};
  const base={...report('A'),players:Object.fromEntries(Object.keys(side).map(id=>[id,{name:'duplicate'}])),
    tick_rate:10,kills:[death],kill_events:[{...death,phase:'round'}],
    rounds:[{round:1,start_tick:10,freeze_end_tick:20,end_tick:220,player_side:'CT',time_known:true,
      kills:[{...death,traded:false}]}],
    damage_events:[hit],shot_events:[{round:1,tick:115,event:'weapon_fire',fields:{steamid:'1',weapon:'M4A1'}}],
    local_coach:{steps:[],duel_indices:[0],uncertain_rounds:[],partial:false,trade_window_ticks:52},
    map_snapshots:[99,114,116,152].flatMap(tick=>Object.entries(side).map(([steamid,side])=>{
      const health=steamid==='2'?(tick<115?85:58):steamid==='4'&&tick>=100?0:100;
      return {round:1,tick,steamid,side,health,is_alive:health>0,x:0,y:0};
    }))};
  const load=mutate=>{
    Object.assign(a,structuredClone(base));
    mutate?.(a,a.damage_events[0],a.damage_events[0].fields);
    w.coachSamples(a.map_snapshots);
    click('#coachLocal');
    return $('.coach-picks').textContent+($('.coach-links')?.textContent||'');
  };
  const initial=load();
  assert.match($('.coach-fact').textContent,/Ты попал по сопернику, который убил напарника/);
  assert.doesNotMatch($('.coach-fact').textContent,/Ты разменял|Как сыграть/);
  assert.match(initial,/85 → 58.*Гибель напарника.*Твоё попадание/s);
  assert.doesNotMatch(initial,/мог убить|видел|невозможно|прострела|проверь|пауз|метк|\?/i);
  const calls=[];
  w.jump2D=(e,id,exact)=>calls.push([e.tick,id,exact]);
  w.coach3D=(n,tick)=>calls.push([n,tick]);
  const buttons=[...$('.coach-links').querySelectorAll('button')];
  buttons.forEach(b=>b.click());
  assert.deepEqual(calls,[[100,'1',true],[1,100],[115,'1',true],[1,115]]);
  a.damage_events[0].fields.victim_steamid='3';
  buttons.forEach(b=>b.click());
  assert.equal(calls.length,4);
  assert.equal(load(r=>{r.shot_events=[];for(const f of r.map_snapshots){delete f.x;delete f.y}}),initial);
  // Same sequence from the other participant's perspective, independent of display names.
  const helped=load((r,d,f)=>{
    r.kills[0].victim=r.kill_events[0].victim=r.rounds[0].kills[0].victim='1';
    f.attacker_steamid='4';
    for(const row of r.map_snapshots)row.steamid=({'1':'4','4':'1'})[row.steamid]||row.steamid;
  });
  assert.match(helped,/Твоя гибель.*Попадание напарника/s);
  assert.doesNotMatch(helped,/Ты остался один/);
  const addMate=r=>{
    r.players['5']={};
    for(const tick of [99,114,116,152])r.map_snapshots.push({tick,round:1,steamid:'5',side:'CT',health:100,is_alive:true});
  };
  const supported=load(addMate);
  assert.equal(supported,initial);
  assert.equal($('.trade-action'),null);
  const secondLoss=(r,attacker)=>{
    addMate(r);
    const k={...death,tick:130,attacker,victim:'1'};
    r.kills.push(k);r.kill_events.push({...k,phase:'round'});r.rounds[0].kills.push({...k,traded:false});
    r.local_coach.duel_indices.push(1);
    Object.assign(r.map_snapshots.find(x=>x.tick===152&&x.steamid==='1'),{is_alive:false,health:0});
  };
  assert.match(load(r=>secondLoss(r,'2')),/успел убить и тебя.*было 2 в 2, стало 1 в 2/s);
  const links=[...$('.coach-picks').querySelectorAll('button')];
  assert.equal(links.length,6);
  links.slice(-2).forEach(b=>b.click());
  assert.deepEqual(calls.slice(-2),[[130,'1',true],[1,130]]);
  a.kill_events[1].attacker='3';
  links.forEach(b=>b.click());
  assert.equal(calls.length,6);
  assert.doesNotMatch(load(r=>secondLoss(r,'3')),/убил и тебя|потеряли двоих/);
  assert.equal($('.coach-links').querySelectorAll('button').length,4);
  const separateWindow=load(r=>{
    secondLoss(r,'2');
    r.rounds[0].kills[1].traded=true;
    const k={...death,attacker:'5',victim:'2',tick:160,attacker_side:'CT',victim_side:'T'};
    r.kills.push(k);r.kill_events.push({...k,phase:'round'});r.rounds[0].kills.push({...k,trade_kill:true});
    r.local_coach.duel_indices.push(2);
    for(const row of r.map_snapshots.filter(x=>x.tick===152)){
      r.map_snapshots.push({...row,tick:159},{...row,tick:161,...(row.steamid==='2'?{health:0,is_alive:false}:{})});
    }
  });
  assert.match(separateWindow,/Ответили только за второго/);
  assert.doesNotMatch(separateWindow,/двоих без размена/);
  const onBoundary=r=>{
    const k={...death,tick:152,attacker:'1',victim:'2',attacker_side:'CT',victim_side:'T'};
    r.kills.push(k);r.kill_events.push({...k,phase:'round'});r.rounds[0].kills.push({...k,trade_kill:true});
    r.local_coach.duel_indices.push(1);
  };
  const traded=load(r=>{
    onBoundary(r);
    r.rounds[0].kills[0].traded=true;
    for(const row of r.map_snapshots.filter(x=>x.tick===152)){
      row.tick=153;
      if(row.steamid==='2')Object.assign(row,{is_alive:false,health:0});
    }
  });
  assert.match(traded,/Твой размен/);
  assert.doesNotMatch(traded,/Попадание без размена/);
  // Reject even a kill on the last tick of the window if the stored
  // non-trade flag and roster contradict it.
  for(const change of [
    r=>r.damage_events=[],
    r=>r.damage_events.push(structuredClone(r.damage_events[0])),
    (r,d)=>d.round=2,
    (r,d)=>d.event='weapon_fire',
    (r,d)=>d.phase='post',
    (r,d)=>d.tick=100,
    (r,d)=>d.tick=153,
    (r,d,f)=>f.attacker_steamid='4',
    (r,d,f)=>f.attacker_steamid='3',
    (r,d,f)=>f.victim_steamid='3',
    (r,d,f)=>f.attacker_side='T',
    (r,d,f)=>f.victim_side='CT',
    (r,d,f)=>f.weapon='Molotov',
    (r,d,f)=>f.weapon='HE Grenade',
    (r,d,f)=>f.weapon='unknown',
    (r,d,f)=>f.health_after=0,
    (r,d,f)=>f.health_before=null,
    (r,d,f)=>f.dmg_health_taken=26,
    (r,d,f)=>f.dmg_health=0,
    r=>r.local_coach.partial=true,
    r=>r.local_coach.duel_indices=[],
    r=>r.rounds[0].end_tick=151,
    r=>r.rounds[0].kills[0].traded=true,
    r=>delete r.rounds[0].kills[0].traded,
    r=>r.kill_events[0].attacker='3',
    r=>r.map_snapshots.find(x=>x.tick===116&&x.steamid==='2').health=59,
    r=>r.map_snapshots=r.map_snapshots.filter(x=>x.tick!==152),
    r=>r.map_snapshots.find(x=>x.tick===152&&x.steamid==='2').side='CT',
    onBoundary,
  ]){
    load(change);
    assert.equal(w.tactical.coachMoments().length,0,String(change));
    assert.equal($('.coach-picks .evidence,.coach-links'),null,String(change));
  }
  assert.equal(requests('explain-').length,0);
});

test('Coach separates the timing of a flash from the result of the duel',async t=>{
  const {w,$,click,requests}=await coach(t);
  const a=w.state().analysis;
  const sides={'1':'CT','2':'T','3':'T','4':'CT'};
  const hurt=(tick,attacker,victim,hp,left)=>({round:1,tick,event:'player_hurt',fields:{
    weapon:'M4A1',attacker_steamid:attacker,victim_steamid:victim,
    attacker_side:sides[attacker],victim_side:sides[victim],health_before:hp,health_after:left,
    dmg_health:hp-left,dmg_health_taken:hp-left}});
  const flash=(victim,end)=>({round:1,tick:100,end_tick:end,event:'player_blind',fields:{
    attacker_steamid:'1',victim_steamid:victim,duration:(end-100)/10}});
  function load({won=true,allyEnd,early=false,partner=false,change}={}){
    const mate=partner?'1':'4',thrower=partner?'4':'1';
    const [attacker,victim]=won?[mate,'2']:['2',mate];
    const k={round:1,tick:116,attacker,victim,attacker_side:sides[attacker],victim_side:sides[victim],
      is_duel:true,attackerblind:!won||allyEnd>116};
    const data={...report('A'),players:Object.fromEntries(Object.keys(sides).map(id=>[id,{name:'same'}])),
      tick_rate:10,kills:[k],kill_events:[{...k,phase:'round'}],
      rounds:[{round:1,start_tick:10,freeze_end_tick:20,end_tick:220,time_known:true,player_side:'CT',kills:[{...k}]}],
      local_coach:{partial:false,steps:[],trade_window_ticks:52,duel_indices:[0],uncertain_rounds:[]},
      blind_events:[flash('2',130),...(allyEnd?[flash(mate,allyEnd)]:[])],
      damage_events:[hurt(116,attacker,victim,63,0),hurt(110,attacker,victim,90,63)],
      map_snapshots:[99,109,115].flatMap(tick=>Object.entries(sides).map(([steamid,side])=>({
        tick,round:1,steamid,side,is_alive:true,
        health:steamid===victim?(tick===115?63:90):early&&steamid===mate?65:100,
        flash_active:tick>=100&&(steamid==='2'||(steamid===mate&&tick<allyEnd))})))};
    for(const b of data.blind_events)b.fields.attacker_steamid=thrower;
    if(early)data.damage_events.push(hurt(97,'2',mate,100,65));
    change?.(data);
    Object.assign(a,data);
    w.coachSamples(a.map_snapshots);
    click('#coachLocal');
    return $('.coach-picks .evidence')?.textContent||'';
  }
  load({partner:true});
  Object.assign(a.rounds[0],{won:true,winner_side:'CT'});
  a.provider_response={text:'PRIVATE'};a.players['1'].name='PRIVATE';
  const xy=[[1,99,0,1,1,1,1],[1,115,0,1,1,1,1]];
  const project=frames=>JSON.parse(JSON.stringify(w.project(a,frames)));
  assert.deepEqual(project(xy),[['flash',1,100,116,null,null,null]]);
  assert.deepEqual(project(xy.slice(1)),[]);
  assert.deepEqual(project([...xy,[1,116,1,1,1,1,1]]),[]);
  a.blind_events[0].fields.attacker_steamid='2';
  assert.deepEqual(project(xy),[]);
  delete a.provider_response;
  const positive=load(),loss=load({won:false});
  assert.match(positive,/Хороший тайминг.*Твоя флешка.*напарник/s);
  assert.match(loss,/Флешка попала, но дуэль проиграна.*может ответить/s);
  assert.doesNotMatch(loss,/плохая|виноват|промах|видел|из-за флешки/i);
  const both=load({won:false,allyEnd:126});
  assert.match(both,/задела и своего.*оба игрока.*три пика подряд/s);
  const recovered=load({won:true,allyEnd:105,partner:true});
  assert.match(recovered,/К моменту попадания у тебя эффект уже закончился.*Ты выиграл дуэль/s);
  assert.doesNotMatch(recovered,/три пика подряд/);
  const earlier=load({early:true,partner:true});
  assert.match(earlier,/Дуэль началась раньше флешки.*35 HP.*выиграл.*три раза подряд начать перестрелку/s);
  assert.doesNotMatch(earlier,/проверь|забрал атакующего|отдай следующий пик|создал перевес|пауза|прострела|секунд|тик |\?/i);
  const moves=[];
  w.jump2D=(e,id,exact)=>moves.push([e.round,e.tick,id,exact]);
  w.coach3D=(round,tick)=>moves.push([round,tick]);
  const start=$('.coach-picks .coach-start');
  assert.equal(start.closest('details'),null);
  assert.match(start.textContent,/00:07/);
  assert.deepEqual([...start.querySelectorAll('button')].map(b=>b.textContent),['2D','3D']);
  const buttons=[...$('.coach-picks').querySelectorAll('button')];
  buttons.forEach(b=>b.click());
  assert.deepEqual(moves,[97,100,110,116].flatMap(tick=>[[1,tick,'1',true],[1,tick]]));
  a.blind_events[0].fields.attacker_steamid='3';
  buttons.forEach(b=>b.click());
  assert.equal(moves.length,8);
  for(const change of [
    r=>r.local_coach.partial=true,
    r=>r.local_coach.uncertain_rounds=[1],
    r=>r.kill_events[0].phase='post',
    r=>r.kill_events[0].victim='3',
    r=>r.rounds[0].time_known=false,
    r=>r.blind_events[0].fields.attacker_steamid='4',
    r=>r.blind_events[0].fields.victim_steamid='3',
    r=>r.blind_events[0].end_tick=0,
    r=>r.blind_events[0].fields.duration=4,
    r=>r.blind_events=[flash('2',116)],
    r=>r.blind_events.push(flash('2',124)),
    r=>r.blind_events.push(flash('4',126)),
    r=>r.damage_events[1].fields.weapon='HE Grenade',
    r=>r.damage_events[1].tick=100,
    r=>r.damage_events[1].fields.attacker_steamid='1',
    r=>r.damage_events.push(structuredClone(r.damage_events[1])),
    r=>r.damage_events[0].fields.victim_steamid='3',
    r=>r.map_snapshots.find(f=>f.tick===109&&f.steamid==='2').health=15,
    r=>r.map_snapshots.find(f=>f.tick===109&&f.steamid==='2').flash_active=false,
    r=>r.map_snapshots.find(f=>f.tick===109&&f.steamid==='4').side='T',
    r=>r.map_snapshots.splice(0,1),
    r=>r.map_snapshots=r.map_snapshots.filter(f=>f.tick!==115),
    r=>r.kills[0].attackerblind=true,
  ])assert.equal(load({change}),'',String(change));
  assert.equal(requests('explain-').length,0);
});

function advantageReport(kind) {
  const split=kind==='split',twice=kind==='twice';
  const us=split?'T':'CT',them=split?'CT':'T';
  const sides={'1':us,'2':them,'3':them,'4':us,'5':us,'6':us};
  if(split)sides['7']=them;
  const events=[[100,'2','4'],[110,'1','2'],[150,'3',twice?'5':'1']];
  if(!split)events.push([160,twice?'1':'5','3']);
  const kills=events.map(([tick,attacker,victim])=>({round:1,tick,attacker,victim,is_duel:true,
    attacker_side:sides[attacker],victim_side:sides[victim]}));
  const hurt=(tick,attacker,victim,hp,left)=>({round:1,tick,event:'player_hurt',fields:{
    attacker_steamid:attacker,victim_steamid:victim,attacker_side:us,victim_side:them,weapon:'AK-47',
    health_before:hp,health_after:left,dmg_health:hp-left,dmg_health_taken:hp-left}});
  const damage_events=split?[hurt(147,'1','7',100,31)]:twice?[]:[hurt(143,'5','3',100,70),hurt(147,'1','3',70,31)];
  return {...report('A'),tick_rate:10,players:Object.fromEntries(Object.keys(sides).map(id=>[id,{name:'Same'}])),
    kills,kill_events:kills.map(k=>({...k,phase:'round'})),damage_events,
    bomb_events:split?[{round:1,event_type:'planted',site:'A',tick:90}]:[],
    rounds:[{round:1,start_tick:10,freeze_end_tick:20,end_tick:220,player_side:us,time_known:true,
      kills:kills.map((k,i)=>({...k,traded:i===0||(!split&&i===2),trade_kill:i===1||i===3}))}],
    local_coach:{steps:[],duel_indices:kills.map((_,i)=>i),uncertain_rounds:[],partial:false,trade_window_ticks:52},
    map_snapshots:[99,111,142,146,149,151,161].flatMap(tick=>Object.entries(sides).map(([steamid,side])=>{
      const alive=!kills.some(k=>k.tick<=tick&&k.victim===steamid);
      const hp=damage_events.filter(d=>d.tick<=tick&&d.fields.victim_steamid===steamid).at(-1)?.fields.health_after;
      return {round:1,tick,steamid,side,is_alive:alive,health:alive?(hp??(split&&steamid==='1'?35:100)):0};
    }))};
}

test('Coach distinguishes shared damage from two actual replies and retains the original links',async t=>{
  const {w,$,click}=await coach(t),a=w.state().analysis,moves=[];
  w.jump2D=(e,id,exact)=>moves.push(['2D',e.round,e.tick,id,exact]);
  w.coach3D=(rd,tick)=>moves.push(['3D',rd,tick]);
  function load(kind,change){
    Object.assign(a,advantageReport(kind));change?.(a);
    w.coachSamples(a.map_snapshots);click('#coachLocal');
    return $('.coach-picks').textContent;
  }
  const pair=load('together');
  assert.match(pair,/Напарник попал.*раньше тебя.*31 HP.*разменял.*тайминг/s);
  assert.doesNotMatch(pair,/дождись|проверь|мог разменять|видел|секунд|ошибк/i);
  const buttons=[...$('.coach-picks').querySelectorAll('button')];
  buttons.forEach(b=>b.click());
  assert.deepEqual(moves,[100,110,143,147,150,160].flatMap(tick=>[['2D',1,tick,'1',true],['3D',1,tick]]));
  a.damage_events[0].fields.attacker_steamid='6';
  buttons.forEach(b=>b.click());
  assert.equal(moves.length,12);
  const twice=load('twice');
  assert.match(twice,/Два размена подряд.*вторым номером/s);
  assert.doesNotMatch(twice,/раньше тебя|31 HP|дождись/);
  for(const change of [
    r=>r.damage_events.shift(),
    r=>r.damage_events.push(structuredClone(r.damage_events[1])),
    r=>r.damage_events[0].tick=147,
    r=>r.damage_events[1].fields.weapon='HE Grenade',
    r=>r.damage_events[0].fields.attacker_steamid='6',
    r=>r.damage_events[0].fields.attacker_side='T',
    r=>r.damage_events[1].fields.health_before=69,
    r=>r.damage_events[1].phase='post',
    r=>r.map_snapshots.find(p=>p.tick===151&&p.steamid==='3').health=30,
    r=>r.map_snapshots.find(p=>p.tick===142&&p.steamid==='5').side='T',
    r=>r.map_snapshots=r.map_snapshots.filter(p=>p.tick!==151),
    r=>r.kill_events[3].attacker='6',
    r=>r.kill_events.push({...r.kill_events[2],tick:153,phase:'post'}),
    r=>r.rounds[0].kills[2].traded=false,
    r=>r.rounds[0].kills[3].trade_kill=false,
    r=>r.bomb_events.push({round:1,event_type:'planted',site:'B',tick:148}),
    r=>r.local_coach.duel_indices=[0,1,2],
  ]){
    load('together',change);
    assert.ok(!w.tactical.coachMoments().find(x=>x.start===100)?.follow,String(change));
    assert.doesNotMatch($('.coach-picks').textContent,/дождись второго|Последнего разыграли вдвоём/);
    assert.match($('.coach-links').textContent,/Твой размен/);
  }
});

test('postplant advice requires a different CT, a living healthier teammate and the active role',async t=>{
  const {w,$,click}=await coach(t),a=w.state().analysis;
  function load(change){
    Object.assign(a,advantageReport('split'));change?.(a);
    w.coachSamples(a.map_snapshots);click('#coachLocal');
    return $('.coach-picks').textContent;
  }
  assert.match(load(),/одному CT 31 HP.*убил другой.*2 в 2.*35 HP.*100 HP.*Если успеваете/s);
  const labels=[...$('.coach-picks').querySelectorAll('button')].map(b=>b.getAttribute('aria-label'));
  assert.deepEqual(labels,[90,100,110,147,150].flatMap(tick=>['2D','3D'].map(m=>m+' · R1 · 00:'+String(Math.floor((tick-20)/10)).padStart(2,'0'))));
  for(const change of [
    r=>r.damage_events[0].fields.victim_steamid='3',
    r=>r.map_snapshots=r.map_snapshots.filter(p=>p.tick!==146),
    r=>r.damage_events.push({...r.damage_events[0],fields:{...r.damage_events[0].fields,victim_steamid:'3'}}),
    r=>r.map_snapshots.filter(p=>['5','6'].includes(p.steamid)).forEach(p=>p.health=35),
    r=>r.map_snapshots.find(p=>p.steamid==='1'&&p.tick===111).health=null,
    r=>r.bomb_events.push({round:1,event_type:'defuse_start',tick:148}),
    r=>r.kill_events[2].phase='post',
  ])assert.doesNotMatch(load(change),/убил другой|поменяться/);
  const dead=load(r=>{
    for(const list of [r.kills,r.kill_events,r.rounds[0].kills]){
      list[0].victim='1';list[1].attacker='4';list[2].victim='4';
    }
    for(const p of r.map_snapshots)if(['1','4'].includes(p.steamid))p.steamid=p.steamid==='1'?'4':'1';
    r.damage_events[0].fields.attacker_steamid='4';
  });
  assert.equal(dead,'');
  assert.match($('.coach-links').textContent,/Твоя гибель.*Размен напарника/s);
});

function openingReport(kinds,side='CT'){
  const a={...report('A'),tick_rate:10,rounds:[],kills:[],kill_events:[],damage_events:[],map_snapshots:[],bomb_events:[],
    local_coach:{steps:[],duel_indices:[],uncertain_rounds:[],partial:false,trade_window_ticks:52}};
  const ids=Array.from({length:10},(_,i)=>String(i+1));
  a.players=Object.fromEntries(ids.map(id=>[id,{name:'Same'}]));
  kinds.forEach((kind,i)=>{
    const round=i+1,start=round*200;
    const us=kind==='switch'?'T':side;
    const team=id=>Number(id)<=5?us:us==='CT'?'T':'CT';
    const rd={round,start_tick:start-90,freeze_end_tick:start-70,end_tick:start+90,player_side:us,time_known:true,kills:[]};
    a.rounds.push(rd);
    function hit(dt,attacker,victim,hp,left,traded=false,trade_kill=false){
      const tick=start+dt,attacker_side=team(attacker),victim_side=team(victim),weapon='AK-47';
      a.damage_events.push({round,tick,event:'player_hurt',fields:{attacker_steamid:attacker,victim_steamid:victim,
        attacker_side,victim_side,weapon,health_before:hp,health_after:left,dmg_health:hp-left,dmg_health_taken:hp-left}});
      if(left)return;
      const k={round,tick,attacker,victim,attacker_side,victim_side,weapon,is_duel:true};
      a.local_coach.duel_indices.push(a.kills.length);a.kills.push(k);
      a.kill_events.push({...k,phase:'round'});rd.kills.push({...k,traded,trade_kill});
    }
    if(kind==='shared'||kind==='already')hit(-6,'2','6',100,71);
    if(kind==='wounded')hit(-4,'1','6',100,57);
    if(kind==='shared')hit(-3,'1','6',71,32);
    hit(0,'6','1',100,0,['shared','full','switch'].includes(kind));
    if(kind==='shared')hit(10,'2','6',32,0,false,true);
    if(kind==='double')hit(10,'6','3',100,0);
    if(kind==='other')hit(10,'2','7',100,0);
    if(kind==='hurt')hit(10,'2','6',100,60);
    if(kind==='late')hit(55,'2','6',100,0);
    if(kind==='full'||kind==='switch')hit(52,'2','6',100,0,false,true);
    for(const dt of [-1,1,9,11,51,53]){
      const tick=start+dt;
      for(const steamid of ids){
        const hp=a.damage_events.filter(d=>d.round===round&&d.tick<=tick&&d.fields.victim_steamid===steamid)
          .at(-1)?.fields.health_after??100;
        a.map_snapshots.push({round,tick,steamid,health:hp,is_alive:hp>0,side:team(steamid)});
      }
    }
  });
  return a;
}

test('one match priority compares opening losses on one side with an actual 4v4',async t=>{
  const {w,$,click}=await coach(t),a=w.state().analysis,moves=[];
  w.jump2D=(e,id,exact)=>moves.push(['2D',e.round,e.tick,id,exact]);
  w.coach3D=(n,tick)=>moves.push(['3D',n,tick]);
  function show(kinds,side){
    Object.assign(a,openingReport(kinds,side));w.coachSamples(a.map_snapshots);click('#coachLocal');
    assert.equal(w.document.querySelectorAll('.coach-priority').length,1);
    return $('.coach-priority').textContent;
  }
  const pair=show(['wounded','gap','shared']);
  assert.match(pair,/за CT.*2 из 3.*57 HP.*попасть по одной цели.*назови цель.*1 из 3/s);
  assert.doesNotMatch(pair,/100 HP|второй фраг|проверь|видел|мог разменять|секунд|ошибк/i);
  assert.ok($('.coach-links article')); // the previous individual trade survives
  assert.equal($('.coach-priority .coach-start').closest('details'),null);
  assert.ok($('#coachOutput').querySelectorAll('.coach-start').length<=3);
  const buttons=[...$('.coach-priority').querySelectorAll('button')];
  buttons.forEach(b=>b.click());
  assert.deepEqual(moves,[[1,196],[1,200],[2,400],[3,594],[3,600],[3,610]].flatMap(([n,k])=>[['2D',n,k,'1',true],['3D',n,k]]));
  a.local_coach.uncertain_rounds.push(2);
  buttons[0].click(); // another round invalidated the comparison
  assert.equal(moves.length,12);
  const full=show(['double','gap','full','hurt','already','other'],'T');
  assert.match(full,/за T.*2 из 6.*втроём против пятерых.*100 HP.*какой угол.*1 из 6/s);
  assert.doesNotMatch(full,/попасть по одной цели/);
  const sameSide=show(['gap','gap','shared'],'T');
  assert.match(sameSide,/попасть по одной цели.*назови цель/s);
  assert.doesNotMatch(sameSide,/какой угол|100 HP|втроём/);
  const current=$('.coach-priority button');
  a.match_id='changed';current.click();a.match_id='A';
  show(['gap','gap','shared']);
  current.click();buttons[0].click();
  assert.equal(moves.length,12);
});

test('opening comparison rejects missing proof and never pools sides or counts a hit as a trade',async t=>{
  const {w,$,click}=await coach(t),a=w.state().analysis;
  function reject(kinds,change){
    Object.assign(a,openingReport(kinds));change?.(a);w.coachSamples(a.map_snapshots);click('#coachLocal');
    assert.equal($('.coach-priority'),null,String(change||kinds));
  }
  for(const kind of ['switch','gap','hurt','other','already','late'])reject(['gap','gap',kind]);
  for(const kind of ['full','shared','hurt','other','already'])reject(['gap',kind,'shared']);
  for(const change of [
    r=>r.match_id=null,
    r=>r.kill_events[0].weapon='AWP',
    r=>r.local_coach.partial=true,
    r=>r.local_coach.uncertain_rounds=[1],
    r=>r.local_coach.duel_indices.shift(),
    r=>r.rounds[0].time_known=false,
    r=>r.rounds[0].freeze_end_tick=null,
    r=>r.rounds[0].end_tick=251,
    r=>r.rounds.push(structuredClone(r.rounds[0])),
    r=>r.rounds[0].player_side='T',
    r=>r.bomb_events=null,
    r=>r.bomb_events.push({round:1,tick:231,event_type:'planted'}),
    r=>r.kill_events[0].victim='3',
    r=>r.kill_events[0].phase='post',
    r=>r.kill_events.push({...r.kill_events[0],round:2,phase:'post'}),
    r=>r.rounds[2].kills[1].trade_kill=false,
    r=>r.rounds[0].kills[0].traded=true,
    r=>r.damage_events.shift(),
    r=>r.damage_events[0].fields.attacker_steamid='7',
    r=>r.damage_events[0].fields.weapon='HE Grenade',
    r=>r.damage_events.push(structuredClone(r.damage_events[0])),
    r=>r.damage_events[3].fields.health_before=80,
    r=>r.damage_events[2].tick=600,
    r=>r.damage_events[2].fields.attacker_side='T',
    r=>r.map_snapshots=r.map_snapshots.filter(p=>p.tick!==253),
    r=>r.map_snapshots.find(p=>p.tick===253&&p.steamid==='6').health=80,
    r=>r.map_snapshots.find(p=>p.tick===199&&p.steamid==='6').health=null,
    r=>r.map_snapshots.find(p=>p.tick===199&&p.steamid==='3').is_alive=false,
    r=>r.map_snapshots.find(p=>p.tick===201&&p.steamid==='2').side='T',
    r=>r.map_snapshots.push({...r.map_snapshots[0]}),
    r=>{
      for(const list of [r.kills,r.kill_events,r.rounds[0].kills])list.push({...list[0],victim:'2'});
      r.local_coach.duel_indices.push(r.kills.length-1);
    },
  ])reject(['gap','gap','shared'],change);
});

test('Solo defuse distinguishes release before a duel from death before the next abort',async t=>{
  const {w,$,click}=await coach(t);
  const a=w.state().analysis;
  const kills=[{attacker:'1',victim:'2',tick:100,attacker_side:'CT',victim_side:'T'},
    {attacker:'3',victim:'1',tick:150,attacker_side:'T',victim_side:'CT'}]
    .map(k=>({...k,round:1,is_duel:true}));
  const base={...report('A'),players:{1:{},2:{},3:{}},tick_rate:10,kills,
    rounds:[{round:1,start_tick:10,freeze_end_tick:20,end_tick:180,player_side:'CT',winner_side:'T',time_known:true,kills}],
    kill_events:kills.map(k=>({...k,phase:'round'})),
    damage_events:kills.map(k=>({event:'player_hurt',round:1,tick:k.tick,fields:{
      attacker_steamid:k.attacker,victim_steamid:k.victim,attacker_side:k.attacker_side,victim_side:k.victim_side,
      weapon:'AWP',health_before:70,health_after:0,dmg_health_taken:70,dmg_health:70}})),
    bomb_events:['planted','defuse_start','defuse_aborted','defuse_start','defuse_aborted'].map((event_type,i)=>({
      event_type,round:1,tick:[40,70,77,120,151][i],site:i?'':'A',player_steamid:i?'1':'2'})),
    local_coach:{steps:[],duel_indices:[0,1],uncertain_rounds:[],partial:false,trade_window_ticks:52},
    map_snapshots:[39,69,99,119,149,151].flatMap(tick=>['1','2','3'].map(steamid=>{
      const alive=!kills.some(k=>k.victim===steamid&&k.tick<=tick);
      return {round:1,tick,steamid,side:steamid==='1'?'CT':'T',is_alive:alive,health:alive?70:0};
    }))};
  function load(change){
    Object.assign(a,structuredClone(base));
    change?.(a);
    w.coachSamples(a.map_snapshots);
    click('#coachLocal');
  }
  load();
  const card=$('.trade-action').closest('section');
  assert.match(card.textContent,/1 в 2 → 1 в 1.*70 HP.*начинать заново/s);
  assert.doesNotMatch(card.textContent,/видел|мог разменять|проверь|секунд|ошибка/i);
  const moves=[];
  w.jump2D=(e,id,exact)=>moves.push([e.round,e.tick,id,exact]);
  w.coach3D=(round,tick)=>moves.push([round,tick]);
  const buttons=[...card.querySelectorAll('button')];
  buttons.forEach(b=>b.click());
  assert.deepEqual(moves,[40,70,77,100,120,150].flatMap(tick=>[[1,tick,'1',true],[1,tick]]));
  a.bomb_events.pop();
  buttons.forEach(b=>b.click());
  assert.equal(moves.length,12);
  const timed=(margin,change)=>{
    load(r=>{
      for(const b of r.bomb_events.filter(x=>x.event_type==='defuse_start')){
        b.has_kit=false;
        b.defuse_clock={rate:10,timer:80+60+margin,duration:60,margin:margin+120-b.tick};
      }
      change?.(r.bomb_events);
    });
    return $('.trade-action').textContent;
  };
  assert.match(timed(70),/Без китов ты успевал.*Запас был больше/);
  assert.match(timed(10,b=>{b[1].has_kit=b[3].has_kit=true}),/С китами ты успевал.*в том же темпе/);
  assert.match(timed(-5),/уже не успевал/);
  for(const margin of [-1,0,1,-30])assert.match(timed(margin),/неясно/);
  for(const change of [
    b=>delete b[1].defuse_clock,b=>delete b[3].has_kit,b=>b[3].has_kit=true,
    b=>b[3].defuse_clock.rate=64,b=>b[3].defuse_clock.margin++,
    b=>b[1].defuse_clock.duration++,b=>b[0].tick++,b=>b[3].defuse_clock.margin=null
  ])assert.match(timed(70,change),/неясно/);
  for(const change of [
    r=>r.bomb_events.splice(2,1),r=>r.bomb_events[3].player_steamid='3',
    r=>r.bomb_events.push({...r.bomb_events[0]}),r=>r.bomb_events[4].tick=149,
    r=>r.bomb_events[4].tick=150,r=>r.bomb_events[4].event_type='defused',
    r=>r.bomb_events[2].tick=100,r=>r.rounds[0].winner_side='CT',
    r=>r.kill_events[1].attacker='2',r=>r.damage_events.pop(),
    r=>r.map_snapshots.pop(),r=>r.map_snapshots[9].health=null,
    r=>r.bomb_events[0].player_steamid='1',r=>r.damage_events.push({...r.damage_events[0],tick:130}),
    r=>r.local_coach.partial=true,r=>r.local_coach.uncertain_rounds=[1],
    r=>r.players['4']={},r=>r.steamid='2'
  ]){
    load(change);
    assert.ok(!w.tactical.coachMoments().some(x=>x.role==='defuser'),String(change));
  }
});

import {desktopBombClock,hudTimeline,paintHudClock} from '../cs2-replay-viewer/src/lib/replay/hud-clock.ts';
import {ReplayClock} from '../cs2-replay-viewer/src/lib/replay/clock.ts';

test('desktop C4 clock follows the same attempt on seek, pause and return from 3D',async t=>{
  const {w,nav}=await coach(t),r=w.state().analysis;
  r.tick_rate=10;r.bomb_time_seconds=40;
  r.rounds[0].freeze_end_tick=20;
  r.rounds.push({round:2,start_tick:901,freeze_end_tick:920,end_tick:1200});
  const rounds=r.rounds.map(x=>({roundNumber:x.round,startTick:x.start_tick,endTick:x.end_tick,freezetimeEndTick:x.freeze_end_tick}));
  r.bomb_events=['planted','defuse_start','defuse_aborted','defuse_start','defused'].map((event_type,i)=>({
    event_type,round:1,tick:[30,60,84,100,150][i],player_steamid:i?'1':'2',has_kit:i===3,
    ...(i===1||i===3?{defuse_clock:{timer:200,rate:10,duration:i===1?100:50,margin:i===1?70:80}}:{})
  }));
  const bombs=r.bomb_events.map(b=>({eventType:b.event_type,tick:b.tick,playerSteamId:BigInt(b.player_steamid),hasKit:b.has_kit}));
  nav('3d');
  const cmd=readyViewer(w,'A')[0];
  const bind=(events=bombs)=>desktopBombClock(cmd.clocks,rounds,events,10);
  const render=bind(),at=hudTimeline(rounds,bombs,10);
  const time=w.document.createElement('b'),label=w.document.createElement('span');
  for(const [tick,expected,progress] of [[60,'00:17',0],[83,'00:15',23],[84,'00:15'],[100,'00:13',0],
    [101,'00:13',2],[101,'00:13',2],[149,'00:09',98],[82,'00:15',22],[100,'00:13',0]]){
    const sample=at(tick);
    paintHudClock(time,label,render(sample.clock,sample.round,tick));
    assert.equal(time.textContent,expected);
    assert.equal(label.textContent,progress==null?'До взрыва C4':'C4 · Дефьюз '+progress+'%');
    assert.equal(w.drawClock(1,tick),'C4 · '+expected+(progress==null?'':' · Дефьюз '+progress+'%'));
  }
  for(const speed of [1,2]){
    const playback=new ReplayClock();playback.reset(0);
    const tick=playback.advance(1000/speed,100,10,speed,900);
    assert.equal(tick,110);
    assert.equal(w.drawClock(1,tick),'C4 · 00:12 · Дефьюз 20%');
    assert.equal(render(at(tick).clock,rounds[0],tick).label,'C4 · Дефьюз 20%');
  }
  assert.equal(w.drawClock(1,150),'C4 · DEFUSED');
  assert.equal(render(at(150).clock,rounds[0],150).phase,'defused');
  assert.doesNotMatch(w.drawClock(2,930),/C4|Дефьюз/);
  assert.equal(render(at(930).clock,rounds[1],930).phase,'play');
  for(const delta of [{hasKit:false},{tick:101},{playerSteamId:2n}]){
    const other=bombs.map((b,i)=>i===3?{...b,...delta}:b);
    assert.equal(bind(other)(at(100).clock,rounds[0],100).time,'+00:07');
  }
  fromViewer(w,'A',{type:'replay-ack',seq:cmd.seq,ok:true});
  fromViewer(w,'A',{type:'return-2d',round:1,tick:110,player:'1',speed:2,seq:cmd.seq});
  await flush();
  assert.equal(w.drawClock(1,110),'C4 · 00:12 · Дефьюз 20%');
  const original=structuredClone(r.bomb_events);
  for(const change of [b=>delete b[3].defuse_clock,b=>b[3].defuse_clock.margin++,b=>b[3].round=2,
    b=>b[2].player_steamid='9',b=>b[3].has_kit=null,b=>b[4].event_type='exploded',b=>b[1].defuse_clock.rate=20,b=>b.push({...b[0]})]){
    r.bomb_events=structuredClone(original);change(r.bomb_events);
    assert.match(w.drawClock(1,110),/^От установки · \+00:08/);
  }
});

test('review compares complete live rosters and drops advice when a frame or death disagrees',async t=>{
  const {w,$,nav}=await coach(t),a=w.state().analysis;
  a.tick_rate=10;
  Object.assign(a.rounds[0],{freeze_end_tick:20,winner_side:'CT',won:true});
  const ids=Array.from({length:10},(_,i)=>String(i+1));
  a.players=Object.fromEntries(ids.map(id=>[id,{name:'P'+id}]));
  a.kills=['6','7','8'].map((victim,i)=>({...a.kills[0],victim,tick:i?110:100,
    attacker_side:'CT',victim_side:'T',is_duel:true}));
  const events=a.kills.map((k,index)=>({index,player:'1',round:1,tick:k.tick,action:'kill',source:'kills'}));
  a.local_coach={partial:false,duel_indices:[0,1,2],reviews:[{round:1,events}]};
  const rows=[99,111].flatMap(tick=>ids.map(steamid=>({round:1,tick,steamid,side:+steamid<=5?'CT':'T',
    is_alive:tick===99||!['6','7','8'].includes(steamid)})));
  const show=frames=>{
    w.coachSamples(frames);nav('weapons');nav('profile');
    return $('.review-copy').textContent;
  };
  assert.match(show(rows),/двоих одновременно.*5 в 5 → 5 в 2.*на размен/s);
  for(const bad of [rows.slice(1),rows.concat(rows[0]),rows.map(p=>p.steamid==='7'?{...p,is_alive:true}:p)])
    assert.doesNotMatch(show(bad),/5 в 2|на размен/);
  a.local_coach.partial=true;
  assert.doesNotMatch(show(rows),/5 в 2|на размен/);
});

test('plant comparison needs the actual plant and the exact complete sample',async t=>{
  const {w,$,nav}=await coach(t),a=w.state().analysis;
  a.tick_rate=10;a.kills=[];a.rounds[0].freeze_end_tick=20;
  const rows=Array.from({length:10},(_,i)=>({round:1,tick:100,steamid:String(i+1),side:i<5?'CT':'T',
    x:i===5?110:1500,y:0,z:0,is_alive:i!==9}));
  a.players=Object.fromEntries(rows.map(p=>[p.steamid,{}]));
  a.bomb_events=[{round:1,event_type:'planted',tick:101,x:100,y:0,z:0}];
  const evidence={plant_tick:101,sample_tick:100,radius:700,near_allies:0,near_enemies:1};
  a.tactical_episodes=[{round:1,player:'1',tick:100,kind:'site',title:'Точка',evidence}];
  const show=frames=>{
    w.coachSamples(frames);nav('profile');nav('tactical');
    return $('#ti-evidence [data-review-facts]');
  };
  const card=show(rows);
  assert.match(card.textContent,/своих 0, соперников 1.*5 в 4/s);
  assert.equal(card.querySelectorAll('header button[data-tactic]').length,2);
  assert.match(card.querySelector('.review-event').textContent,/своих 0, соперников 1/);
  assert.match(card.querySelector('details.review-info').textContent,/700/);
  const face=card.cloneNode(true);
  face.querySelector('details').remove();
  assert.doesNotMatch(face.textContent,/700|HP|ед\.|тик /);
  assert.equal(show(rows.slice(1)),null);
  evidence.near_allies=1;assert.equal(show(rows),null);
  evidence.near_allies=0;a.bomb_events[0].tick=102;assert.equal(show(rows),null);
});

test('weapons separate enemy deaths, unavailable counts and an isolated recorded AWP shot',async t=>{
  const {w,$,nav}=await coach(t),a=w.state().analysis;
  a.tick_rate=10;a.rounds[0].freeze_end_tick=20;
  a.kills=[{round:1,tick:100,attacker:'9',victim:'1',attacker_side:'T',victim_side:'CT',weapon:'mp9'}];
  const fire={round:1,tick:60,event:'weapon_fire',fields:{weapon:'awp',steamid:'1'}};
  a.shot_events=[fire,{...fire,tick:80,fields:{weapon:'mp9',steamid:'9'}},
    {...fire,tick:70,fields:{weapon:'mp9',steamid:'1',player_steamid:'9'}},
    {...fire,tick:1000},{...fire,event:'other'}];
  a.damage_events=[{event:'player_hurt',round:1,tick:61,fields:{
    weapon:'awp',attacker_steamid:'1',victim_steamid:'9',attacker_side:'CT',victim_side:'T'}}];
  a.observations=[{kind:'awp_shot',round:1,tick:60,player:'1'}];
  const show=()=>{nav('profile');nav('weapons')};
  show();
  const row=()=>Array.from($('#ti-weapons tbody tr').cells,c=>c.textContent.trim());
  assert.deepEqual(row().slice(1),['1','—','—']);
  assert.doesNotMatch($('#ti-weapons tbody').textContent,/mp9/i);
  assert.match($('#ti-weapons .ti-bar').textContent,/mp9.*1/i);
  assert.match($('#ti-weapons .review-event').textContent,/не хватает данных/);
  for(const mode of ['2D','3D']){
    const d=$('#ti-weapons header [data-proof="'+mode+'"]').dataset;
    assert.deepEqual([d.round,d.tick,d.focus],['1','60','1']);
  }
  a.damage_events[0].fields.dmg_health_taken=0;
  a.shot_events=[];
  show();
  assert.deepEqual(row().slice(1),['—','—','0']);
  assert.equal($('#ti-weapons [data-proof]'),null);
  assert.match($('#ti-weapons').textContent,/пропуски/);
  a.kills[0].weapon='m4a1';
  a.kills.push({...a.kills[0],tick:110,weapon:'m4a4',attacker:'1',victim:'9',
    attacker_side:'CT',victim_side:'T'});
  show();
  assert.match(row()[0],/m4a4/);
  assert.equal(row()[2],'1');
});

test('a later AWP frag needs the selected shooter and a distinct intervening shot',async t=>{
  const {w,$,nav}=await coach(t),a=w.state().analysis;
  a.tick_rate=10;a.rounds[0].freeze_end_tick=20;
  Object.assign(a.kills[0],{attacker_side:'CT',victim_side:'T',is_duel:true});
  const fire=tick=>({round:1,tick,event:'weapon_fire',fields:{weapon:'awp',steamid:'1'}});
  a.shot_events=[fire(60),fire(80),fire(100)];
  a.observations=[{kind:'awp_shot',round:1,tick:60,player:'1',samples:[59,81],distance_xy:20}];
  const show=()=>{nav('profile');nav('weapons');return $('#ti-weapons').textContent};
  assert.match(show(),/До фрага.*не подтверждает попадание/s);
  a.kills[0].attacker='2';assert.doesNotMatch(show(),/До фрага/);
  a.kills[0].attacker='1';a.shot_events[1].fields.steamid='2';assert.doesNotMatch(show(),/До фрага/);
  a.shot_events[1]=fire(80);a.shot_events.push(fire(80));assert.doesNotMatch(show(),/До фрага/);
});

test('private browser copy round trip, closed schema, corrupt bytes and late reads',async t=>{
  const {w,nav,click}=await coach(t),a=w.state().analysis;
  a.tick_rate=10;a.rounds[0].freeze_end_tick=20;
  a.local_coach={partial:false,duel_indices:[0],reviews:[]};
  a.coach_method_references=[{source_title:'SyntheticCaptainYQ52L78'}];
  a.shared_reference_cases=[{source:'SyntheticCaptainYQ52L78'}];
  a.players['1'].name='PRIVATE_NAME';a.source_path='PRIVATE_PATH';a.chat_events=['PRIVATE_CHAT'];
  a.players['76561198000000000']={name:'PRIVATE_ALIAS'};
  Object.assign(a.kills[0],{attacker_side:'CT',victim_side:'T',is_duel:true});
  a.shot_events=[60,80].map(tick=>({round:1,tick,event:'weapon_fire',fields:{weapon:'awp',steamid:'1'}}));
  a.observations=[{kind:'awp_shot',round:1,tick:60,player:'1',samples:[59,81],distance_xy:20}];
  a.map_snapshots=[59,81].map((tick,i)=>({round:1,tick,steamid:'1',x:i*20,y:0,side:'CT',is_alive:true,health:100}));
  w.coachSamples(a.map_snapshots);
  const saved=Promise.withResolvers();
  w.TextEncoder=TextEncoder;w.Blob=Blob;
  Object.defineProperty(w.crypto,'subtle',{value:crypto.subtle});
  w.URL.createObjectURL=b=>{saved.resolve(b);return 'blob:copy'};
  w.HTMLAnchorElement.prototype.click=()=>{};
  nav('profile');click('[data-browser-copy]');
  const bytes=new Uint8Array(await (await saved.promise).arrayBuffer());
  const json=new TextDecoder().decode(bytes.slice(42));
  assert.doesNotMatch(json,/SyntheticCaptainYQ52L78|PRIVATE|76561198000000000|steamid|match_id/i);
  const src=name=>readFileSync(new URL('local-report/'+name,web),'utf8');
  const dom=new JSDOM(src('index.html'),{url:'http://localhost/local-report/',runScripts:'outside-only',pretendToBeVisual:true});
  const v=dom.window,get=id=>v.document.getElementById(id);
  t.after(()=>v.close());
  v.scrollTo=()=>{};v.TextDecoder=TextDecoder;
  Object.defineProperty(v.crypto,'subtle',{value:crypto.subtle});
  v.eval(src('report.js')+'\nwindow.validateCopy=validate');
  const file=new File([bytes],'test.aqreport'),load=f=>get('file').onchange({target:{files:[f]}});
  await load(file);
  assert.doesNotMatch(v.document.body.textContent,/SyntheticCaptainYQ52L78/);
  assert.equal(v.document.querySelectorAll('nav button:enabled').length,9);
  v.document.querySelectorAll('nav button')[3].click();
  assert.match(get('view').textContent,/00:04.*не подтверждает попадание/s);
  const data=JSON.parse(json);
  assert.equal(v.document.querySelector('.aq-methods'),null);
  const modern={...data,players:[[data.rounds.length,1,0,0,100,100,...data.players[0].slice(6)],...data.players.slice(1)],
    methods:[100*data.rounds.length,99,0,data.rounds.length,0]};
  v.validateCopy(modern,2);
  assert.throws(()=>v.validateCopy(modern));
  assert.throws(()=>v.validateCopy(data,2));
  for(const methods of [[0,0,0,null,null],[null,0,0,1,1],[null,null,null,null,null],
    [null,null,null,0,1],[null,null,null,1,-1],[null,null,null,1,0,"extra"],["x",1,1,1,1]])
    assert.throws(()=>v.validateCopy({...modern,methods},2));
  assert.throws(()=>v.validateCopy({...data,extra:true}));
  assert.throws(()=>v.validateCopy({...data,frames:[...data.frames,data.frames[0]]}));
  assert.throws(()=>v.validateCopy({...data,cards:[['awp',1,901,...data.cards[0].slice(3)]]}));
  const v3={...modern,methods:null,rounds:[[1,1,20,200,true,"CT"]],
    frames:[[1,30,0,1,1,1,1],[1,40,0,1,1,1,1]],cards:[],lessons:[["flash",1,30,40,null,null,null]]};
  v3.players=v3.players.map(p=>[1,...p.slice(1)]);
  v.validateCopy(v3,3);
  assert.throws(()=>v.validateCopy(v3,2));
  assert.throws(()=>v.validateCopy({...v3,provider:"PRIVATE"},3));
  assert.throws(()=>v.validateCopy({...v3,frames:v3.frames.slice(1)},3));
  assert.throws(()=>v.validateCopy({...v3,rounds:[[1,1,20,200,true,"T"]]},3));
  for(const lessons of [[],[...v3.lessons,...v3.lessons],[["free text",1,30,40,null,null,null]],
    [["flash",1,10,40,null,null,null]],[["flash",1,40,30,null,null,null]],
    [["first",1,30,40,39,2,2]],[["flash",1,30,40,null,null,"PRIVATE"]]])
    assert.throws(()=>v.validateCopy({...v3,lessons},3));
  const late=Promise.withResolvers();
  const pending=load({name:file.name,size:file.size,arrayBuffer:()=>late.promise});
  bytes[45]^=1;
  await load(new File([bytes],file.name));
  late.resolve(await file.arrayBuffer());await pending;
  assert.match(get('status').textContent,/не открыт/);
  assert.equal(get('view').textContent,'');
  assert.equal(v.document.querySelectorAll('nav button:enabled').length,1);
});

test('a buy event cannot masquerade as an exact live 2D link',async t=>{
  const {w,$,nav}=await coach(t),a=w.state().analysis;
  a.tick_rate=64;a.rounds[0].freeze_end_tick=40;
  nav('profile');
  let message='';
  w.alert=text=>{message=text};
  await w.jump2D({round:1,tick:39},'1',true);
  assert.match(message,/закупки/);
  assert.equal($('#page-replay').hidden,true);
  await w.jump2D({round:1,tick:41},'1',true);
  assert.equal(Number($('#tickSlider').value)*64,1);
  assert.equal(w.state().selected,'1');
});

test('selected-player comparison isolates trade credit and suppresses inconsistent evidence',()=>{
  const compare=new Function('selected','REPORT_VERSION','knownResult',
    tactical.slice(tactical.indexOf('  function tradeComparison'),tactical.indexOf('  function overview()'))+
    'return methodComparison;')('1',5,r=>r.won===true);
  const kill=(tick,attacker,victim,attacker_side,victim_side)=>({
    round:1,phase:'round',tick,attacker,victim,attacker_side,victim_side,is_duel:true,assister:null
  });
  const kills=[kill(90,'4','1','T','CT'),kill(100,'4','2','T','CT'),kill(426,'3','4','CT','T')];
  const stats={kills:0,deaths:1,assists:0,rounds_played:1,kast_rounds:1,kast:100,
    total_damage:34,adr:34,scoreboard_tick:500,scoreboard:{total_damage:34,scoreboard_tick:500},
    damage_audit:{coverage:'events',live_hp:31,capped:30,post_hp:3,unknown_hits:0}};
  const report={analysis_version:5,steamid:'1',players:{1:{},2:{},3:{},4:{}},tick_rate:64,
    rounds:[{round:1,player_side:'CT',won:true,time_known:true,start_tick:5,freeze_end_tick:60,end_tick:500,kills}],
    local_coach:{partial:false},timeline:{diagnostics:{sources:{kills:{indexed:3,skipped:0}}}},
    player_stats:{1:stats},personal_stats:{adr_source:'scoreboard'},kills,kill_events:structuredClone(kills)};
  assert.deepEqual(compare(report),{n:1,changed:[1],values:[34,30,3,1,0]});
  assert.equal(compare({...report,steamid:'2'}),null);
  assert.equal(compare({...report,local_coach:{partial:true}}),null);
  assert.equal(compare({...report,analysis_version:4}),null);
  for(const mutate of [
    r=>r.kill_events.pop(),r=>r.kill_events[0].victim='2',r=>r.players['4']=null,
    r=>r.rounds[0].time_known=false,r=>r.player_stats[1].kills++,
    r=>r.kill_events[1].tick=r.kills[1].tick=90,
    r=>r.kill_events[2].tick=r.kills[2].tick=427,
  ]){
    const a=structuredClone(report);mutate(a);
    assert.deepEqual(compare(a).values,[34,30,3,null,null]);
  }
  // A separate final scoreboard kill must not grant a live KAST credit.
  const split=structuredClone(report),row=split.player_stats[1];
  const board={kills:1,deaths:1,assists:0};
  Object.assign(row,board);Object.assign(row.scoreboard,board);
  Object.assign(split.personal_stats,board,{scoreboard_tick:500,event_assists:0});
  assert.deepEqual(compare(split).values,[34,30,3,null,null]); // no native live counters in old report
  Object.assign(split.personal_stats,{event_kills:0,event_deaths:1});
  assert.deepEqual(compare(split).values,[34,30,3,1,0]);
  for(const mutate of [
    r=>r.personal_stats.event_kills++,r=>r.personal_stats.event_assists++,
    r=>delete r.personal_stats.event_deaths,r=>r.personal_stats.scoreboard_tick--,
    r=>r.player_stats[1].scoreboard.kills++,r=>r.personal_stats.kills++,
    r=>r.kill_events[0].victim='2',r=>r.player_stats[1].kast_rounds=0,
  ]){
    const broken=structuredClone(split);mutate(broken);
    assert.deepEqual(compare(broken).values,[34,30,3,null,null]);
  }
  stats.damage_audit.unknown_hits=1;
  assert.deepEqual(compare(report).values,[null,null,null,1,0]);
  kills[2].assister=report.kill_events[2].assister='1';
  stats.assists=1;
  assert.deepEqual(compare(report).values,[null,null,null,1,1]);
  assert.equal(compare({...report,kill_events:[]}),null);
});

test('private radar uses desktop coordinates and verifies file bytes before decode',async()=>{
  const src=readFileSync(new URL('local-report/report.js',web),'utf8');
  let decoded=0,closed=0;
  const createImageBitmap=async blob=>{
    decoded++;
    assert.equal(blob.type,'image/png');
    return {width:1024,height:decoded===1?1024:512,close(){closed++}};
  };
  const {project,readRadar,radars}=new Function('createImageBitmap','check',
    src.slice(src.indexOf('const radars='),src.indexOf('let speed=1,radar=null'))+
    'return {project,readRadar,radars}')(createImageBitmap,assert.ok);
  for(const [key,x,y,s] of [['de_mirage',-3230,1713,5],['de_ancient',-2953,2164,5],['de_dust2',-2476,3239,4.4]]){
    assert.deepEqual(project(radars[key],x,y),[0,0]);
    const [u,v]=project(radars[key],x+100*s,y-50*s);
    assert(Math.abs(u-100)<1e-10&&Math.abs(v-50)<1e-10);
  }
  // Synthetic header and decoder only. Never ship the source textures.
  const bytes=Buffer.alloc(32);
  bytes.writeUInt32BE(0x89504e47);bytes.writeUInt32BE(1024,16);bytes.writeUInt32BE(1024,20);
  const input=()=>new File([bytes],'de_mirage-0440429f.png');
  const pin=Buffer.from(await crypto.subtle.digest('SHA-256',bytes)).toString('hex');
  const fixture=[0,0,1,[pin]];
  await assert.rejects(readRadar(input(),radars.de_mirage));
  await assert.rejects(readRadar(input(),undefined));
  await assert.rejects(readRadar({size:1024*1024+1},fixture));
  bytes[31]=1;await assert.rejects(readRadar(input(),fixture));bytes[31]=0;
  bytes.writeUInt32BE(2048,20);await assert.rejects(readRadar(input(),fixture));bytes.writeUInt32BE(1024,20);
  assert.equal(decoded,0);
  const bitmap=await readRadar(input(),fixture);
  assert.equal(bitmap.height,1024);
  await assert.rejects(readRadar(input(),fixture));
  assert.equal(closed,1);
});

test('local replay projects only corroborated pairs, including simultaneous victims, without private fields',()=>{
  const project=new Function('coachDuel',tactical.slice(tactical.indexOf('  function browserKills'),tactical.indexOf('  function browserCopy()'))+
    'return browserKills')((k,r,i)=>k.tick>=r.freeze_end_tick&&i<2);
  const kills=['202','303'].map(victim=>({round:1,tick:100,attacker:'101',victim,attacker_side:'CT',victim_side:'T',
    is_duel:true,private:'not exported'}));
  const a={tick_rate:64,rounds:[{round:1,start_tick:1,freeze_end_tick:60,end_tick:200,player_side:'CT',time_known:true,kills}],
    kills,kill_events:kills.map(k=>({...k,phase:'round'})).reverse(),
    local_coach:{duel_indices:[0,1],uncertain_rounds:[],partial:false}};
  const slots=new Map([['101',0],['202',1],['303',2]]);
  const frames=[100,108].flatMap(t=>[0,1,2].map(i=>[1,t,i,0,0,i?2:1,Number(!i||t===100)]));
  const result=project(a,slots,frames);
  assert.deepEqual(result,[[1,100,0,1],[1,100,0,2]]);
  for(const change of [r=>r.local_coach.partial=true,r=>r.local_coach.uncertain_rounds.push(1),
    r=>r.rounds[0].time_known=false,r=>r.kill_events.pop(),r=>r.kill_events.reverse().forEach(k=>k.attacker='303')]){
    const bad=structuredClone(a);change(bad);
    assert.deepEqual(project(bad,slots,frames),[]);
  }
  assert.deepEqual(project(a,slots,frames.slice(0,3)),[]);
  const src=readFileSync(new URL('local-report/report.js',web),'utf8');
  const validate=new Function(src.slice(0,src.indexOf('async function readFile'))+'return validate')();
  const data={map:'de_mirage',rounds:[[1,1,60,200,true,'CT']],players:[0,1,2].map(()=>Array(10).fill(null)),
    frames,events:result,rate:64,cards:[],lessons:[],methods:null};
  assert.deepEqual(validate(data,4).feeds,[result]);
  assert.throws(()=>validate(data,3));
  for(const events of [[],[result[0],result[0]],[[1,100,0,1,'private']],[[1,100,0,3]],[[1,100,2,1]],
    [[1,100,1,1]],[[1,99,0,1]],[[1,59,0,1]],[[1,100,0,'1']],[[1,109,0,1]]])
    assert.throws(()=>validate({...data,events},4));
  for(const extra of [[1,101,1,0,0,1,1],[1,109,1,0,0,2,1]]){
    const bad={...data,frames:[...frames,extra]};
    assert.throws(()=>validate(bad,4));
  }
});

test('overview and rosters keep the selected team first and aggregate the same board rows',async t=>{
  const {w,$,nav}=await coach(t);
  const a=w.state().analysis;
  a.players={};a.player_stats={};
  for(let i=1;i<=10;i++){
    const mine=i<=5;
    a.players[i]={name:'player '+i,match_team:mine?'B':'A'};
    const scoreboard={scoreboard_tick:899,kills:mine?2:1,deaths:1,assists:0,total_damage:80,adr:80};
    a.player_stats[i]={...scoreboard,scoreboard,rounds_played:1,kast_rounds:1,kast:100};
  }
  Object.assign(a.rounds[0],{won:true,winner_side:'CT'});
  a.map_snapshots=[{round:1,steamid:'6',side:'T'}];
  Object.assign(a.kills[0],{attacker_side:'CT',victim_side:'T',is_duel:true});
  const draw=()=>{w.renderMatchCenter();nav('review')};
  draw();
  const first=()=>$('#matchSummary .match-side-card');
  assert.equal(first().querySelector('.match-side-score').textContent,'1');
  assert.equal(first().querySelector('.match-side-kda').textContent,'K 10 · D 5 · A 0');
  assert.ok($('#matchSummary tbody').querySelector('.aq-selected'));
  assert.match($('#ti-review .result-line').textContent,/1\s*:\s*0.*Победа/s);
  const line=$('#ti-review .aq-lineup').textContent;
  assert.match(line,/2 \/ 1 \/ 0.*ADR80.*KAST %100.*Табло CS2/s);
  nav('profile');
  assert.equal($('#ti-profile .aq-lineup').textContent,line);
  a.rounds[0].won=false;
  draw();
  assert.match($('#ti-review .result-line').textContent,/Неполные данные/);
  assert.equal(first().querySelector('.match-side-score').textContent,'—');
  a.rounds[0].won=null;
  delete a.player_stats[1];
  draw();
  assert.equal(first().querySelector('.match-side-score').textContent,'—');
  assert.equal(first().querySelector('.match-side-kda').textContent,'K — · D — · A —');
  assert.equal($('#matchSummary .aq-selected').cells[1].textContent,'—');
  assert.match($('#ti-review .aq-lineup').textContent,/— \/ — \/ —/);
});

test('an exact 2D jump owns the timeline immediately and a late radar cannot undo manual seek',async t=>{
  const {w,$}=await coach(t),a=w.state().analysis;
  a.tick_rate=64;a.rounds[0].freeze_end_tick=40;
  const layers=Promise.withResolvers();
  w.loadReplayLayers=()=>layers.promise;
  $("#replayKillFeed").textContent="old event";
  const pending=w.jump2D({round:1,tick:168},'1',true);
  assert.equal($("#replayKillFeed").textContent,"");
  const slider=$('#tickSlider');
  assert.equal(Number(slider.value),2);
  slider.value='4';slider.dispatchEvent(new w.Event('input'));
  layers.resolve({upper:null,lower:null});
  await pending;
  assert.equal(Number(slider.value),4);
  assert.equal(w.state().selected,'1');
});

test('a mismatched or late radar cannot replace the current map or manual seek',async t=>{
  const {w,$}=await coach(t),a=w.state().analysis;
  a.tick_rate=64;a.rounds[0].freeze_end_tick=40;
  a.map_name='de_test';
  const mock=w.mock;
  w.mock=(url,opts)=>url.startsWith('/api/maps/')?
    Promise.resolve({map:'de_other',image:'wrong'}):mock(url,opts);
  const mismatched=await w.loadReplayLayers(a.map_name);
  assert.equal(mismatched.upper,null);
  assert.equal(mismatched.lower,null);
  const delayed=Promise.withResolvers();
  w.loadReplayLayers=()=>delayed.promise;
  const old=w.jump2D({round:1,tick:104},'1',true);
  a.map_name='de_second';
  w.loadReplayLayers=async()=>({upper:null,lower:null});
  await w.jump2D({round:1,tick:232},'1',true);
  delayed.resolve({upper:{map:'de_test',image:'old'},lower:null});
  await old;
  assert.equal($('#replayMap').textContent,'de_second');
  assert.match($('#mapInner').textContent,/недоступен/);
  assert.match($('#mapDataNote').textContent,/Нет координат/);
  assert.equal(Number($('#tickSlider').value),3);
});

test('replay labels show elapsed time, including smoke, without inventing an unknown clock',async t=>{
  const {w,$}=await coach(t),a=w.state().analysis;
  a.tick_rate=64;
  const rd=a.rounds[0];
  Object.assign(rd,{start_tick:10,freeze_end_tick:40,end_tick:500,time_known:true});
  a.smoke_effects=[{round:1,tick:104,estimated_end:232,radius:50,center:[0,0,0]}];
  w.loadReplayLayers=async()=>({upper:null,lower:null});
  await w.jump2D({round:1,tick:168},'1',true);
  assert.match($('#mapDataNote').textContent,/Радар недоступен · Раунд 1 · 00:02/);
  assert.match($('#tickSlider').getAttribute('aria-valuetext'),/00:02/);
  function smoke(){
    const svg=w.document.createElementNS('http://www.w3.org/2000/svg','svg');
    w.drawSmoke(svg,1,168,()=>({x:1,y:1}),1,1024,'upper');
    return svg.querySelector('title').textContent;
  }
  assert.match(smoke(),/начало 00:01 · ожидаемое рассеивание 00:03/);
  for(const live of [10,500,null,40]){
    rd.freeze_end_tick=live;rd.time_known=live!==40;
    w.drawMap();
    assert.match($('#tickSlider').getAttribute('aria-valuetext'),/время неизвестно/);
    assert.match($('#mapDataNote').textContent,/время неизвестно/);
    assert.doesNotMatch(smoke(),/тик|104|232|\d:\d/);
  }
});

test('round details and contact cards use the same event clock, never a guessed countdown',async t=>{
  const {w,$}=await coach(t),a=w.state().analysis;
  a.tick_rate=64;
  const rd=a.rounds[0];
  Object.assign(rd,{freeze_end_tick:36,time_known:false});
  w.showRound(1);
  assert.doesNotMatch($('#roundDetails').textContent,/\d:\d\d/);
  rd.time_known=true;
  w.showRound(1);
  assert.match($('#roundDetails').textContent,/00:01/);
});

test('browser picker recovers a stale demo path only on user action without a native bridge',async t=>{
  const {w,$,click}=await viewer(t);
  assert.equal(w.pywebview,undefined);
  const input=$('#demoPath'),calls=[],mock=w.mock;
  input.value='/old/removed.dem';
  w.mock=async(url,opts)=>{
    if(!url.startsWith('/api/browse'))return mock(url,opts);
    calls.push(url);
    if(calls.length<3)throw Error('Missing <img>');
    return {path:'/demos',entries:[{name:'match.dem',type:'file'}]};
  };
  click('#browseBtn');await flush();
  assert.deepEqual(calls,['/api/browse?path=%2Fold%2Fremoved.dem']);
  assert.equal($('.picker-list [role=alert]').textContent,'Missing <img>');
  assert.equal($('.picker-list img'),null);
  click('.picker-list button');await flush();
  assert.equal($('.picker-list button').textContent,'Повторить');
  click('.picker-list button');await flush();
  assert.deepEqual(calls.slice(1),['/api/browse','/api/browse']);
  assert.equal(input.value,'/old/removed.dem');
  click('.picker-entry[data-type=file]');
  assert.equal(input.value,'/demos/match.dem');
  assert.equal($('.picker-backdrop'),null);
});

test('Coach history picker binds a verified AI topic to its own event and never requests names',async t=>{
  const {w,$,click,nav,open,latest,requests}=await viewer(t);
  nav('coach');click('#coachChoose');
  open('B'); // Previous ordinary history list cannot open during refresh.
  assert.equal(requests('analyses/B').length,0);
  await flush();
  assert.equal($('[data-match="A"]').textContent,'В Coach');
  open('A');
  const a=report('A');
  a.tick_rate=10;a.rounds[0].freeze_end_tick=20;
  latest('analyses/A').resolve(a);await flush();
  assert.equal(w.document.activeElement,$('#coachLocal'));
  assert.equal(requests('faceit').length+requests('explain-demo').length,0);
  const calls=[];
  w.jump2D=(e,id,exact)=>calls.push([e.round,e.tick,id,exact]);
  w.coach3D=(round,tick)=>calls.push([round,tick]);
  for(const topic of ['trade','untrusted']){
    click('#coachBtn');
    const req=latest('explain-demo');
    assert.equal(req.coachReport,a);
    const result=answer('untrusted');
    Object.assign(result.episodes[0],{review_topic:topic,action:'kill'});
    req.resolve({...result,local:false});await flush();
    const picks=$('.coach-picks');
    assert.doesNotMatch(picks.textContent,/untrusted/);
    if(topic==='trade'){
      assert.match(picks.textContent,/R1.*00:08.*Фокус AI.*размен/s);
      for(const b of picks.querySelectorAll('button'))b.click();
    }else assert.equal(picks.querySelector('.coach-topic'),null);
  }
  assert.deepEqual(calls,[[1,100,'1',true],[1,100]]);
  nav('history');await flush();
  assert.equal($('[data-match="A"]').textContent,'Открыть');
});

test('Captain shows save scope and removes private results, drafts and late searches on exit',async t=>{
  const {w,$,nav,click}=await coach(t);
  nav('knowledge');await flush();
  const form=$('#cap-create'),scope=()=>form.querySelector('[data-scope]').textContent;
  const choose=(key,value)=>{
    const el=form.elements[key];el.value=value;el.dispatchEvent(new w.Event('change'));
  };
  assert.match(scope(),/любого игрока/);
  choose('contact','0');assert.match(scope(),/Запись игрока · player/);
  choose('contact','');assert.match(scope(),/любого игрока/);
  choose('kind','observation');assert.match(scope(),/Запись игрока/);
  choose('kind','hypothesis');assert.match(scope(),/Запись игрока/);
  choose('kind','fact');assert.match(scope(),/Выбери контакт/);
  choose('kind','observation');form.elements.note.value='PRIVATE_DRAFT';
  const delayed=Promise.withResolvers(),original=w.mock;
  w.mock=(url,opts)=>url.startsWith('/api/captain?')?delayed.promise:original(url,opts);
  click('#cap-filter button');
  nav('history');
  assert.equal($('#cap-results'),null);
  assert.equal(form.isConnected,false);
  delayed.resolve({items:[{title:'PRIVATE_LATE',kind:'observation'}],total:1});
  await flush();
  assert.equal($('#ti-knowledge').textContent,'');
});
