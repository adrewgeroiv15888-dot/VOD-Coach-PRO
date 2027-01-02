// Synthetic client ↔ injected Python mock, via pipes only.
import assert from 'node:assert/strict';
import {createInterface} from 'node:readline';
import {review} from '../cs2-replay-viewer/tests/flash-fixture.mjs';
import {checkedLedger} from '../cs2-replay-viewer/local-import/sources.mjs';
import {coachProbe} from './client.mjs';

function fixture(player=1,trade=true){
  return review(player,undefined,undefined,trade,({model,meta,views,players})=>{
    meta.Players[0].Name='NOT_FOR_WIRE';
    model.rounds[0].Winner=2;
    const events=meta.Weapons.Events;
    meta.Sources={Counts:[events.length]};
    const kills=events.map(e=>({tick:e.Tick,by:e.By,victim:e.Victim,assist:e.Assist}));
    const ledger=checkedLedger(meta,model,players,kills);
    assert.ok(ledger);
    return {revision:'PRIVATE_REV',player,model,meta,views,data:{players,ledger}};
  });
}
let view=fixture(),time=0;
const probe=coachProbe(()=>view,()=>time);
const preview=()=>probe.preview(),start=()=>preview().confirm(true);
for(const value of [false,'true',1,undefined]){
  const ticket=preview();
  assert.equal(ticket.confirm(value),undefined);
  assert.equal(ticket.confirm(true),undefined);
}
const ticket=preview();
assert.equal(ticket.preview,'[{"role":"thrower","result":"traded"}]');
const pending=ticket.confirm(true);
assert.equal(preview(),undefined);
assert.equal(ticket.confirm(true),undefined);
const request=JSON.parse(pending.body);
assert.deepEqual(request,{v:1,id:request.id,allow:true,events:[{role:'thrower',result:'traded'}]});
const input=createInterface({input:process.stdin});
console.log(pending.body);
let received=false;
for await(const line of input){
  received=true;
  const picked=pending.receive(line);
  assert.deepEqual(picked,{topic:'trade',card:{index:0,start:30,tick:50,us:5,them:4,thrower:true,reply:78}});
  assert.equal(pending.receive(line),undefined);
  break;
}
assert.ok(received);
for(const change of [
  ()=>probe.cancel(),()=>view.player=2,()=>view.revision='replaced',
  ()=>{view=fixture(2);view=fixture()},()=>time+=15000,()=>view.model.direct=false,
  ()=>view.meta.Weapons.Events[0].Tick++
]){
  view=fixture();
  const p=start();
  change();
  assert.equal(p.receive(JSON.stringify({v:1,id:JSON.parse(p.body).id,ref:0,topic:'trade'})),undefined);
}
view=fixture(2,false);
assert.equal(preview().preview,'[{"role":"fragger","result":"lead"}]');
for(const patch of [{id:'stale'},{text:'echo'},{ref:1},{topic:'trade'},{topic:'fake'}]){
  const p=start();
  assert.equal(p.receive(JSON.stringify({v:1,id:JSON.parse(p.body).id,ref:0,topic:'utility',...patch})),undefined);
}
const p=start();
assert.equal(p.receive(JSON.stringify({v:1,id:JSON.parse(p.body).id,ref:0,topic:'utility'})).card.thrower,false);
view.model.direct=false;
assert.equal(preview(),undefined);
console.log('OK');
