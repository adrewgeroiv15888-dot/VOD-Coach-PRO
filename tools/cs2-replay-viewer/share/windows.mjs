import {segment} from './validate.mjs';
function requireValid(value){
  if(!value)throw Error('Нарушена структура или лимит окна повтора.');
}
const cap=131072;
const shaPattern=/^[0-9a-f]{64}$/;
export async function digest(bytes){
  const d=await crypto.subtle.digest('SHA-256',bytes);
  return Array.from(new Uint8Array(d),b=>b.toString(16).padStart(2,'0')).join('');
}
export const rootOf=manifest=>digest(new TextEncoder().encode(JSON.stringify(manifest)));
function context(m){
  const [,players,duration,end]=m.meta;
  return {players,duration,end};
}
// Tuples: SHA-256 of stored gzip, packed bytes, raw bytes, then measured frame stats.
export function inspect(m){
  const uint=(n,max)=>Number.isSafeInteger(n)&&n>=0&&n<=max;
  requireValid(m?.v===2&&Array.isArray(m.meta)&&m.meta.length===5&&Array.isArray(m.parts)&&
    m.parts.length>=2&&m.parts.length<=513);
  const [map,players,duration,end,fields]=m.meta;
  requireValid(typeof map==='string'&&/^de_[a-z0-9_]{2,40}$/.test(map)&&uint(players,64)&&players&&
    uint(duration,8000000)&&uint(end,8000000)&&end&&uint(fields,cap));
  let last=-1,frames=0,bytes=0,raw=0,complexity=fields;
  for(const [i,p] of m.parts.entries()){
    requireValid(Array.isArray(p)&&p.length===(i?11:3));
    const [sha,len,n,lo,hi,count,work]=p;
    requireValid(typeof sha==='string'&&shaPattern.test(sha)&&uint(len,cap+1024)&&len>18&&uint(n,cap)&&n);
    bytes+=len;raw+=n;
    if(i){
      requireValid(uint(lo,8000000)&&uint(hi,8000000)&&lo>last&&hi>=lo&&hi<=(duration||end)+4096&&
        uint(count,4096)&&count&&uint(work,cap)&&work);
      requireValid(p.slice(7).every(n=>Number.isSafeInteger(n)&&Math.abs(n)<=1000000)&&p[7]<=p[8]&&p[9]<=p[10]);
      frames+=count;last=hi;complexity+=work;
    }
  }
  requireValid(frames<=1000000&&complexity<=22000000&&raw<=64*1024*1024);
  return {frames,bytes,raw,complexity};
}
async function transform(input,stream,limit){
  const reader=new Blob([input]).stream().pipeThrough(stream).getReader();
  const out=new Uint8Array(limit);
  let n=0;
  try{
    for(;;){
      const {done,value}=await reader.read();
      if(done)break;
      requireValid(n+value.length<=limit);
      out.set(value,n);n+=value.length;
    }
  }finally{await reader.cancel().catch(()=>{})}
  return n===limit?out:out.slice(0,n);
}
export async function verifyPart(m,i,packed,mark){
  const [sha,size,n,...measure]=m.parts[i];
  requireValid(packed.length===size&&packed[0]===31&&packed[1]===139&&packed[2]===8&&
    packed[3]===0&&await digest(packed)===sha);
  mark?.("sha256");
  const raw=await transform(packed,new DecompressionStream('gzip'),n);
  requireValid(raw.length===n);
  mark?.("gzip");
  const actual=segment(m.meta[0],raw,i?context(m):null);
  requireValid(JSON.stringify(actual)===JSON.stringify(i?measure:m.meta));
  mark?.("segment");
  return raw;
}
// Scan outer lengths only. Validation of every field occurs before accepting a packet.
export async function pack(bytes,signal){
  requireValid(bytes.length>0&&bytes.length<=64*1024*1024);
  let pos=0,first=-1,stop=-1,begin=-1,prev=-1,count=0,closed=false;
  const ranges=[];
  function num(end){
    let n=0;
    for(let shift=0;shift<=21&&pos<end;shift+=7){
      const b=bytes[pos++];n|=(b&127)<<shift;
      if(b<128)return n;
    }
    requireValid(false);
  }
  while(pos<bytes.length){
    const start=pos,tag=bytes[pos++],len=num(bytes.length),end=pos+len;
    requireValid(len>0&&len<=256&&end<=bytes.length);
    if(tag===50){
      requireValid(!closed);
      if(first<0)first=begin=start;
      const t=bytes[pos]===8?(pos++,num(end)):0;
      requireValid(t>=prev);
      // Leave space for a complete next tick (64 slots of up to 259 bytes).
      if(t!==prev&&(start-begin>cap-64*259||count>4096-64)){
        ranges.push([begin,start]);begin=start;count=0;
        requireValid(ranges.length<512);
      }
      prev=t;count++;stop=end;
      requireValid(end-begin<=cap&&count<=4096);
    }else{
      if(first>=0){closed=true;requireValid(tag===82)}
      else requireValid(tag!==82);
      requireValid((first<0?end:first+end-stop)<=cap);
    }
    pos=end;
  }
  requireValid(first>0);
  ranges.push([begin,stop]);
  const head=new Uint8Array(first+bytes.length-stop);
  head.set(bytes.subarray(0,first));head.set(bytes.subarray(stop),first);
  const m={v:2,meta:segment(undefined,head,null),parts:[]};
  const chunks=[];
  async function add(raw,stats){
    signal?.throwIfAborted();
    const zip=await transform(raw,new CompressionStream('gzip'),cap+1024);
    chunks.push(zip);
    m.parts.push([await digest(zip),zip.length,raw.length,...stats]);
  }
  await add(head,[]);
  for(const [l,r] of ranges){
    const block=bytes.subarray(l,r);
    await add(block,segment(m.meta[0],block,context(m)));
  }
  inspect(m);
  return {manifest:m,chunks};
}
export function windowIndex(parts,tick){
  let l=1,r=parts.length;
  while(l+1<r){
    const mid=(l+r)>>>1;
    if(parts[mid][3]<=tick)l=mid;else r=mid;
  }
  return l;
}
