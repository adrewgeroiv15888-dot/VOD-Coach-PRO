import test from 'node:test';
import assert from 'node:assert/strict';
import {indexReport} from '../local-import/model.mjs';
import {overview} from '../local-import/overview.mjs';
import {tacticsView} from '../local-import/tactics.mjs';
import {openingReview} from '../local-import/opening-review.mjs';

function match(edit=()=>{}){
  const Rounds=[],Players=[],Facts={},Damage={},Events=[],kills=[],bombs=[],frames=[],pose=[];
  for(let id=1;id<=10;id++){
    Players.push({Available:true,Played:3,K:0,D:0,A:0,Contributed:0});
    Facts[id]={Side:Array(3).fill(id<=5?2:3),HP:[0,0]};
    Damage[id]={Total:0,Events:[]};
  }
  const hit=(by,Target,Tick,HP)=>Damage[by].Events.push({Target,Tick,HP,Weapon:'AK-47'});
  const kill=(by,victim,tick,hp=100)=>{
    Events.push({Tick:tick,By:by,Victim:victim,Assist:0,HS:false,Flash:false,Weapon:'AK-47'});
    kills.push({by,victim,tick,assist:0});
    Players[by-1].K++;Players[victim-1].D++;hit(by,victim,tick,hp);
  };
  for(let i=0;i<3;i++){
    const base=i*600;
    Rounds.push({Number:i+1,Start:base,Live:base+10,End:base+550,Winner:3});
    kill(6,1,base+100);
    if(i===2)kill(2,6,base+150);
    kill(7,3,base+500);
    for(const t of [96,104,154,440])for(let id=1;id<=10;id++){
      const b=Buffer.alloc(20);b.writeUInt32LE(base+t);
      b[16]=id;b[17]=id<=5?2:3;b[18]=+(t<100||id!==1&&!(id===6&&i===2&&t>=150));
      frames.push(b);pose.push(0,0,0,0,0,b[18]*400,0,0);
    }
  }
  const meta={Players,Rate:64,Rounds,Facts,Sources:{Counts:[2,2,3]},Weapons:{Events,Damage}};
  edit({meta,kills,bombs,frames,pose,hit,Damage,Events});
  for(const [key,h] of Object.entries(Damage)){
    h.Total=h.Events.reduce((n,d)=>n+d.HP,0);
    if(Facts[key].HP)Facts[key].HP[key<=5?0:1]=h.Total;
    Players[key-1].ADR=h.Total/3;
  }
  const model=indexReport(meta,Uint8Array.from(Buffer.concat(frames)).buffer,new Float32Array(pose));
  model.direct=true;model.pose=true;
  const data=overview(meta,model,kills);
  const view=tacticsView(data.players[0],model,meta,data.players);
  return openingReview(1,model,meta,data,view,bombs);
}

test('two lost openings on one side and the same opponent traded in a separate round',()=>{
  const result=match();
  assert.deepEqual(result.gaps,[{index:0,tick:100},{index:1,tick:700}]);
  assert.deepEqual(result.trades,[{index:2,tick:1300,reply:1350,support:undefined}]);
  const shared=match(({hit,Damage,pose})=>{
    hit(1,6,1280,25);hit(2,6,1290,25);Damage[2].Events[0].HP=50;
    for(const frame of [80,90])pose[(frame+5)*8+5]=200;
  });
  assert.equal(shared.trades[0].support,1290);
});

test('no priority for an isolated loss, uncertain origins, help without a kill or a late reply',()=>{
  for(const edit of [
    ({meta})=>delete meta.Sources,({meta})=>delete meta.Facts[4].HP,
    ({meta})=>meta.Rounds[1].Live=0,({kills})=>kills[0].tick++,
    ({meta})=>meta.Players[4].Played--,({Events})=>Events[0].Weapon='HE Grenade',
    ({bombs})=>bombs.push({tick:90,eventType:'planted'}),
    ({frames})=>frames[0][17]=3,({frames})=>frames[31][18]=0,
    ({pose})=>pose[35*8+5]=0,({Damage})=>Damage[6].Events[0].HP--,
    ({hit})=>hit(2,6,200,10),({hit})=>hit(2,6,70,10),
    ({kills,Events,Damage})=>{kills[5].tick=Events[5].Tick=Damage[2].Events[0].Tick=1640},
    ({kills,Events,Damage})=>{kills[5].tick=Events[5].Tick=Damage[2].Events[0].Tick=1300}
  ])assert.equal(match(edit),undefined,String(edit));
});
