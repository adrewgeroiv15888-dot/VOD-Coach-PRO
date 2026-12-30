import test from 'node:test';
import assert from 'node:assert/strict';
import {weaponView} from '../local-import/weapons.mjs';

const player={id:1,played:1,stats:[2,1,1]};
const model={direct:true,rounds:[{Start:100,End:200,Number:1,roster:new Map([[1,3],[2,2],[3,2],[4,3],[5,2],[6,2]])}]};
const event={By:1,Victim:2,Tick:111,Weapon:'Example',Assist:0,Flash:false,HS:true};
const report={Events:[
  {...event,Tick:90},{...event},{...event,Victim:3,HS:false},
  {...event,Tick:125,By:4,Victim:5,Assist:1,Flash:true,Weapon:'Teammate'},
  {...event,Tick:155,By:6,Victim:1,Weapon:'Opponent'}
],Shots:{1:{Example:1,Other:4},2:{Enemy:9}}};

test('distinct same-tick kills, incoming deaths and flash assists have separate attribution',()=>{
  const {groups,items}=weaponView(player,model,report);
  assert.deepEqual(groups,[
    {weapon:'Example',shots:1,kills:2,hs:1,deaths:0},
    {weapon:'Opponent',shots:'—',kills:0,hs:0,deaths:1},
    {weapon:'Other',shots:4,kills:0,hs:0,deaths:0}
  ]);
  assert.deepEqual(items.map(e=>e.tick),[111,111,125,155]);
  assert.deepEqual(items.map(e=>e.other),[2,3,5,6]);
  assert.equal(items[2].kind,'Флеш-ассист');
  assert.equal(items[2].weapon,'');
  assert.equal(groups.some(g=>'accuracy' in g),false);
});

test('no reconstruction from copies, invalid evidence, missing weapons or other players',()=>{
  assert.equal(weaponView(player,{...model,direct:false},report),null);
  assert.equal(weaponView({...player,played:null},model,report),null);
  for(const source of [null,{}, {Events:[event,event]}, {Events:report.Events.slice(2)},
    {Events:[...report.Events,{...event,HS:null}]}])assert.equal(weaponView(player,model,source),null);
  const source=structuredClone(report);
  source.Events[1].Weapon='';
  source.Events[3].Flash=false;
  source.Shots=null;
  const view=weaponView(player,model,source);
  assert.equal(view.items[0].weapon,'—');
  assert.equal(view.items[2].kind,'Ассист');
  assert.ok(view.groups.every(g=>g.shots==='—'));
});
