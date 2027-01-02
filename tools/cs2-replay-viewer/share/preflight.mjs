// Local, aggregate only. Never reset validator state at a chunk boundary.
// Count all records separately, even if the policy rejects an earlier record.
import {openSync,readSync,fstatSync,closeSync} from 'node:fs';
import {validator} from './validate.mjs';
import assert from 'node:assert/strict';
const fd=openSync(process.argv[2],'r');
const stat=fstatSync(fd);
assert(stat.isFile()&&stat.size>0&&stat.size<=268435456);
const block=65536,buf=Buffer.alloc(block),check=validator();
let failed=false,total=0,cpu=0,frames=0,rounds=0,fields=0,offset=0;
const costs=[];
function measure(fn){
  if(failed)return;
  const before=process.cpuUsage();
  try{fn()}catch{failed=true}
  const elapsed=process.cpuUsage(before);
  cpu+=elapsed.user+elapsed.system;
  if(!failed)costs.push(elapsed.user+elapsed.system);
}
while(total<stat.size){
  const n=readSync(fd,buf,0,Math.min(block,stat.size-total),total);
  assert(n>0);
  measure(()=>check.write(buf.subarray(0,n)));
  total+=n;
}
measure(()=>check.finish());
const rss=process.resourceUsage().maxRSS;
const cold=costs[0];costs.sort((a,b)=>a-b);
let loaded=0,base=0;
function byte(){
  assert(offset<stat.size);
  if(offset>=loaded){
    base=offset;const n=readSync(fd,buf,0,block,offset);
    assert(n===Math.min(block,stat.size-offset));loaded=offset+n;
  }
  return buf[offset++-base];
}
function number(){
  let value=0;
  for(let i=0;i<5;i++){
    const b=byte();value+=(b&127)*2**(7*i);
    if(b<128)return value;
  }
  throw Error('Oversize integer');
}
// Capacity estimate only. No chunk is published or accepted independently.
// Keep at most 256 round intervals and one counter group per round + gaps.
const intervals=[],groups=new Map();
let frameBlocks=0;
function addFrame(tick,length,fieldCount){
  let lo=0,hi=intervals.length;
  while(lo<hi){
    const mid=(lo+hi)>>>1;
    if(intervals[mid].start<=tick)lo=mid+1;else hi=mid;
  }
  const key=lo&&tick<=intervals[lo-1].end?lo:0;
  let g=groups.get(key);
  if(!g){g={total:0,n:0,size:0,fields:0};groups.set(key,g)}
  if(g.n>=256||g.size+length>16384||g.fields+fieldCount>6144){
    g.n=g.size=g.fields=0;
  }
  if(!g.n)frameBlocks++;
  g.n++;g.size+=length;g.fields+=fieldCount;g.total++;
}
while(offset<stat.size){
  const before=offset,previous=fields;
  let start=0,finish=0,tick=0;
  const tag=number(),length=number(),end=offset+length;
  assert((tag&7)===2&&length<=256&&end<=stat.size);
  if(tag===50)frames++;
  if(tag===26)rounds++;
  while(offset<end){
    const code=number(),wire=code&7;fields++;
    if(wire===0){
      const value=number();
      if(code===8)tick=value;
      if(code===16)start=value;
      if(code===24)finish=value;
    }
    else if(wire===5)offset+=4;
    else if(wire===2){const size=number();offset+=size}
    else throw Error('Wire type');
  }
  assert.equal(offset,end);
  if(tag===26){assert(rounds<=256);intervals.push({start,end:finish})}
  if(tag===50)addFrame(tick,end-before,fields-previous);
}
closeSync(fd);
console.log({frameBlocks,unassigned:groups.get(0)?.total??0,peakRoundFrames:Math.max(0,...Array.from(groups,([k,g])=>k?g.total:0))});
console.log({bytes:total,frames,rounds,fields,failed,cpuUs:cpu,processPeakKiB:rss,
  firstUs:cold,p50Us:costs[Math.floor(costs.length*.5)],p95Us:costs[Math.floor(costs.length*.95)]});
if(failed)process.exitCode=2;
