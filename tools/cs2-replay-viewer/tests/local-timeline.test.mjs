import assert from 'node:assert/strict';
import test from 'node:test';
import {anchorLabel,fragmentTime,guides,groupsForWidth,indexTimeline,playbackRow} from '../local-import/timeline.mjs';

const players=[{},{}];
const round={Start:640,Live:768,End:7040};
const kill=(tick,victim=2)=>({tick,by:3-victim,victim});
const bomb=(tick,eventType='planted')=>({tick,eventType});

test('fragment time uses tick differences, including freeze and the recorded tail',()=>{
  assert.equal(fragmentTime(0,64),'0:00,000');
  assert.equal(fragmentTime(round.Live-round.Start,64),'0:02,000');
  assert.equal(fragmentTime(round.End-round.Start,64),'1:40,000');
  assert.equal(fragmentTime(1,128),'0:00,008');
  assert.equal(fragmentTime(3839,64),'0:59,984');
  for(const rate of [0,-1,NaN,Infinity])assert.equal(fragmentTime(30,rate),'—');
});

test('simultaneous kills, grenades and C4 remain separate even at identical ticks',()=>{
  const views=new Map([[1,{items:[{tick:800,text:'Бросок · Дым'},{tick:800,text:'Бросок · HE'}]}],[2,null]]);
  const [row]=indexTimeline([round],players,[kill(800),kill(800,1),kill(801)],[bomb(800)],views);
  const hits=row.marks.filter(m=>m.tick===800);
  assert.deepEqual(hits.map(m=>m.kind),['kill','kill','bomb','utility','utility']);
  assert.match(hits[0].text,/№1 → №2/);
  assert.match(hits[1].text,/№2 → №1/);
  for(const width of [250,740,1120]){
    const groups=groupsForWidth(row,width);
    assert.deepEqual(groups.flatMap(g=>g.items),row.marks);
    assert.ok(groups.find(g=>g.items.includes(hits[0])).items.some(m=>m.tick===801));
    assert.ok(groups.every((g,i)=>g.left>=0&&g.left+30<=width&&(!i||g.left-groups[i-1].left>=33)));
  }
});

test('the next round owns a shared boundary event, gaps and warmup stay outside',()=>{
  const rounds=[round,{Start:7040,Live:0,End:7500},{Start:7800,End:9000}];
  const rows=indexTimeline(rounds,players,[639,640,7040,7500,7501,7700,7800,9000,9001].map(t=>kill(t)),[bomb(7040)]);
  assert.deepEqual(rows.map(r=>r.marks.filter(m=>m.kind==='kill').map(m=>m.tick)),[[640],[7040,7500],[7800,9000]]);
  assert.deepEqual(rows.map(r=>r.marks.filter(m=>m.kind==='bomb').length),[0,1,0]);
  assert.deepEqual(rows.map(r=>r.live),[768,null,null]);
});

test('missing timing, invalid ticks, unknown C4 events and absent utility add no invented marks',()=>{
  for(const Live of [0,undefined,640,7040,7041,650.2]){
    const [row]=indexTimeline([{...round,Live}],players,[kill(650,0),kill(650,3),kill(650.1),null],
      [bomb(680,'unknown'),bomb(NaN),bomb(641.1),null]);
    assert.deepEqual(row.marks.map(m=>m.kind),['start','end']);
    assert.equal(row.live,null);
  }
  const [row]=indexTimeline([round],players,[{tick:820,victim:1}],[bomb(900,'defuse_aborted')]);
  assert.deepEqual(row.marks.map(m=>m.kind),['start','live','kill','bomb','end']);
  assert.match(row.marks[2].text,/— → №1/);
  assert.match(row.marks[3].text,/прервано/);
});

test('regrouping dense ticks at a new width never changes event order or source data',()=>{
  const kills=Array.from({length:1000},(_,i)=>kill(2000-i));
  const copy=structuredClone(kills);
  const [row]=indexTimeline([round],players,kills);
  const small=groupsForWidth(row,300),large=groupsForWidth(row,1300);
  assert.ok(large.length>small.length);
  assert.deepEqual(large.flatMap(g=>g.items),small.flatMap(g=>g.items));
  assert.deepEqual(kills,copy);
});

test('elapsed guides are anchored to the fragment start and adapt to the available width',()=>{
  const row={start:3000,end:3000+90*64};
  const wide=guides(row,64,930);
  assert.deepEqual(wide.map(g=>g.label),['0:00','0:15','0:30','0:45','1:00','1:15']);
  assert.equal(wide[3].left,450);
  assert.ok(guides(row,64,360).length<wide.length);
  assert.deepEqual(guides(row,0,930),[]);
  assert.deepEqual(guides(row,64,0),[]);
});

test('visible rail excludes buy without moving early events onto the first playable moment',()=>{
  const [raw]=indexTimeline([round],players,[kill(767),kill(768)],[bomb(740)]);
  const view=playbackRow(raw);
  assert.equal(view.start,768);
  assert.equal(view.excluded,2);
  assert.deepEqual(view.marks.map(m=>m.tick),[768,768,7040]);
  assert.deepEqual(raw.marks.map(m=>m.tick),[640,740,767,768,768,7040]);
  assert.equal(groupsForWidth(view,550)[0].left,0);
  assert.equal(fragmentTime(view.end-view.start,64),'1:38,000');
  const [unknown]=indexTimeline([{...round,Live:0}],players,[kill(767)]);
  assert.equal(playbackRow(unknown),unknown);
});

test('event links preserve exact payload, refuse pre-live and distinguish recording time',()=>{
  const model={rate:64,rounds:[round,{...round,Live:0}]},calls=[];
  function link(index,tick){
    const button={dataset:{}};
    const label=anchorLabel(button,model,index,tick,(i,t,origin)=>{assert.equal(origin,button);calls.push([i,t])});
    assert.equal(button.dataset.tick,tick);
    assert.doesNotMatch(label,/тик/i);
    button.onclick?.();
    return [label,button.disabled];
  }
  assert.deepEqual(link(0,767),['До конца закупки · повтор недоступен',true]);
  assert.equal(link(0,7041)[1],true);
  assert.deepEqual(calls,[]);
  assert.equal(link(0,768)[0],'0:00,000');
  assert.equal(link(0,769)[0],'0:00,016');
  assert.equal(link(1,704)[0],'От начала записи раунда · 0:01,000');
  assert.deepEqual(calls,[[0,768],[0,769],[1,704]]);
});
