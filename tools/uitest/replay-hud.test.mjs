import test from 'node:test';
import assert from 'node:assert/strict';
import { JSDOM } from 'jsdom';
import { updateTeam } from '../cs2-replay-viewer/src/lib/replay/hud.ts';

test('3D HUD preserves focus, icons and Steam IDs when a teammate dies or disconnects', t => {
  const dom = new JSDOM('<div id="team"></div>');
  t.after(() => dom.window.close());
  const panel = dom.window.document.getElementById('team');
  const a = {id:'76561198000000001', dead:false, selected:false, content:'100'};
  const b = {id:'76561198000000002', dead:false, selected:true, content:'<img alt="AWP">'};
  updateTeam(panel, [a,b]);
  const button = panel.lastElementChild;
  const icon = button.firstElementChild;
  button.focus();
  const observer = new dom.window.MutationObserver(() => {});
  observer.observe(panel, {attributes:true, childList:true, subtree:true});
  updateTeam(panel, [a,b]);
  assert.equal(observer.takeRecords().length,0);
  updateTeam(panel, [{...a,dead:true,content:'ELIM'},b]);
  assert.equal(panel.firstElementChild.textContent,'ELIM');
  updateTeam(panel, [b]);
  updateTeam(panel, [a,b]);
  assert.equal(panel.lastElementChild,button);
  assert.equal(button.firstElementChild,icon);
  assert.equal(button.dataset.steamid,b.id);
  assert.equal(button.ownerDocument.activeElement,button);
  updateTeam(panel, [{...a,selected:true},{...b,selected:false}]);
  assert.equal(button.getAttribute('aria-pressed'),'false');
  assert.equal(panel.firstElementChild.getAttribute('aria-pressed'),'true');
  updateTeam(panel, []);
  assert.equal(panel.querySelectorAll('[data-steamid]').length,0);
  updateTeam(panel, [b]);
  assert.equal(panel.children.length,1);
  assert.equal(panel.firstElementChild.dataset.steamid,b.id);
  observer.disconnect();
});

import {readFileSync} from 'node:fs';
import {hudTimeline, paintHudClock} from '../cs2-replay-viewer/src/lib/replay/hud-clock.ts';

test('actual HUD markup shows C4 phase in game POV and clears it on a new replay', t=>{
  const frontend=new URL('../cs2-replay-viewer/frontend/',import.meta.url);
  const dom=new JSDOM(readFileSync(new URL('index.html',frontend),'utf8'));
  t.after(()=>dom.window.close());
  const doc=dom.window.document;
  const css=doc.createElement('style');
  css.textContent=readFileSync(new URL('src/pov.css',frontend),'utf8');
  doc.head.append(css);
  const clock=doc.getElementById('hud-clock'), label=doc.getElementById('hud-phase');
  clock.closest('.stage').dataset.pov='game';
  const at=hudTimeline([{startTick:10,endTick:900,freezetimeEndTick:50}],
    [{tick:100,eventType:'planted'},{tick:555,eventType:'exploded'}],128);
  paintHudClock(clock,label,at(555).clock);
  assert.equal(label.textContent,'Взрыв');
  paintHudClock(clock,label,at(356).clock);
  assert.equal(clock.textContent,'+00:02');
  assert.match(label.textContent,/C4/);
  assert.notEqual(dom.window.getComputedStyle(label).display,'none');
  paintHudClock(clock,label,hudTimeline([],[],0)(356).clock);
  assert.equal(clock.textContent,'--:--');
  assert.doesNotMatch(clock.getAttribute('aria-label')+label.textContent,/C4/);
});

import {copyReport} from '../cs2-replay-viewer/frontend/src/measurement.ts';
test('measurement text is opt-in and selectable without clipboard permissions',async t=>{
  const dom=new JSDOM(readFileSync(new URL('../cs2-replay-viewer/frontend/index.html',import.meta.url),'utf8'));
  t.after(()=>dom.window.close());
  const doc=dom.window.document;
  const field=doc.getElementById('measure-report'), note=doc.getElementById('measure-note');
  assert.ok(field.hidden && field.readOnly && doc.getElementById('copy-report').disabled);
  field.hidden=false;
  field.value='10 s local';
  await copyReport(field,note);
  assert.equal(field.selectionEnd,field.value.length);
  assert.match(note.textContent,/Ctrl/);
  let copied;
  Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:s=>{copied=s}}});
  t.after(()=>delete navigator.clipboard);
  await copyReport(field,note);
  assert.equal(copied,field.value);
  assert.equal(note.textContent,'Скопировано');
});

test('2D slider can seek the tick before, at and after a death without moving the event', t=>{
  const html=readFileSync(new URL('../../vodcoach/web/index.html',import.meta.url),'utf8');
  const dom=new JSDOM('<input type="range" id="tickSlider">');
  t.after(()=>dom.window.close());
  const slider=dom.window.document.querySelector('input');
  const functions=['configureReplayTimeline','frameIndexAtTick','setReplayElapsed']
    .map(name=>html.split('\n').find(line=>line.startsWith('function '+name+'('))).join('\n');
  const seek=new Function('$','analysis',`
    let replayTickRate,replayRoundStart,replayRoundEnd,replaySeconds,frameTick;
    const frameTicks=[100,108],drawMap=()=>{};
    ${functions}
    configureReplayTimeline(1);
    return tick=>setReplayElapsed((tick-replayRoundStart)/replayTickRate);
  `);
  for(const rate of [64,128]){
    const jump=seek(()=>slider,{rounds:[{round:1,start_tick:100,end_tick:108}],tick_rate:rate});
    for(const tick of [102,103,104,102,103]){
      jump(tick);
      assert.equal(Number(slider.step)*rate,1);
      assert.equal(100+Number(slider.value)*rate,tick);
    }
  }
});
