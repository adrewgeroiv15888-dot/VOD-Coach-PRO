import test from 'node:test';
import assert from 'node:assert/strict';
import {roundEvidence} from '../local-import/player-stats.mjs';

function fixture(){
  const p={Available:true,Played:2,Contributed:1,ADR:20,
    Sides:[{Played:1,Contributed:0,HP:0},{Played:1,Contributed:1,HP:40}]};
  const f={Side:[3,2],HP:[0,40],KAST:[true,false]};
  const e={Tick:10,Target:2,HP:40};
  const meta={Players:[p,{}],Facts:{1:f},Weapons:{Damage:{1:{Total:40,Events:[e]}}}};
  const rounds=f.Side.map((s,i)=>({Number:i+1,Winner:s,Start:i*30,Live:i*30+5,End:i*30+25,
    roster:new Map([[1,s],[2,5-s]]),conflicts:new Set()}));
  const model={direct:true,rounds};
  return {p,f,e,meta,rounds,model,read:()=>roundEvidence(meta,model,1)};
}

test('round HP and scoring credit fail independently, including real zero and false',()=>{
  const {read,p,f,meta}=fixture();
  assert.deepEqual(read(),{hp:[40,0],kast:[true,false]});
  f.KAST.reverse();
  assert.deepEqual(read(),{hp:[40,0]});
  delete p.Sides;
  delete f.KAST;
  assert.deepEqual(read(),{hp:[40,0]});
  delete meta.Facts;
  assert.equal(read(),undefined);
  for(const mutate of [x=>x.e.Tick=2,x=>x.e.Tick=26,x=>x.e.Target=1,x=>x.e.HP++,
    x=>x.p.ADR++,x=>x.f.HP.reverse(),x=>x.rounds[0].conflicts.add(2),x=>delete x.meta.Weapons]){
    const x=fixture();mutate(x);
    assert.deepEqual(x.read(),{kast:[true,false]});
  }
});

test('no reconstruction on copies, missing participation, boundaries or mixed sides',()=>{
  for(const mutate of [x=>x.model.direct=false,x=>x.p.Played--,x=>x.rounds[0].Live=0,
    x=>x.rounds[0].conflicts.add(1),x=>x.f.Side.reverse(),x=>x.rounds[1].Winner=0]){
    const x=fixture();mutate(x);
    assert.equal(x.read(),undefined);
  }
});
