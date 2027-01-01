import test from 'node:test';
import assert from 'node:assert/strict';
import {exercise,goalStatus} from '../local-import/training.mjs';
import {completeDeaths} from '../local-import/tactics.mjs';

const p={id:1,played:3,contributed:2,stats:[2,1,0,'48.0','66.7%']};
const view={sides:[{trades:0},{trades:1}]};
const frag=(tick,weapon,by=1,victim=2)=>({tick,weapon,by,victim});

test('goal compares an explicit integer threshold against one complete match',()=>{
  for(const [metric,value] of [['contributed',2],['kills',2],['assists',0],['trades',1]]){
    assert.match(goalStatus(p,3,view,metric,String(value+1)),/Ниже/);
    if(value)assert.match(goalStatus(p,3,view,metric,String(value)),/достигнут/);
  }
  for(const bad of ['','-1','0','1.5','1e2','4']){
    assert.match(goalStatus(p,3,view,'contributed',bad),/Введите/);
  }
  assert.match(goalStatus({...p,played:1},3,view,'kills','1'),/недоступен/);
  assert.match(goalStatus({...p,stats:[2,1,'—','—','—']},3,view,'contributed','1'),/недоступен/);
  assert.match(goalStatus(p,3,null,'trades','1'),/недоступен/);
  assert.match(goalStatus(p,3,null,'kills','1'),/достигнут/);
});

test('drill depends on last personal enemy kill, never the killer or a teammate loss',()=>{
  const loss=frag(15,'AWP',1,3);
  const death=frag(25,'AWP',2,1);
  const g={events:[death],multi:[]};
  assert.match(exercise(g,1)[0],/Первая дуэль/);
  assert.match(exercise({...g,events:[loss,death],clutch:{opponents:2,losses:[loss]}},1)[0],/1v2/);
  const events=[frag(10,'AWP'),frag(20,'AK-47',1,4),death];
  const drill=exercise({events,multi:events.slice(0,2)},1);
  assert.match(drill[0],/Винтовка/);
  assert.doesNotMatch(drill[2],/Тик|20/);
  assert.match(drill[2],/двух целей/);
});

test('same-tick mixed weapons stay situational regardless of order',()=>{
  const multi=[frag(20,'AWP'),frag(20,'M4A1',1,3)];
  for(const events of [multi,[...multi].reverse()])assert.match(exercise({events,multi},1)[0],/2K/);
  const events=[frag(20,'AWP'),frag(20,'weapon_awp',1,3)];
  assert.match(exercise({events,multi:events},1)[0],/AWP/);
});

test('incomplete third-party deaths and reopened copies cannot ground drills or trades',()=>{
  const players=[p,{id:2,stats:[1,1]}];
  const meta={Weapons:{Events:[{Victim:1},{Victim:2}]}};
  assert.equal(completeDeaths(players,{direct:true},meta),true);
  assert.equal(completeDeaths(players,{direct:false},meta),false);
  meta.Weapons.Events.pop();
  assert.equal(completeDeaths(players,{direct:true},meta),false);
});
