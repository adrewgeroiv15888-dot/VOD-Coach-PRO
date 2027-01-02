import {validLayerCrc} from './layer-crc.mjs';
import {smokeActive} from '../src/lib/replay/smoke.ts';
import {smokeSurface} from '../src/lib/renderer/smoke-surface.ts';
import {playbackStart} from './timeline.mjs';

// Only the direct Go projection retains confirmed smoke and fire endpoints.
// The public copy, a throw, or a fade time alone cannot provide it.
export const maxActive=16;
export function smokeIndex(rounds,rows,encoded){
  if(encoded===undefined)return effectIndex(rounds,rows);
  if(rows!==undefined||typeof encoded!=='string'||encoded.length>6152)return new Map();
  let raw;
  try{raw=atob(encoded)}catch{return new Map()}
  if(raw.length<24||btoa(raw)!==encoded)return new Map();
  const bytes=Uint8Array.from(raw,c=>c.charCodeAt(0)),v=new DataView(bytes.buffer);
  const n=v.getUint16(0,true);
  if(!n||n>256||bytes.length!==6+18*n||!validLayerCrc(bytes,v))return new Map();
  const decoded=[];
  for(let i=2;i<bytes.length-4;i+=18){
    const start=v.getUint32(i,true),end=start+v.getUint16(i+4,true);
    if(end>0xffffffff)return new Map();
    decoded.push([start,end,v.getFloat32(i+6,true),v.getFloat32(i+10,true),v.getFloat32(i+14,true)]);
  }
  const index=effectIndex(rounds,decoded);
  // Reject the entire packed layer on any duplicate or invalid round/position.
  let accepted=0;
  for(const events of index.values())accepted+=events.length;
  return accepted===n?index:new Map();
}

export function effectIndex(rounds,rows,groups){
  const index=new Map();
  if(!Array.isArray(rows)||rows.length>256)return index;
  const unique=new Map();
  for(const [i,row] of rows.entries()){
    if(!Array.isArray(row)||row.length!==5)continue;
    const [start,end,x,y,z]=row;
    if(!Number.isSafeInteger(start)||start<=0||!Number.isSafeInteger(end)||end<=start||
       ![x,y,z].every(v=>Number.isFinite(v)&&v!==0&&Math.abs(v)<=1e6))continue;
    const owners=rounds.filter(r=>r.Start<=start&&start<=r.End);
    if(owners.length!==1||start<playbackStart(owners[0])||end>owners[0].End)continue;
    const key=[start,x,y,z].join('/');
    unique.set(key,unique.has(key)?null:{round:owners[0],detonationTick:start,fadeTick:end,x,y,z,points:groups?.get(i)});
  }
  for(const item of unique.values()){
    if(!item)continue;
    if(!index.has(item.round))index.set(item.round,[]);
    index.get(item.round).push(item);
  }
  return index;
}

export function activeCenters(round,events,tick){
  if(!events?.length)return null;
  const active=events.filter(e=>e.round===round&&smokeActive(e,tick,round.Start));
  return active.length>maxActive?null:active;
}

// Fixed screen-pixel key, not a footprint. Share the same texture between both views.
let badge,lower;
export function smokeBadge(below=false){
  if(below){
    if(lower)return lower;
    const src=smokeBadge();
    lower=document.createElement('canvas');
    lower.width=lower.height=80;
    const ctx=lower.getContext('2d');
    ctx.drawImage(src,0,33,80,16,0,33,80,16);
    ctx.drawImage(src,0,0,80,33,0,46,80,33);
    return lower;
  }
  if(badge)return badge;
  const c=document.createElement('canvas');
  c.width=c.height=80;
  const ctx=c.getContext('2d');
  ctx.save();ctx.beginPath();ctx.roundRect(1,3,78,30,10);ctx.clip();
  const field=ctx.createImageData(80,80);
  field.data.set(smokeSurface(80));
  const tile=document.createElement('canvas');
  tile.width=tile.height=80;
  tile.getContext('2d').putImageData(field,0,0);
  ctx.drawImage(tile,0,0,80,36);
  ctx.font='bold 22px system-ui';ctx.fillStyle='#0b0d10';ctx.textAlign='center';
  ctx.fillText('Дым',40,25);
  ctx.restore();
  ctx.beginPath();ctx.arc(40,40,6,0,2*Math.PI);
  ctx.fillStyle='#edf2fa';ctx.fill();ctx.lineWidth=3;ctx.strokeStyle='#11151a';ctx.stroke();
  badge=c;return badge;
}
