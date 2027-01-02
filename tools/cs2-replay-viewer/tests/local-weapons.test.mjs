import test from 'node:test';
import assert from 'node:assert/strict';
import {weaponView,awpReview} from '../local-import/weapons.mjs';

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

const hurt={Weapon:'Example',Target:2,Tick:110,HP:12};
const damage={Total:30,Events:[hurt,{...hurt,HP:10},{...hurt,Target:3,HP:8}]};
const withDamage=h=>({...report,Damage:{1:h,2:damage}});

test('multiple pellets and targets on one tick are HP events, never shot accuracy',()=>{
  const v=weaponView(player,model,withDamage(damage));
  assert.equal(v.groups[0].shots,1);
  assert.equal(v.groups[0].hp,30);
  assert.equal(v.groups[0].hurts,3);
  assert.equal(v.groups[1].hp,0);
  assert.deepEqual(v.items.slice(0,3).map(e=>[e.tick,e.other,e.hp]),[[110,2,12],[110,2,10],[110,3,8]]);
  assert.equal(v.items.length,7);
  assert.ok(!v.groups.some(g=>'accuracy' in g));
  const only=weaponView(player,model,withDamage({Total:12,Events:[{...hurt,Weapon:'Fire'}]}));
  assert.equal(only.groups.find(g=>g.weapon==='Fire').shots,'—');
  assert.equal(weaponView(player,{...model,direct:false},withDamage(damage)),null);
});

test('invalid or incomplete HP detail does not remove kill evidence or manufacture zeroes',()=>{
  for(const h of [undefined,{Total:30,Events:[hurt]},...[{Target:4},{Target:1},{Target:12},{Tick:90},{HP:0},{Weapon:''}]
    .map(change=>({Total:12,Events:[{...hurt,...change}]}))]){
    const v=weaponView(player,model,withDamage(h));
    assert.equal(v.damage,null);
    assert.equal(v.items.length,4);
    assert.equal(v.groups[0].hp,undefined);
  }
});

test('AWP chronology requires separate recorded shots, matching live damage and the same killer and victim',()=>{
  function review(edit=()=>{}){
    const m={direct:true,rate:64,rounds:[{Start:1,Live:10,End:500}]};
    const w={Shots:{1:{AWP:3}},AwpTimes:{1:[20,100,180]},Events:[{Tick:180,Weapon:'AWP',By:1,Victim:2}]};
    const kills=[{by:1,victim:2,tick:180}],items=[{index:0,tick:180,other:2,weapon:'AWP'}];
    edit(m,w,kills,items);
    return awpReview(1,m,w,[kills],{items});
  }
  assert.deepEqual(review()[0].series.map(e=>[e.tick,e.frags.length]),[[20,0],[100,0],[180,1]]);
  for(const edit of [
    m=>m.direct=false,m=>m.rounds[0].Live=0,m=>m.rounds[0].Live=120,
    (_,w)=>delete w.AwpTimes,(_,w)=>w.Shots[1].AWP++,
    (_,w)=>w.AwpTimes[1][1]=20,(_,w)=>w.Events[0].Weapon='P250',
    (_,w,k)=>k[0].by=3,(_,w,k)=>k[0].tick++,(_,w,k)=>k.push({tick:99,victim:1,by:3}),
    (_,w,k,d)=>d[0].other=3,(_,w,k,d)=>d[0].tick++,(_,w,k,d)=>d.length=0
  ])assert.deepEqual(review(edit),[],String(edit));
});
