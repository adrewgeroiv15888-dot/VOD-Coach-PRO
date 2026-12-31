import test from 'node:test';
import assert from 'node:assert/strict';
import {indexReport} from '../local-import/model.mjs';
import {overview} from '../local-import/overview.mjs';

function match(rounds){
  const frames=[];
  const Rounds=rounds.map(({teams,winner,number},i)=>{
    const Start=i*100,Live=Start+10;
    for(const [id,side,offset=0] of teams){
      const f=Buffer.alloc(20);
      f.writeUInt32LE(Live+offset);f[16]=id;f[17]=side;f[18]=1;
      frames.push(f);
    }
    return {Start,Live,End:Start+99,Number:number??i+1,Winner:winner};
  });
  const meta={Players:Array.from({length:4},()=>({})),Rounds,Rate:64};
  return overview(meta,indexReport(meta,Uint8Array.from(Buffer.concat(frames)).buffer));
}
const first={teams:[[1,3],[2,2]],winner:3};
const sides=m=>m.players.map(p=>p.side);

test('multiple switches keep the original teams, even for a substitute in overtime',()=>{
  const m=match(Array.from({length:30},(_,i)=>{
    const ctStartSide=i<12||i>=27?3:2;
    return {teams:[[1,ctStartSide],[i<24?2:3,5-ctStartSide]],winner:i%2===0||i===29?ctStartSide:5-ctStartSide};
  }));
  assert.equal(m.score,'16 : 14');
  assert.deepEqual(sides(m),[3,2,2,undefined]);
  assert.equal(m.rounds[12].winner,'T');
  assert.equal(m.rounds[29].winner,'CT');
});

test('conflicting live samples or incompatible team switches cannot establish a score',()=>{
  for(const rounds of [
    [{...first,teams:[...first.teams,[1,2,1]]}],
    [first,{winner:2,teams:[[1,2],[2,2],[3,3]]}],
  ]){
    const m=match(rounds);
    assert.equal(m.score,'—');
    assert.match(m.scoreReason,/сторон/);
    assert.ok(sides(m).every(s=>s===undefined));
    assert.equal(m.rounds[0].winner,'CT');
  }
  assert.equal(match([{...first,teams:[[1,2,-1],...first.teams]}]).score,'1 : 0');
});

test('unlinked rosters and missing rounds do not supply new starting groups',()=>{
  for(const next of [
    {winner:3,teams:[[3,3],[4,2]]},
    {winner:3,teams:[[1,3],[3,3]]},
    {winner:3,number:3,teams:[[1,3],[3,2]]},
  ]){
    const m=match([first,next]);
    assert.equal(m.score,'—');
    assert.ok(m.scoreReason);
    assert.deepEqual(sides(m),[3,2,undefined,undefined]);
  }
  const m=match([{...first,number:7}]);
  assert.equal(m.score,'—');
  assert.ok(sides(m).every(s=>s===undefined));
});

test('an unknown winner blocks totals without erasing roster evidence',()=>{
  for(const winner of [0,undefined,4]){
    const partial={...first,winner};
    for(const rounds of [[first,partial],[partial,first]]){
      const m=match(rounds);
      assert.equal(m.score,'—');
      assert.match(m.scoreReason,/Победитель/);
      assert.equal(m.rounds[rounds.indexOf(partial)].winner,'—');
      assert.deepEqual(sides(m).slice(0,2),[3,2]);
    }
  }
});
