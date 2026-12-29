// Offline only. Never copy a DEM, raw PB, external material or voice into static hosting.
import {fromBinary,toBinary} from '@bufbuild/protobuf';
import {ReplayDataSchema} from '../src/lib/types/replay/replay_pb.ts';
import {checkScene} from '../frontend/share/format.ts';
import {createHash,randomBytes} from 'node:crypto';
import {openSync,readSync,writeFileSync,fstatSync,closeSync,mkdirSync,realpathSync,lstatSync} from 'node:fs';
import {resolve,dirname,join,relative,isAbsolute} from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';

const sha=data=>createHash('sha256').update(data).digest('hex');
export function sanitize(bytes,map){
  const a=fromBinary(ReplayDataSchema,bytes,{readUnknownFields:false});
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
  return toBinary(ReplayDataSchema,a,{writeUnknownFields:false});
}

function read(path,limit){
  if(!lstatSync(path).isFile())throw Error('Нужен обычный файл');
  const fd=openSync(path,'r');
  try{
    const stat=fstatSync(fd);
    if(!stat.isFile()||stat.size<1||stat.size>limit*1048576)throw Error('Недопустимый размер файла');
    const bytes=Buffer.alloc(stat.size);
    for(let i=0;i<stat.size;){
      const size=readSync(fd,bytes,i,stat.size-i,null);
      if(!size)throw Error('Файл обрезан');
      i+=size;
    }
    const end=fstatSync(fd);
    if(end.size!==stat.size||end.mtimeMs!==stat.mtimeMs)throw Error('Файл изменился');
    return bytes;
  }finally{closeSync(fd)}
}

export function prepare([flag,origin,map,pb,glb,dest]){
  if(flag!=='--authorized'||!dest||!/^https:\/\/[a-z0-9.-]+$/.test(origin))throw Error('Проверьте разрешение и аргументы');
  const parent=realpathSync(dirname(resolve(dest)));
  const repo=realpathSync(fileURLToPath(new URL('../../../',import.meta.url)));
  const rel=relative(repo,parent);
  if(!isAbsolute(rel)&&rel.split(/[\\/]/)[0]!=='..')throw Error('Выберите каталог вне репозитория');
  const scene=read(glb,128);checkScene(scene);
  const replay=sanitize(read(pb,256),map);
  const key=randomBytes(32).toString('hex');
  const out=resolve(dest);
  mkdirSync(out,{mode:0o700});
  const save=(file,data)=>writeFileSync(join(out,file),data,{flag:'wx',mode:0o600});
  save('replay.pb',replay);
  save('scene.glb',scene);
  save('grant.sql',`INSERT INTO grants VALUES('${sha(key)}','${sha(replay)}','${sha(scene)}',unixepoch()+86400,24,0);\n`);
  save('revoke.sql',`UPDATE grants SET revoked=1 WHERE digest='${sha(key)}';\n`);
  save('keys.txt',`share-v1/replay/${sha(replay)}\nshare-v1/scene/${sha(scene)}\n`);
  save('private-link.txt',origin+'/#'+key+'\n');
}
if(process.argv[1]&&pathToFileURL(process.argv[1]).href===import.meta.url)prepare(process.argv.slice(2));
