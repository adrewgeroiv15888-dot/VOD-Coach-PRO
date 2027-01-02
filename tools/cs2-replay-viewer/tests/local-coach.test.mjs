import test from 'node:test';
import assert from 'node:assert/strict';
import {indexReport} from '../local-import/model.mjs';
import {tacticsView} from '../local-import/tactics.mjs';
import {utilityView} from '../local-import/utility.mjs';
import {flashReview,mountCoach} from '../local-import/coach.mjs';

function review(id,edit=()=>{},skip=()=>false,trade=false,render){
  const kill={Tick:50,By:2,Victim:6,Assist:1,Flash:true,HS:false,Weapon:'Example'};
  const blind={Tick:30,By:1,Target:6,Kind:'blind',Seconds:1};
  const totals={Blinds:1,FlashAssists:1};
  const meta={Rate:64,Players:Array(10).fill({}),Rounds:[{Number:1,Start:1,Live:10,End:100}],
    Weapons:{Events:[kill]},Utility:{Events:[blind],Totals:{1:totals}}};
  if(trade)meta.Weapons.Events.push({...kill,Tick:78,By:7,Victim:2,Assist:0,Flash:false});
  const frames=[];
  for(const tick of (trade?[26,46,54,72,82]:[26,46,54]))for(let slot=1;slot<=10;slot++){
    if(skip(tick,slot))continue;
    const b=Buffer.alloc(20);
    b.writeUInt32LE(tick);b[16]=slot;b[17]=slot<=5?2:3;b[18]=+(slot!==6||tick<50);
    if(trade&&slot===2&&tick>=78)b[18]=0;
    frames.push(b);
  }
  const model=indexReport(meta,Uint8Array.from(Buffer.concat(frames)).buffer);
  model.direct=true;
  const players=meta.Players.map((_,i)=>({id:i+1,played:1,stats:[+(i===1),+(i===5),+(i===0)]}));
  if(trade){players[1].stats[1]=1;players[6].stats[0]=1}
  const ledger=trade?[meta.Weapons.Events.map(e=>({tick:e.Tick,by:e.By,victim:e.Victim,assist:e.Assist}))]:undefined;
  edit({kill,blind,totals,meta,model,players,ledger});
  const views=new Map(players.map(p=>[p.id,utilityView(p,model,meta.Utility)]));
  const tactics=tacticsView(players[id-1],model,meta,players);
  if(render)return render({model,meta,views,tactics,ledger,players});
  return flashReview(id,model,meta,views,tactics,ledger);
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

test('the next trade removes the lead only with a matching replay and rosters around the reply',()=>{
  for(const id of [1,2]){
    const base=review(id)[0];
    assert.deepEqual(review(id,undefined,undefined,true),[{...base,reply:78}]);
    for(const edit of [
      ({ledger})=>ledger.pop(),
      ({ledger})=>ledger[0][1].tick++,
      ({ledger})=>ledger[0][0].assist=4,
      ({ledger})=>ledger[0][1].by=8,
      ({ledger,meta})=>{ledger[0][1].by=6;meta.Weapons.Events[1].By=6}
    ])assert.deepEqual(review(id,edit,undefined,true),[base]);
    for(const at of [72,82])assert.deepEqual(review(id,undefined,(t,p)=>t===at&&p===5,true),[base]);
  }
});

test('the flash card distinguishes the two roles and links the actual loss of the lead',()=>{
  for(const id of [1,2])review(id,undefined,undefined,true,({model,meta,views,tactics,ledger,players})=>{
    const node=tag=>({tag,ownerDocument:{createElement:node},children:[],dataset:{},classList:{add(){}},append(...xs){this.children.push(...xs)}});
    const panel=node('section'),who={value:String(id),ownerDocument:{createElement:node,getElementById:()=>panel}};
    const jumps=[];
    model.rate=meta.Rate;
    mountCoach(model,meta,views,who,(i,t)=>jumps.push([i,t]),{ledger,players},[])(tactics);
    const cards=panel.children.filter(x=>x.tag==='article');
    assert.equal(cards.length,1);
    const parts=cards[0].children;
    assert.match(parts[1].textContent,id===1?/Напарник забрал.*твою флешку/:/Ты забрал.*флешку напарника/);
    assert.equal(parts[2].textContent,'5 в 5 → 5 в 4 → 4 в 4');
    assert.ok(!parts.some(x=>x.className==='advice'));
    const buttons=parts.filter(x=>x.tag==='button');
    assert.deepEqual(buttons.map(x=>x.children[0].textContent),['Р1 · 0:00,313','Р1 · 0:00,625','Р1 · 0:01,063']);
    for(const button of buttons)button.onclick();
    assert.deepEqual(jumps,[[0,30],[0,50],[0,78]]);
  });
});
