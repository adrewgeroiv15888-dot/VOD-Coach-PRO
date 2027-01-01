import test from 'node:test';
import assert from 'node:assert/strict';
import {indexReport} from '../local-import/model.mjs';
import {tacticsView} from '../local-import/tactics.mjs';
import {utilityView} from '../local-import/utility.mjs';
import {flashReview} from '../local-import/coach.mjs';

function review(id,edit=()=>{},skip=()=>false){
  const kill={Tick:50,By:2,Victim:6,Assist:1,Flash:true,HS:false,Weapon:'Example'};
  const blind={Tick:30,By:1,Target:6,Kind:'blind',Seconds:1};
  const totals={Blinds:1,FlashAssists:1};
  const meta={Rate:64,Players:Array(10).fill({}),Rounds:[{Number:1,Start:1,Live:10,End:100}],
    Weapons:{Events:[kill]},Utility:{Events:[blind],Totals:{1:totals}}};
  const frames=[];
  for(const tick of [26,46,54])for(let slot=1;slot<=10;slot++){
    if(skip(tick,slot))continue;
    const b=Buffer.alloc(20);
    b.writeUInt32LE(tick);b[16]=slot;b[17]=slot<=5?2:3;b[18]=+(slot!==6||tick<50);
    frames.push(b);
  }
  const model=indexReport(meta,Uint8Array.from(Buffer.concat(frames)).buffer);
  model.direct=true;
  const players=meta.Players.map((_,i)=>({id:i+1,played:1,stats:[+(i===1),+(i===5),+(i===0)]}));
  edit({kill,blind,totals,meta,model,players});
  const views=new Map(players.map(p=>[p.id,utilityView(p,model,meta.Utility)]));
  return flashReview(id,model,meta,views,tacticsView(players[id-1],model,meta,players));
}

test('flash assist and live effect identify both roles and exact 2D moments',()=>{
  const card={index:0,start:30,tick:50,us:5,them:4};
  assert.deepEqual(review(1),[{...card,thrower:true}]);
  assert.deepEqual(review(2),[{...card,thrower:false}]);
  assert.deepEqual(review(3),[]);
  assert.deepEqual(review(6),[]);
});
test('no advice for missing, expired, conflicting or ambiguous evidence',()=>{
  for(const edit of [
    ({kill})=>kill.Flash=false,({kill})=>kill.Assist=3,({blind})=>blind.By=3,
    ({blind})=>blind.Target=7,({blind})=>blind.Seconds=20/64,({blind})=>blind.Tick=50,
    ({meta,blind})=>meta.Utility.Events.push({...blind,By:3}),
    ({meta})=>delete meta.Utility,({totals})=>totals.Blinds=0,({totals})=>totals.FlashAssists=2,
    ({model})=>model.direct=false,({model})=>model.rounds[0].Live=0,
    ({model})=>model.rounds[0].conflicts.add(1),({players})=>players[5].stats[1]=0,
    ({kill,meta,players})=>{meta.Weapons.Events.push({...kill,Tick:35,By:3,Victim:7,Assist:0,Flash:false});players[6].stats[1]=1}
  ])assert.deepEqual(review(2,edit),[],String(edit));
  for(const at of [26,46,54])assert.deepEqual(review(1,undefined,(tick,id)=>tick===at&&id===4),[]);
});
