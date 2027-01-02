import test from 'node:test';
import assert from 'node:assert/strict';
import {defuseText} from '../local-import/coach.mjs';
import {defuseReview} from '../local-import/defuse-review.mjs';

function fixture(){
  return [1,{direct:true,rate:64,rounds:[{Start:1,Live:5,End:500,Winner:2,conflicts:new Set(),roster:new Map([[1,3],[2,2],[3,2]])}]},
    {Rate:64,DefuseV1:[[100,1,0,400,200,120],[200,1,0,400,200,20]]},
    [[{tick:150,by:1,victim:2},{tick:220,by:3,victim:1}]],
    ['planted','defuse_start','defuse_aborted','defuse_start','defuse_aborted'].map((eventType,i)=>({
      eventType,tick:[20,100,130,200,221][i],by:i?1:2,kit:false
    }))];
}
test('paired deadlines support either sign without interpreting a kit as a fixed duration',()=>{
  const f=fixture();
  assert.deepEqual(defuseReview(...f),{index:0,tap:100,restart:200,loss:220,kit:false,margin:20,previous:100});
  for(const row of f[2].DefuseV1){row[2]=1;row[3]-=40;row[5]-=40}
  f[4][1].kit=f[4][3].kit=true;
  assert.equal(defuseReview(...f).margin,-20);
});
test('no timing claim from a copy, incomplete or conflicting clock, kit, identity, phase, death or plant',()=>{
  for(const mutate of [
    f=>f[0]=2,f=>f[1].direct=false,f=>f[1].rounds[0].conflicts.add(1),
    f=>f[2].Rate=128,f=>delete f[2].DefuseV1,f=>f[2].DefuseV1.pop(),
    f=>f[2].DefuseV1.push(f[2].DefuseV1[0]),f=>f[2].DefuseV1[0][1]=3,
    f=>f[2].DefuseV1[1][5]++,f=>f[2].DefuseV1[1][4]--,
    f=>{for(const row of f[2].DefuseV1){row[3]-=19;row[5]-=19}},
    f=>f[3]=null,f=>f[3][0][1].tick--,f=>f[3][0][0].by=3,
    f=>f[4][0].tick++,f=>f[4][2].by=3,f=>f[4][3].kit=true,f=>delete f[4][1].kit,
    f=>f[4].push(f[4][0]),f=>f[4][4].eventType='defused'
  ]){
    const f=fixture();mutate(f);assert.equal(defuseReview(...f),undefined,String(mutate));
  }
});

test('the decision describes only the second start and keeps the timer comparison conditional',()=>{
  for(const margin of [-20,-2,-1,0,1,2,98,99,100,101,102]){
    const f=fixture();
    for(const row of f[2].DefuseV1){
      row[3]+=margin-20;row[5]+=margin-20;
      row[2]=Number(margin<0);
    }
    f[4][1].kit=f[4][3].kit=margin<0;
    assert.ok(f[2].DefuseV1[0][5]>0); // the uninterrupted first attempt had time
    const review=defuseReview(...f);
    if(Math.abs(margin)<=1){assert.equal(review,undefined);continue}
    const {fact,timing}=defuseText(review);
    assert.match(fact,/Ты прервал дефьюз/);
    assert.ok(fact.includes(margin<0?'с китами':'без китов'));
    assert.doesNotMatch(fact+timing,/отпуст|перв|тик\b|секунд|\d|\?/i);
    if(margin<0)assert.equal(timing,'На второй попытке ты уже не успевал, даже если бы держал дефьюз до конца.');
    else if(margin<99)assert.match(timing,/На такой же выход и новый дефьюз времени уже не хватало/);
    else if(margin<=101)assert.equal(timing,'На второй попытке ты успевал, если держал дефьюз до конца.');
    else assert.match(timing,/По таймеру .*если бы ты вернулся так же быстро/);
  }
});
