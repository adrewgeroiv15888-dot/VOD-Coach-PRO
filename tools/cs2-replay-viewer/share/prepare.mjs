// Offline only. Never copy a DEM, raw PB, external material or voice into static hosting.
import {sanitize} from './sanitize.mjs';
export {sanitize};
import {checkScene} from '../frontend/share/format.ts';
import {createHash,randomBytes} from 'node:crypto';
import {openSync,readSync,writeFileSync,fstatSync,closeSync,mkdirSync,realpathSync,lstatSync} from 'node:fs';
import {resolve,dirname,join,relative,isAbsolute} from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';

const sha=data=>createHash('sha256').update(data).digest('hex');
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
