import test from 'node:test';
import assert from 'node:assert/strict';
import {moment,roundHeading} from '../local-import/moment.mjs';

function node(){
  return {ownerDocument:{createElement:node},dataset:{},classList:new Set(),children:[],
    append(...items){this.children.push(...items)}};
}
const round={Number:8,Start:200,Live:264,End:600};

test('event chip retains the session label node, exact anchor and focus target',()=>{
  const button=node(),nick=node(),visits=[];
  moment(button,{rounds:[round],rate:64},0,265,(...args)=>visits.push(args),'Фраг · ',nick);
  const [clock,label]=button.children;
  assert.equal(clock.textContent,'Р8 · 0:00,016');
  assert.equal(label.children[1],nick);
  button.onclick();
  assert.deepEqual(visits,[[0,265,button]]);
});

test('unmeasured live boundary uses the recording clock, invalid anchors stay disabled',()=>{
  const button=node();
  moment(button,{rounds:[{...round,Live:0}],rate:64},0,264,()=>{},'Фраг');
  assert.equal(button.children[0].textContent,'Р8 · От начала записи раунда · 0:01,000');
  for(const at of [199,263,601,NaN]){
    const invalid=node();
    moment(invalid,{rounds:[round],rate:64},0,at,()=>{},'Фраг');
    assert.equal(invalid.disabled,true);
    assert.equal(invalid.onclick,undefined);
  }
});

test('outcome has an explicit text label even without a recorded result',()=>{
  for(const [won,text] of [[true,'Победа'],[false,'Поражение'],[null,'Исход неизвестен']]){
    const title=node();
    roundHeading(title,8,'CT',won);
    assert.equal(title.children[1].textContent,text);
  }
});
