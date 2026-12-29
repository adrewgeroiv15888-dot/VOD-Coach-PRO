// Local file only. Never log bytes, hashes, identifiers, or filenames.
import {readFileSync,statSync} from 'node:fs';
import {gzipSync,gunzipSync} from 'node:zlib';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {inspect,pack,verifyPart,rootOf} from './windows.mjs';
function cpu(t){const d=process.cpuUsage(t);return (d.user+d.system)/1000}
if(process.argv[2]==='--cold'){
  const {manifest,part}=JSON.parse(readFileSync(0,'utf8'));
  const packed=Buffer.from(part,'base64');
  const start=process.cpuUsage();
  inspect(manifest);await verifyPart(manifest,1,packed);
  console.log(cpu(start));
}else{
  const path=process.argv[2],stat=statSync(path);
  assert(stat.isFile()&&stat.size<=64*1048576);
  const bytes=readFileSync(path);
  for(const size of [16384,65536,262144]){
    let length=0;
    for(let i=0;i<bytes.length;i+=size){
      const raw=bytes.subarray(i,i+size),gzip=gzipSync(raw);
      assert(gunzipSync(gzip).equals(raw));length+=gzip.length;
    }
    console.log({size,objects:Math.ceil(bytes.length/size),length});
  }
  const {manifest,chunks}=await pack(bytes);
  const wire=JSON.stringify(manifest),summary=inspect(manifest);
  const cold=[];
  for(let i=0;i<3;i++){
    const run=spawnSync(process.execPath,[process.argv[1],'--cold'],{
      input:JSON.stringify({manifest,part:Buffer.from(chunks[1]).toString('base64')})});
    assert.equal(run.status,0);cold.push(Number(run.stdout));
  }
  const times=[];
  const meta=await verifyPart(manifest,0,chunks[0]);
  let split=0;
  while(split<meta.length&&meta[split]!==82){
    split++;
    let n=meta[split++];if(n>=128)n=(n&127)+128*meta[split++];
    split+=n;
  }
  assert(bytes.subarray(0,split).equals(meta.subarray(0,split)));
  let pos=split;
  for(let i=1;i<chunks.length;i++){
    const t=process.cpuUsage();
    const raw=await verifyPart(JSON.parse(wire),i,chunks[i]);
    times.push(cpu(t));
    assert(bytes.subarray(pos,pos+raw.length).equals(raw));pos+=raw.length;
  }
  assert(bytes.subarray(pos).equals(meta.subarray(split)));
  const t=process.cpuUsage();
  inspect(manifest);await rootOf(manifest);
  const finish=cpu(t);
  const first=times.shift();
  times.sort((a,b)=>a-b);
  console.log({...summary,manifest:wire.length,objects:chunks.length,exact:true,cold,first,
    warmP50:times[times.length>>1],warmP95:times[Math.floor(times.length*.95)],max:times.at(-1),finish});
}
