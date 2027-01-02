import {digest} from '../share/windows.mjs';
import {playbackStart} from './timeline.mjs';

// Local bookmark, not a signature. The canonical ZQ2 index binds every packet
// by size and SHA-256. The outer checksum binds that index to this selection.
const prefix=160,header=prefix+64;
const bytes=new TextEncoder(),text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true});
function requireBookmark(ok){if(!ok)throw Error('bookmark')}

function fields(root,{index,number,slot,side,tick}){
  requireBookmark(typeof root==='string'&&/^[a-f0-9]{64}$/.test(root)&&
    [index,number,slot,side,tick].every(Number.isSafeInteger)&&
    index>=0&&index<100&&number>0&&number<=0xffffffff&&slot>=1&&slot<=64&&
    (side===2||side===3)&&tick>=0&&tick<=0xffffffff);
  return JSON.stringify(['AQR1',root,index,number,slot,side,tick]).padEnd(prefix);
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
  requireBookmark(file.size>header&&file.size<=header+98304+513*132096);
  const data=new Uint8Array(await file.slice(0,header).arrayBuffer());
  const raw=data.subarray(0,prefix);
  requireBookmark(await digest(raw)===text.decode(data.subarray(prefix)));
  const value=text.decode(raw);
  const [,root,index,number,slot,side,tick]=JSON.parse(value);
  const mark={index,number,slot,side,tick};
  requireBookmark(value===fields(root,mark));
  return {root,mark,blob:file.slice(header)};
}
