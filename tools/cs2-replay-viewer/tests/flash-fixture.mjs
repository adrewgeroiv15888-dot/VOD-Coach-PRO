import {indexReport} from '../local-import/model.mjs';
import {tacticsView} from '../local-import/tactics.mjs';
import {utilityView} from '../local-import/utility.mjs';
import {flashReview} from '../local-import/coach.mjs';

export function review(id,edit=()=>{},skip=()=>false,trade=false,render){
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
