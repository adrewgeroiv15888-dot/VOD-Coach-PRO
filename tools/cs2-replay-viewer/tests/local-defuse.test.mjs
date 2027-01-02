import test from 'node:test';
import assert from 'node:assert/strict';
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
