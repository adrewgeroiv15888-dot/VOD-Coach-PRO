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
      const facts=player.evidence;
      const cards=split?.rows??(facts?model.rounds.map(r=>({number:r.Number,side:r.roster.get(player.id),kills:'—',deaths:'—',assists:'—'})):[]);
      buttons=cards.map((r,i)=>{
        const button=card(r,doc.createElement('button'));
        const detail=doc.createElement('small'),flag=facts?.kast?.[i];
        detail.textContent='Урон '+(facts?.hp?.[i]??'—')+' · KAST '+(flag==null?'—':flag?'да':'нет');
        button.append(detail);
        button.onclick=()=>{round.value=String(i);round.onchange()};
        return button;
      });
      el('roundStats').replaceChildren(...buttons);
      el('splitNote').textContent=!model.direct?'В ZQ2 статистика игрока недоступна. Откройте исходную DEM.':
        cards.length?'Выберите раунд для повтора. K / D / A · Урон по соперникам до исхода · KAST — фраг, помощь, выживание или размен. Прочерк — нет подтверждения.'+
          sideLimits(!player.sideMetrics||player.sideMetrics.some(m=>m?.[0]==='—'),!player.sideMetrics):
        'Разбивка недоступна. Не хватает подтверждённых раундов, сторон или событий.';
    }
    buttons.forEach((button,i)=>button.setAttribute('aria-pressed',String(i===+round.value)));
  };
}

// Only the parser can grant a contribution. The event list is used for HP
// alone, with the scoring board already reconciled by Go for both sides.
export function roundEvidence(meta,model,id){
  const p=meta.Players[id-1],facts=meta.Facts?.[id],rs=model.rounds,n=rs.length;
  const pair=a=>Array.isArray(a)&&a.length===2;
  const count=x=>Number.isSafeInteger(x)&&x>=0;
  if(!model.direct||!facts||!n||p?.Available!==true||p.Played!==n||
     !Array.isArray(facts.Side)||facts.Side.length!==n||!rs.every((r,i)=>
       r.Number===i+1&&count(r.Start)&&count(r.End)&&count(r.Live)&&r.Start<r.Live&&r.Live<r.End&&(!i||r.Start>=rs[i-1].End)&&
       [2,3].includes(r.Winner)&&!r.outcomeConflict&&[2,3].includes(facts.Side[i])&&
       r.roster.get(id)===facts.Side[i]&&!r.conflicts.has(id)))return;
  const result={},flags=facts.KAST;
  if(Array.isArray(flags)&&flags.length===n&&flags.every(x=>typeof x==='boolean')&&
     flags.filter(Boolean).length===p.Contributed&&pair(p.Sides)&&p.Sides.every((s,j)=>
       s?.Played===facts.Side.filter(x=>x===j+2).length&&
       s.Contributed===flags.filter((x,i)=>x&&facts.Side[i]===j+2).length))result.kast=flags;

  const h=meta.Weapons?.Damage?.[id],hp=facts.HP;
  if(pair(hp)&&hp.every(count)&&hp[0]+hp[1]===h?.Total&&h.Total/n===p.ADR&&
     (!p.Sides||pair(p.Sides)&&p.Sides.every((s,i)=>s?.HP===hp[i]))&&
     Array.isArray(h.Events)&&h.Events.length<=8192){
    const values=Array(n).fill(0),sums=[0,0];
    for(const e of h.Events){
      if(!count(e?.Tick)||!count(e.HP)||!e.HP||e.HP>100||!count(e.Target)||!meta.Players[e.Target-1])return result.kast?result:undefined;
      const i=rs.findIndex(r=>e.Tick>=r.Live&&e.Tick<=r.End),r=rs[i];
      if(!r||e.Tick===rs[i+1]?.Start||r.conflicts.has(e.Target)||r.roster.get(e.Target)!==5-facts.Side[i])return result.kast?result:undefined;
      values[i]+=e.HP;sums[facts.Side[i]-2]+=e.HP;
    }
    if(sums.every((x,j)=>x===hp[j]))result.hp=values;
  }
  return result.kast||result.hp?result:undefined;
}
