import {moment} from './moment.mjs';
import {episodeView} from './episodes.mjs';
import {completeDeaths} from './tactics.mjs';

// Same last personal kill rule as coach_evidence._weapon_drill. Never
// take the gun from a death or break ties by the order of simultaneous kills.
const rifles=new Set(['m4a1','m4a1_silencer','ak47','famas','galilar','aug','sg556',
  'ak-47','m4a4','m4a1-s','galil ar','sg 553']);
export function exercise(group,id){
  const kills=group.events.filter(e=>e.by===id&&e.victim!==id&&!group.clutch?.losses.includes(e));
  const tick=kills.at(-1)?.tick;
  const weapons=new Set(kills.filter(e=>e.tick===tick).map(e=>e.weapon.toLowerCase().replace(/^weapon_/,'')));
  const weapon=weapons.size===1?[...weapons][0]:null;
  if(weapon==='awp')return ['AWP · отход после выстрела','5 мин',
    'Наметь укрытие. Выполни 10 выходов с AWP и меняй угол после выстрела. Посчитай отходы в укрытие до следующего контакта.'];
  if(rifles.has(weapon))return ['Винтовка · два угла','5 мин',
    'Повтори 10 выходов из укрытия против двух целей. Посчитай попытки, где первая поражена до открытия второй линии.'];
  if(group.clutch)return ['1v'+group.clutch.opponents+' · выбор маршрута','3 мин',
    'Остановись на потере последнего союзника. Наметь два пути к укрытию и для каждого назови угол, который нужно проверить первым.'];
  if(group.multi.length)return [group.multi.length+'K · смена позиции','3 мин',
    'Сравни позиции на первом и последнем фрагах. Для каждой назови путь отхода и проверь его на тренировочной карте.'];
  return ['Первая дуэль · поддержка','3 мин',
    'Вернись к началу выхода перед дуэлью. Отметь ближайшего союзника и укрытие. Повтори выход с напарником трижды, заранее договорившись, кто отвечает вторым.'];
}

export function goalStatus(player,rounds,view,metric,input){
  if(!metric)return 'Выберите показатель и задайте свой порог.';
  const actual={kills:player.stats[0],assists:player.stats[2],
    contributed:player.stats[4]==='—'?null:player.contributed,
    trades:view?.sides.reduce((sum,s)=>sum+s.trades,0)}[metric];
  if(!rounds||player.played!==rounds||!Number.isSafeInteger(actual)||actual<0)
    return 'Показатель за полный матч недоступен.';
  const max=metric==='contributed'?rounds:8192;
  const fact='За матч: '+actual+'. ';
  if(!/^[1-9]\d*$/.test(input)||Number(input)>max)return fact+'Введите целое число от 1 до '+max+'.';
  return fact+(actual>=Number(input)?'Порог достигнут.':'Ниже порога.');
}

export function mountTraining(data,model,meta,who,round,jump){
  const doc=who.ownerDocument,el=id=>doc.getElementById(id),make=tag=>doc.createElement(tag);
  const list=el('trainingList'),note=el('trainingNote'),metric=el('goalMetric'),value=el('goalValue');
  const tab=el('showTraining'),show=tab.onclick,states=new Map();
  const complete=completeDeaths(data.players,model,meta);
  const progress=el('trainingProgress');
  progress.hidden=true;
  let last,view;
  list.replaceChildren();
  metric.value=value.value=note.textContent=el('goalStatus').textContent='';
  el('trainingGoal').hidden=!model.direct;
  function status(){
    el('goalStatus').textContent=goalStatus(last,model.rounds.length,view,metric.value,value.value);
  }
  metric.onchange=value.oninput=()=>{
    if(!last)return;
    const state=states.get(last.id);
    state.metric=metric.value;state.value=value.value;status();
  };
  function update(tactics){
    view=complete?tactics:null;
    if(el('trainingPanel').hidden)return;
    if(!model.direct){note.textContent='В ZQ2 тренировки недоступны. Откройте исходную DEM.';return}
    const player=data.players[+who.value-1];
    if(last!==player){
      last=player;
      if(!states.has(player.id))states.set(player.id,{metric:'',value:'',done:new Set(),priority:null});
      const state=states.get(player.id);
      metric.value=state.metric;value.value=state.value;status();
      list.replaceChildren();
      progress.hidden=true;
      const groups=episodeView(player,model,meta.Rate,view);
      if(!groups?.length){
        note.textContent=groups?'Нет подтверждённых эпизодов для тренировки.':'Недостаточно данных об участии, составе или событиях.';
        return;
      }
      progress.max=groups.length;
      progress.hidden=false;
      const count=()=>{
        progress.value=state.done.size;
        note.textContent='Отмечено вручную · '+state.done.size+' из '+groups.length;
      };
      count();
      for(const g of groups){
        const [focus,duration,action]=exercise(g,player.id);
        const card=make('div'),title=make('b'),text=make('p'),label=make('label'),box=make('input');
        card.dataset.round=g.index;
        const context=make('small');
        context.textContent='Раунд '+g.number+' · '+(g.side===3?'CT':'T')+' · '+duration;
        title.textContent=focus;
        const facts=[g.opening.length&&'Участие в открытии',g.multi.length&&g.multi.length+'K',
          g.clutch&&'1v'+g.clutch.opponents].filter(Boolean);
        text.textContent=facts.join(' · ')+'. '+action;
        card.append(context,title,text);
        for(const e of g.events){
          const button=make('button');
          button.dataset.victim=e.victim;
          const kind=g.clutch?.losses.includes(e)?'Потеря союзника':e.by===player.id?'Фраг':'Смерть';
          moment(button,model,g.index,e.tick,jump,kind+' · №'+(e.by||'—')+' → №'+e.victim+' · '+e.weapon);
          card.append(button);
        }
        box.type='checkbox';box.checked=state.done.has(g.index);
        box.onchange=()=>{if(box.checked)state.done.add(g.index);else state.done.delete(g.index);count()};
        label.append(box,' Выполнил упражнение');
        const priority=make('button');
        priority.className='priority';
        priority.onclick=()=>{
          state.priority=state.priority===g.index?null:g.index;
          order();
          priority.focus();
        };
        const actions=make('div');
        actions.append(label,priority);
        card.append(actions);list.append(card);
      }
      function order(){
        const cards=[...list.children];
        const rank=card=>+card.dataset.round===state.priority?-1:+card.dataset.round;
        for(const card of cards.sort((a,b)=>rank(a)-rank(b))){
          const button=card.querySelector('.priority'),selected=rank(card)===-1;
          button.setAttribute('aria-pressed',String(selected));
          button.textContent=selected?'Снять приоритет':'В приоритет';
          list.append(card);
        }
        list.scrollTop=0;
      }
      order();
    }
    for(const card of list.children)card.classList.toggle('current',card.dataset.round===round.value);
  }
  tab.onclick=()=>{show();update(view)};
  return update;
}
