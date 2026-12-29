import {fromBinary,toBinary} from '@bufbuild/protobuf';
import {ReplayDataSchema} from '../src/lib/types/replay/replay_pb.ts';
export function sanitize(bytes,map){
  return preparedCopy(bytes,map).bytes;
}
export function preparedCopy(bytes,expected){
  const a=fromBinary(ReplayDataSchema,bytes,{readUnknownFields:false});
  const map=expected??a.header?.mapName;
  if(!/^de_[a-z0-9_]{2,40}$/.test(map)||a.header?.mapName!==map||!a.rounds.length||
    !a.frames.length||a.players.length<1||a.players.length>64)throw Error('Проверьте карту и PB');
  const ids=new Map();
  const slot=id=>ids.get(id)??0n;
  a.header.serverName='';
  delete a.map;
  for(const [i,p] of a.players.entries()){
    if(!p.steamId||ids.has(p.steamId))throw Error('Неоднозначный состав');
    ids.set(p.steamId,BigInt(i+1));
    p.steamId=BigInt(i+1);p.name='Игрок '+(i+1);
  }
  for(const f of a.frames){
    f.steamId=slot(f.steamId);
    if(!f.steamId)throw Error('Неизвестный участник');
    f.weapon='';f.utilities=[];f.money=0;
  }
  for(const r of a.rounds)r.winReason='';
  for(const k of a.kills){
    k.killerSteamId=slot(k.killerSteamId);k.victimSteamId=slot(k.victimSteamId);
    k.assisterSteamId=slot(k.assisterSteamId);k.weapon='';
  }
  for(const b of a.bombs){
    b.playerSteamId=slot(b.playerSteamId);b.site='';
    if(!['plant_begin','plant_aborted','planted','defuse_start','defuse_aborted','defused','exploded'].includes(b.eventType))b.eventType='';
  }
  a.noises=[];a.flashes=[];a.droppedEquipment=[];a.nades=[];
  const clean=toBinary(ReplayDataSchema,a,{writeUnknownFields:false});
  if(clean.length>268435456)throw Error('Копия превышает 256 МиБ');
  return {bytes:clean,map};
}
