import test from 'node:test';
import assert from 'node:assert/strict';
import {utilityView,teamUtility,utilityTypes} from '../local-import/utility.mjs';

const player={id:1,played:2};
const model={direct:true,rounds:[{Start:10,End:50,roster:new Map([[1,2],[2,3],[3,2]])},
  {Start:51,End:90,roster:new Map([[1,3],[2,2],[3,3]])}]};
const totals={Throws:1,Damage:8,Blinds:1,FlashAssists:0};
const source={Totals:{1:totals},Events:[
  {Tick:11,By:1,Kind:'smoke',XYZ:[11,22,33]},
  {Tick:25,By:3,Kind:'flashbang'},
  {Tick:30,By:1,Target:2,Kind:'HE Grenade',HP:8},
  {Tick:30,By:1,Target:3,Kind:'HE Grenade',HP:2},
  {Tick:55,By:1,Target:2,Kind:'blind',Seconds:1.5},
  {Tick:55,By:1,Target:1,Kind:'blind',Seconds:1},
]};
test('personal utility keeps same-tick targets and excludes team/self impact across sides',()=>{
  const v=utilityView(player,model,source);
  assert.deepEqual(v.metrics,[1,8,1,0]);
  assert.deepEqual(v.groups,[['Дым',1]]);
  assert.deepEqual(v.items.map(e=>[e.index,e.tick]),[[0,11],[0,30],[0,30],[1,55],[1,55]]);
  assert.equal(v.items[0].text,"Бросок · Дым");
  assert.match(v.items[2].text,/Союзник/);
  assert.match(v.items[3].text,/Противник.*1.50/);
  assert.match(v.items[4].text,/Сам/);
});
test('no private recovery, unsupported events, out-of-round or conflicting throwers',()=>{
  assert.equal(utilityView(player,{...model,direct:false},source),null);
  assert.equal(utilityView({id:3,played:1},model,source),null);
  for(const Events of [[],Array(4097).fill(source.Events[0]),[{Tick:22,By:1,Kind:'detonate'}],
    [{Tick:1,By:1,Kind:'smoke'}],[{Tick:20,By:1,Kind:'blind',Seconds:Infinity}]]){
    assert.equal(utilityView(player,model,{...source,Events}),null);
  }
  assert.equal(utilityView(player,{...model,rounds:[{...model.rounds[0],conflicts:new Set([1])}]},source),null);
});
test('unknown team, unmeasured damage or counters that disagree remain unavailable',()=>{
  const Events=structuredClone(source.Events);
  delete Events[2].HP;
  Events[4].Target=99;
  const v=utilityView(player,model,{Events,Totals:{1:{...totals,Throws:2}}});
  assert.deepEqual(v.metrics,['—','—','—',0]);
  assert.deepEqual(v.groups,[]);
  assert.match(v.items[1].text,/— HP/);
  assert.match(v.items[3].text,/неизвестна/);
});
test('team totals include selected player, no rivals or ambiguous roster',()=>{
  const players=[{...player,side:2},{id:2,side:3,played:2},{id:3,side:2,played:2}];
  const views=new Map([[1,{metrics:[1,8,1,0]}],[2,{metrics:[9,99,99,9]}],[3,{metrics:[1,0,0,0]}]]);
  const match={...model,score:'1 : 1'};
  assert.deepEqual(teamUtility(players[0],players,match,views),[2,8,1,0]);
  assert.equal(teamUtility(players[0],players,model,views),null);
  views.delete(3);
  assert.deepEqual(teamUtility(players[0],players,match,views),['—','—','—','—']);
});

test('type breakdown sorts by time, separates throw and impact, preserves ties and zero',()=>{
  const view=utilityView(player,model,{...source,Events:[...source.Events].reverse()});
  assert.deepEqual(view.items.map(e=>e.tick),[11,30,30,55,55]);
  assert.deepEqual(utilityTypes(view).map(r=>[r.type,r.n,r.effect]),[
    ['smoke',1,''],['hegrenade',0,'8 HP'],['flashbang',0,'Ослепления · 1']
  ]);
  const incomplete=structuredClone(source);
  incomplete.Totals[1].Throws++;
  delete incomplete.Events[2].HP;
  const types=utilityTypes(utilityView(player,model,incomplete));
  assert.deepEqual(types.map(r=>[r.n,r.effect]),[['—',''],['—','— HP'],['—','Ослепления · 1']]);
  assert.equal(utilityTypes(utilityView(player,model,{...source,Events:source.Events.filter(e=>e.Kind!=='blind'),
    Totals:{1:{...totals,Blinds:0}}})).length,2);
});
