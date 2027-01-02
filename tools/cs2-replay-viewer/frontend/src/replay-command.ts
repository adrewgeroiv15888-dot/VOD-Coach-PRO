type Round = {roundNumber:number; startTick:number; endTick:number};
export function replayTarget(input:unknown, rounds:readonly Round[], players:ReadonlyMap<bigint,unknown>) {
  if(input===null)return null; // sidebar: remove clip limits without changing the camera
  if(!input || typeof input!=='object')throw Error('Нет позиции повтора');
  const q=input as Record<string,string>;
  const number=Number(q.round), tick=Number(q.tick), rate=Number(q.speed);
  const rd=rounds.find(r=>r.roundNumber===number);
  const sid=q.focus??q.player;
  if(!rd || !Number.isFinite(tick) || tick<rd.startTick || tick>rd.endTick ||
     typeof sid!=='string' || !/^[1-9]\d{0,19}$/.test(sid) || !players.has(BigInt(sid)) ||
     ![.5,1,1.5,2,4,8].includes(rate))throw Error('Проверьте раунд, игрока и время перехода');
  const player=BigInt(sid);
  if(q.focus!==undefined)return {player,tick,rate,clip:null,resume:q.resume==='1'};
  const start=Number(q.start),end=Number(q.end);
  if(!(rd.startTick<=start && start<=tick && tick<=end && end<=rd.endTick && start<end))
    throw Error('Эпизод вне границ раунда');
  return {player,tick:q.anchor==='1'?tick:start,rate,clip:{start,end,event:tick},resume:q.anchor!=='1'};
}
