// Project only reconciled events. The Go row remains authoritative for totals.
export function playerRounds(player,rounds,events){
  if(!Number.isSafeInteger(player.id)||player.id<1||!player.played || player.played!==rounds.length || !Array.isArray(events))return null;
  const {id,stats}=player;
  const rows=rounds.map(r=>({number:r.Number,side:r.roster.get(id),kills:0,deaths:0,assists:0}));
  if(rows.some((row,i)=>![2,3].includes(row.side)||rounds[i].conflicts?.has(id)))return null;
  const seen=new Set();
  let assists=true;
  for(const e of events){
    if(!Number.isSafeInteger(e?.tick))return null;
    const i=rounds.findIndex(r=>e.tick>=r.Start&&e.tick<=r.End);
    if(i<0)continue;
    if(e.tick===rounds[i+1]?.Start)return null;
    const r=rounds[i],row=rows[i],key=e.tick+':'+e.victim;
    if(seen.has(key))return null;
    seen.add(key);
    if(!Number.isSafeInteger(e.victim)||e.victim<1||!Number.isSafeInteger(e.by)||e.by<0)return null;
    if(!Number.isSafeInteger(e.assist)||e.assist<0||
       (e.assist>0&&(e.assist===e.by||e.assist===e.victim)))assists=false;
    if(e.victim===id)row.deaths++;
    if(e.assist===id)row.assists++;
    if(e.by===id){
      const victim=r.roster.get(e.victim);
      if(![2,3].includes(victim)||r.conflicts?.has(e.victim))return null;
      if(victim!==row.side)row.kills++;
    }
  }
  const sum=(items,key)=>items.reduce((n,row)=>n+row[key],0);
  if(sum(rows,'kills')!==stats[0]||sum(rows,'deaths')!==stats[1])return null;
  assists=assists&&sum(rows,'assists')===stats[2];
  const sides=[3,2].map(side=>{
    const group=rows.filter(row=>row.side===side);
    return {side,played:group.length,kills:sum(group,'kills'),deaths:sum(group,'deaths'),
      assists:sum(group,'assists')};
  });
  if(!assists)for(const row of [...rows,...sides])row.assists='—';
  return {rows,sides};
}

export function sideLimits(missingADR,missingKAST){
  return (missingADR?' Для ADR не подтверждена сверка урона с табло.':'')+
    (missingKAST?' Для KAST не подтверждён вклад по сторонам.':'');
}

export function mountPlayerStats(data,model,events,who,round){
  const doc=who.ownerDocument,el=id=>doc.getElementById(id);
  const tabs=[el('showOverview'),el('showStats'),el('showWeapons'),el('showUtility'),el('showTactics'),el('showEpisodes'),el('showComparison'),el('showTraining'),el('showCoach')];
  const switchView=current=>{
    for(const tab of tabs){
      el(tab.getAttribute('aria-controls')).hidden=tab!==current;
      tab.setAttribute('aria-pressed',String(tab===current));
    }
  };
  for(const tab of tabs)tab.onclick=()=>switchView(tab);
  switchView(tabs[0]);
  let last,buttons=[];
  return ()=>{
    const player=data.players[+who.value-1];
    if(last!==player){
      last=player;
      const split=model.direct&&playerRounds(player,model.rounds,events);
      el('metrics').replaceChildren(...['K','D','A','ADR','KAST'].map((label,i)=>{
        const metric=doc.createElement('div'),value=doc.createElement('b');
        value.textContent=player.stats[i];metric.append(label,value);
        return metric;
      }));
      el('participation').textContent='Сыграно: '+(player.played??'—')+' · Раундов с вкладом KAST: '+
        (player.stats[4]==='—'?'—':player.contributed);
      const card=(row,node)=>{
        node.className=row.side===3?'ct':'t';
        const side=row.side===3?'CT':'T';
        const label=doc.createElement('small');
        label.textContent=row.number?'R'+row.number+' · '+side:side+' · Раундов: '+row.played;
        node.append(label,row.played===0?'—':[row.kills,row.deaths,row.assists].join(' / '));
        if(!row.number&&row.played){
          const [adr,kast]=player.sideMetrics?.[row.side-2]??['—','—'];
          const rates=doc.createElement('small');
          rates.textContent='ADR '+adr+' · KAST '+kast;
          node.append(rates);
        }
        return node;
      };
      el('bySide').replaceChildren(...(split?split.sides.map(s=>card(s,doc.createElement('div'))):[]));
      buttons=split?split.rows.map((r,i)=>{
        const button=card(r,doc.createElement('button'));
        button.onclick=()=>{round.value=String(i);round.onchange()};
        return button;
      }):[];
      el('roundStats').replaceChildren(...buttons);
      el('splitNote').textContent=!model.direct?'В ZQ2 статистика игрока недоступна. Откройте исходную DEM.':
        split?'K / D / A по сторонам и раундам. Выберите раунд для повтора.'+
          sideLimits(!player.sideMetrics||player.sideMetrics.some(m=>m?.[0]==='—'),!player.sideMetrics):
        'Разбивка недоступна. Не хватает подтверждённых раундов, сторон или событий.';
    }
    buttons.forEach((button,i)=>button.setAttribute('aria-pressed',String(i===+round.value)));
  };
}
