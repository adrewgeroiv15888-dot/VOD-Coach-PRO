// Local contract probe only. No transport, storage, fetch or credentials.
import {flashReview} from '../cs2-replay-viewer/local-import/coach.mjs';
import {tacticsView} from '../cs2-replay-viewer/local-import/tactics.mjs';

function candidates({model,meta,player,data,views}){
  const selected=data.players.find(p=>p.id===player);
  if(!model.direct||!selected||!data.ledger)return [];
  const tactics=tacticsView(selected,model,meta,data.players);
  return flashReview(player,model,meta,views,tactics,data.ledger);
}

function project(card){
  return {role:card.thrower?'thrower':'fragger',result:card.reply?'traded':card.us===card.them?'equal':'lead'};
}

// Enumerate the actual v1 response space. Different topics may share a card.
export function choices(events){
  return events.flatMap(({result},ref)=>result==='traded'
    ?[{ref,topic:'utility'},{ref,topic:'trade'}]:[{ref,topic:'utility'}]);
}

// Replace the local selection object on every report/player change, including A→B→A.
export function coachProbe(current,now=()=>performance.now()){
  let active;
  const cancel=()=>{active=undefined};
  return {cancel,
    preview(){
      if(active?.waiting&&active.view===current()&&now()<active.until)return;
      cancel();
      const view=current();
      if(!view?.revision)return;
      const cards=candidates(view);
      if(!cards.length)return;
      const events=cards.map(project),options=choices(events);
      const {revision,player,model}=view;
      const same=()=>current()===view&&view.model===model&&view.revision===revision&&view.player===player&&
        JSON.stringify(candidates(view))===JSON.stringify(cards);
      const ticket={};
      active=ticket;
      if(options.length===1)return {
        reason:'Здесь один эпизод и одна тема — игра под флешку. Бесплатный разбор уже содержит эту карточку. Запрос не нужен.',
        confirm(){return undefined},
        local(){
          if(active!==ticket)return;
          cancel();
          if(same())return {topic:options[0].topic,card:cards[0]};
        }
      };
      return {
        preview:JSON.stringify(events),
        confirm(consent){
          if(active!==ticket)return;
          cancel();
          if(consent!==true||!same())return;
          const id=crypto.randomUUID(),until=now()+15000;
          const pending={waiting:true,view,until};
          active=pending;
          return {
            body:JSON.stringify({v:1,id,allow:true,events}),
            receive(raw){
              if(active!==pending)return;
              cancel();
              if(now()>=until||!same()||typeof raw!=='string'||raw.length>192)return;
              let reply;
              try{reply=JSON.parse(raw)}catch{return}
              const {ref,topic}=reply??{};
              if(!options.some(o=>o.ref===ref&&o.topic===topic)||
                 raw!==JSON.stringify({v:1,id,ref,topic}))return;
              // Never accept a timestamp, label, URL or player from the server.
              return {topic,card:cards[ref]};
            }
          };
        }
      };
    }
  };
}
