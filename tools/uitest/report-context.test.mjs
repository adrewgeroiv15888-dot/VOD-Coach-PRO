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
    if(!/^\/api\/(captain\/|analyses\/|explain-|faceit\/|development\/.*proof|jobs)/.test(url))return Promise.resolve([]);
    const p=Promise.withResolvers();
    calls.push({url,...options,...p});
    return p.promise; // deliberately ignores abort
  };
  w.eval($('script:not([src])').textContent+'\n'+tactical+`
    api=window.mock;
    renderAnalysis=()=>{window.rendered=analysis.match_id; window.tactical.refresh()};
    window.state=()=>({analysis,selected,faceitNames});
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
  assert.match($('#viewerFrame').getAttribute('src'),/match_id=A.*focus=1.*tick=100/);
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
  assert.match($('#viewerFrame').getAttribute('src'),/match_id=P.*tick=100/);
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
  assert.match($('#viewerFrame').getAttribute('src'),/match_id=P.*tick=100/);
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
