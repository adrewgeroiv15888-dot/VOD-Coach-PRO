import {readFileSync,statSync,mkdtempSync,writeFileSync} from 'node:fs';
import {randomBytes} from 'node:crypto';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import assert from 'node:assert/strict';
import pin from './pin.json' with {type:'json'};
import {digest,verifyPart,inspect} from '../windows.mjs';
const dir=process.argv[2]||'.';
function read(name,n){
  const path=join(dir,name);
  assert.equal(statSync(path).size,n);
  return readFileSync(path);
}
const bytes=read('fixture.zq2',pin.size);
assert.equal(await digest(bytes),pin.file);
assert.equal(await digest(read('fixture.glb',pin.sceneBytes)),pin.scene);
const raw=bytes.subarray(0,pin.index);
assert.equal(await digest(raw),pin.root);
const manifest=JSON.parse(raw);
assert.equal(inspect(manifest).frames,506430);
assert.equal(manifest.parts.length,pin.count);
let pos=pin.index;
const cpu=[];
for(const [i,p] of manifest.parts.entries()){
  const start=process.cpuUsage();
  await verifyPart(manifest,i,bytes.subarray(pos,pos+p[1]));
  const t=process.cpuUsage(start);
  cpu.push((t.user+t.system)/1000);
  pos+=p[1];
}
assert.equal(pos,bytes.length);
const warm=cpu.slice(2).sort((a,b)=>a-b);
console.error({frames:pin.frames,parts:cpu.length,metaCPU:cpu[0],firstWindowCPU:cpu[1],
 p95CPU:warm[Math.ceil(.95*warm.length)-1],maxCPU:Math.max(...cpu),totalCPU:cpu.reduce((a,b)=>a+b,0),
 maxPacked:Math.max(...manifest.parts.map(p=>p[1])),maxRaw:Math.max(...manifest.parts.map(p=>p[2]))});
if(process.argv.includes('--seed')){
  const work=mkdtempSync(join(tmpdir(),'lattice-'));
  let sql="INSERT INTO scenes(map,hash,bytes) VALUES('"+pin.map+"','"+pin.scene+"',"+pin.sceneBytes+");\n";
  const write=(name,data)=>writeFileSync(join(work,name),data,{flag:'wx',mode:0o600});
  for(const uid of ['one','two']){
    const code=randomBytes(32).toString('hex');
    write(uid,code);
    sql+="INSERT INTO owners(uid,login) VALUES('"+uid+"','"+await digest(Buffer.from(code))+"');\n";
  }
  write('seed.sql',sql);
  console.log(work);
}
