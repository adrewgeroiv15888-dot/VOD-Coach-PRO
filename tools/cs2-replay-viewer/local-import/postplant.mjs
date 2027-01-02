import {anchorLabel,liveBoundary} from './timeline.mjs';

// Keep the first return to parity per round. The checked ledger stops at
// the outcome, whereas the replay's frame window may include a tail.
function review(r,kills,bombs,span,confirm){
  const live=liveBoundary(r);
  if(live===null||r.outcomeConflict||![2,3].includes(r.Winner)||r.conflicts.size||
     r.roster.size!==10||[2,3].some(side=>[...r.roster.values()].filter(s=>s===side).length!==5))return;
  if(!Array.isArray(kills)||kills.some((e,i)=>!Number.isSafeInteger(e?.tick)||
    e.tick===kills[i-1]?.tick||e.tick<kills[i-1]?.tick))return;
  const events=bombs.filter(b=>r.Start<=b.tick&&b.tick<=r.End);
  const plants=events.filter(b=>b.eventType==='planted');
  if(plants.length!==1||plants[0].tick<=live)return;
  const plant=plants[0].tick;
  let end;
  for(const [i,b] of events.entries()){
    if(end||b.tick<live||b.tick<=events[i-1]?.tick)return;
    if(b.tick<plant&&!['plant_begin','plant_aborted'].includes(b.eventType))return;
    if(b.tick>plant&&!['defuse_start','defuse_aborted','defused','exploded'].includes(b.eventType))return;
    if(['defused','exploded'].includes(b.eventType)){
      if((b.eventType==='defused')!==(r.Winner===3))return;
      end=b;
    }
  }
  const alive=new Set(r.roster.keys());
  const count=side=>[...alive].filter(id=>r.roster.get(id)===side).length;
  let previous=live-1,card,initial;
  // Bracket each displayed change with complete samples, never crossing
  // another death. Exclude ties instead of inferring order within a frame.
  const until=end?.tick??r.End;
  const changes=[...kills,{tick:plant}].sort((a,b)=>a.tick-b.tick);
  for(const [i,e] of changes.entries()){
    const t=e.tick,next=changes[i+1]?.tick??until;
    if(t<=previous||t>=until||t===plant&&e.victim!==undefined)return;
    if(t>=plant&&!card&&!confirm(r,Math.max(previous+1,t-span),t-1,alive))return;
    if(t===plant){
      const ct=count(3),ts=count(2);
      if(!ct||!ts||ct===ts)return;
      initial={ct,ts};
    }else{
      if(!alive.has(e.by)||!alive.has(e.victim)||r.roster.get(e.by)===r.roster.get(e.victim))return;
      alive.delete(e.victim);
    }
    if(t>=plant&&!card){
      if(!confirm(r,t+1,Math.min(next-1,t+span),alive))return;
      if(count(3)===count(2))card={plant,initial,equal:count(3),event:e,end};
    }
    previous=t;
  }
  if(!end&&(r.Winner!==2||count(3)!==0))return;
  if(r.Winner===3&&!count(3))return;
  return card;
}

export function postplants(model,ledger,bombs){
  const cards=[];
  if(!model.direct||model.scoreReason||!model.confirmsAlive||!ledger||ledger.length!==model.rounds.length||
     !Array.isArray(bombs)||bombs.length>8192||bombs.some(b=>!Number.isSafeInteger(b?.tick)||b.tick<=0)||
     !Number.isSafeInteger(model.rate)||model.rate<4)return cards;
  for(const [index,r] of model.rounds.entries()){
    const card=review(r,ledger[index],bombs,Math.floor(model.rate/4),model.confirmsAlive);
    if(card)cards.push({...card,index});
  }
  return cards;
}

export function paintPostplants(panel,model,cards,id,jump){
  panel.replaceChildren();
  panel.hidden=!cards.length;
  const add=(parent,tag,text)=>{
    const node=panel.ownerDocument.createElement(tag);
    node.textContent=text;parent.append(node);return node;
  };
  if(cards.length)add(panel,'strong','После установки C4 · потеря большинства');
  for(const {index,plant,initial,equal,event,end} of cards.slice(0,3)){
    const r=model.rounds[index],side=r.roster.get(id),ct=side===3;
    const us=ct?initial.ct:initial.ts,them=ct?initial.ts:initial.ct;
    const node=add(panel,'article','');
    add(node,'b','Раунд '+r.Number+' · '+(ct?'CT':'T')+' · '+(side===r.Winner?'Победа':'Поражение'));
    add(node,'p','При установке у вашей команды '+us+' в '+them+'. '+
      (us>them?'Соперники сравняли составы':'Ваша команда сравняла составы')+' — '+equal+' в '+equal+'.');
    function link(tick,title){
      const button=add(node,'button','');
      button.textContent=anchorLabel(button,model,index,tick,jump)+' · '+title;
    }
    link(plant,'Установка');
    link(event.tick,'№'+event.by+' убил №'+event.victim);
    if(end)link(end.tick,end.eventType==='defused'?'C4 обезврежена':'Взрыв C4');
  }
}
