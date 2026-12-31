import test from 'node:test';
import assert from 'node:assert/strict';
import {indexReport} from '../local-import/model.mjs';
import {tacticsView} from '../local-import/tactics.mjs';
import {episodeView} from '../local-import/episodes.mjs';

const kill=(Tick,By,Victim)=>({Tick,By,Victim,Assist:0,Weapon:'Example',HS:false,Flash:false});
const losses=[kill(20,6,2),kill(30,6,3),kill(40,7,4),kill(50,8,5)];
function fixture(events,skip=()=>false){
  const meta={Players:Array(10).fill({}),Rate:64,Weapons:{Events:events},
    Rounds:[{Start:1,Live:10,End:200,Number:8,Winner:2}]};
  const frames=[];
  for(const tick of [10,47,53]){
    for(let id=1;id<=10;id++){
      if(skip(tick,id))continue;
      const a=Buffer.alloc(20);
      a.writeUInt32LE(tick);a[16]=id;a[17]=id<=5?2:3;
      a[18]=+!events.some(e=>e.Victim===id&&e.Tick<=tick);
      frames.push(a);
    }
  }
  const model=indexReport(meta,Uint8Array.from(Buffer.concat(frames)).buffer);
  model.direct=true;
  const player={id:1,played:1,stats:[events.filter(e=>e.By===1).length,0,0]};
  const players=meta.Players.map((_,i)=>({id:i+1,played:1,
    stats:[events.filter(e=>e.By===i+1).length,events.filter(e=>e.Victim===i+1).length,0]}));
  players[0]=player;
  return {model,meta,player,players};
}
function groups({model,meta,player,players}){
  return episodeView(player,model,meta.Rate,tacticsView(player,model,meta,players));
}

test('5K preserves both same-tick targets, merges opening and never duplicates the evidence',()=>{
  const events=[kill(11,1,6),kill(15,1,7),kill(15,1,8),kill(16,1,9),kill(20,1,10)];
  const [g]=groups(fixture(events.reverse()));
  assert.equal(g.number,8);
  assert.equal(g.multi.length,5);
  assert.equal(g.opening.length,1);
  assert.deepEqual(g.events.map(e=>e.tick),[11,15,15,16,20]);
  assert.equal(new Set(g.events.map(e=>e.victim)).size,5);
  assert.equal(g.clutch,null);
});

test('a verified 1vX needs complete live samples bracketing simultaneous deaths',()=>{
  const events=[...losses,kill(50,1,6)];
  for(const order of [events,[...events].reverse()]){
    const [g]=groups(fixture(order));
    assert.equal(g.clutch.opponents,4);
    assert.equal(g.clutch.losses[0].tick,50);
    assert.deepEqual(g.events.map(e=>e.victim).sort(),[5,6]);
  }
  for(const t of [10,47,53])assert.deepEqual(groups(fixture(losses,(tick,id)=>tick===t&&id===10)),[]);
  const bad=fixture(losses);
  bad.model.rounds[0].conflicts.add(9);
  assert.deepEqual(groups(bad),[]);
  assert.deepEqual(groups(fixture([...losses,...[6,7,8,9,10].map(id=>kill(50,0,id))])),[]);
});

test('no attribution on a copy, absent channels, repeated victim or incomplete participation',()=>{
  const data=fixture([kill(15,6,1)]);
  data.player.stats=[0,1,0];
  assert.equal(groups(data)[0].opening[0].victim,1);
  data.model.direct=false;
  assert.equal(groups(data),null);
  data.model.direct=true;
  data.player.played=0;
  assert.equal(groups(data),null);
  assert.equal(groups(fixture([kill(15,1,6),kill(19,1,6)])),null);
  assert.equal(groups(fixture([])),null);
});
