import {validSnapshot} from './snapshot.mjs';
import {digest} from '../share/windows.mjs';
import {playbackStart} from './timeline.mjs';

// Local bookmark, not a signature. The canonical ZQ2 index binds every packet
// by size and SHA-256. The outer checksum binds that index to this selection.
const oldSize=160,newSize=256;
const bytes=new TextEncoder(),text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true});
function requireBookmark(ok){if(!ok)throw Error('bookmark')}

function fields(root,{index,number,slot,side,tick,stats}){
  requireBookmark(typeof root==='string'&&/^[a-f0-9]{64}$/.test(root)&&
    [index,number,slot,side,tick].every(Number.isSafeInteger)&&
    index>=0&&index<100&&number>0&&number<=0xffffffff&&slot>=1&&slot<=64&&
    (side===2||side===3)&&tick>=0&&tick<=0xffffffff);
  if(stats!==undefined){
    requireBookmark(validSnapshot(stats,slot));
    return JSON.stringify(['AQR2',root,index,number,slot,side,tick,stats]).padEnd(newSize);
  }
  return JSON.stringify(['AQR1',root,index,number,slot,side,tick]).padEnd(oldSize);
}

export function selection(model,index,slot,tick){
  const r=model.rounds[index],side=r?.roster.get(slot);
  requireBookmark(r&&!r.conflicts.has(slot)&&(side===2||side===3)&&
    Number.isSafeInteger(tick)&&tick>=playbackStart(r)&&tick<=r.End);
  return {index,number:r.Number,slot,side,tick};
}

export function verifySelection(model,mark){
  const expected=selection(model,mark.index,mark.slot,mark.tick);
  requireBookmark(expected.side===mark.side&&expected.number===mark.number);
}

export async function saveReplay({root,blob},mark){
  const data=bytes.encode(fields(root,mark));
  return new Blob([data,await digest(data),blob],{type:'application/octet-stream'});
}

export async function splitReplay(file){
  requireBookmark(file.size>oldSize+64&&file.size<=newSize+64+98304+513*132096);
  const data=new Uint8Array(await file.slice(0,newSize+64).arrayBuffer());
  const prefix=text.decode(data.subarray(0,8))==='["AQR2",'?newSize:oldSize,header=prefix+64;
  requireBookmark(file.size>header);
  const raw=data.subarray(0,prefix);
  requireBookmark(await digest(raw)===text.decode(data.subarray(prefix,header)));
  const value=text.decode(raw);
  const [,root,index,number,slot,side,tick,stats]=JSON.parse(value);
  const mark={index,number,slot,side,tick};
  if(prefix===newSize)mark.stats=stats;
  requireBookmark(value===fields(root,mark));
  return {root,mark,blob:file.slice(header)};
}
