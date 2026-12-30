import {tacticsView} from './tactics.mjs';

const labels=['Раунды','K / D / A','ADR','KAST','Открытия K / D','Размены'];
const dash='—';

// Use the same evidence as Overview and Tactics. Never allocate match ADR
// or contribution counts across sides, even when a player never switched.
export function comparison(players,model,meta){
  const cache=new Map();
  // A missing death can change the first duel or the trade attribution
  // for someone else, even if that player's own K/D still reconciles.
  const events=meta?.Weapons?.Events;
  const complete=model.direct&&Array.isArray(events)&&events.length<=8192&&
    players.every(p=>Number.isSafeInteger(p.stats[1])&&
      events.filter(e=>e?.Victim===p.id).length===p.stats[1])&&
    players.reduce((n,p)=>n+p.stats[1],0)===events.length;
  function column(p,side){
    if(!p.played||p.played!==model.rounds.length)return null;
    if(!cache.has(p.id)){
      const v=complete&&tacticsView(p,model,meta);
      cache.set(p.id,v?{personal:v.personal,sides:v.sides}:null);
    }
    const view=cache.get(p.id);
    const split=view?.personal.find(s=>s.side===side);
    if(side&&!split?.played)return null;
    const [k,d,a,adr,kast]=p.stats;
    const {played,kills,deaths,assists}=split??{played:p.played,kills:k,deaths:d,assists:a};
    const groups=view?.sides.filter(s=>!side||s.side===side);
    const total=key=>groups.reduce((sum,s)=>sum+s[key],0);
    return [played,[kills,deaths,assists].join(' / '),side?dash:adr,side?dash:kast,
      groups?total('kills')+' / '+total('deaths'):dash,groups?total('trades'):dash];
  }
  return (first,second,side)=>{
    if(!model.direct||first===second||![0,2,3].includes(side))return null;
    const a=players.find(p=>p.id===first),b=players.find(p=>p.id===second);
    if(!a||!b)return null;
    const x=column(a,side),y=column(b,side);
    return x&&y?labels.map((label,i)=>[label,x[i],y[i]]):null;
  };
}

export function mountComparison(data,model,meta,who){
  const doc=who.ownerDocument,el=id=>doc.getElementById(id);
  const first=el('compareFirst'),second=el('compareSecond'),scope=el('compareScope');
  const body=el('compareRows'),note=el('compareNote');
  const players=model.direct?data.players:[];
  const options=list=>list.map(p=>new doc.defaultView.Option(p.id+' · '+p.name,p.id));
  const compare=comparison(players,model,meta);
  body.replaceChildren();
  first.replaceChildren(...options(players));
  second.replaceChildren();
  scope.value='0';
  el('compareControls').hidden=players.length<2;
  note.textContent=!model.direct?'В ZQ2 сравнение недоступно. Откройте исходную DEM.':
    players.length<2?'Для сравнения нужны два игрока одного матча.':'';
  let previous;
  function render(){
    if(players.length<2||el('comparePanel').hidden)return;
    if(previous!==who.value){
      const other=second.value===who.value?previous:second.value;
      first.value=previous=who.value;
      second.replaceChildren(new doc.defaultView.Option('Выберите игрока',''),
        ...options(players.filter(p=>p.id!==+first.value)));
      second.value=other;
    }
    const rows=compare(+first.value,+second.value,+scope.value);
    note.textContent=!second.value?'Выберите второго игрока этого матча.':
      !rows?'Сравнение недоступно. Проверьте участие во всех раундах и данные выбранной стороны.':
      +scope.value?'У каждого игрока учтены только раунды за выбранную сторону.':'Все раунды матча';
    body.replaceChildren(...(rows||[]).map(values=>{
      const row=doc.createElement('tr');
      values.forEach((value,i)=>{
        const cell=doc.createElement(i?'td':'th');
        if(!i)cell.scope='row';
        cell.textContent=value;
        row.append(cell);
      });
      return row;
    }));
  }
  first.onchange=()=>{who.value=first.value;who.dispatchEvent(new Event('change'))};
  second.onchange=scope.onchange=render;
  const tab=el('showComparison'),show=tab.onclick;
  tab.onclick=()=>{show();render()};
  return ()=>{if(previous!==who.value)render()};
}
