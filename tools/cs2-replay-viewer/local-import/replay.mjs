import {pack,inspect,digest,verifyPart} from '../share/windows.mjs';
import {fromBinary} from '@bufbuild/protobuf';
import {ReplayDataSchema} from '../src/lib/types/replay/replay_pb.ts';

// Re-read every compressed packet before offering a download. Retain only the
// projection needed by the two views, never the whole decoded object graph.
export async function replay(clean,expected){
  const {manifest,chunks}=await pack(clean);
  const stats=inspect(manifest);
  const index=new TextEncoder().encode(JSON.stringify(manifest));
  if(index.length>98304||stats.frames!==expected)throw Error('index');
  const frames=new ArrayBuffer(stats.frames*20),view=new DataView(frames);
  const hashes=[];
  let at=0,events;
  for(let i=0;i<chunks.length;i++){
    const raw=await verifyPart(manifest,i,chunks[i]);
    hashes.push(await digest(raw));
    const data=fromBinary(ReplayDataSchema,raw,{readUnknownFields:false});
    if(!i){
      events={kills:data.kills.length,bombs:data.bombs.length,rounds:data.rounds.length};
      continue;
    }
    for(const f of data.frames){
      view.setUint32(at,f.tick,true);
      view.setFloat32(at+4,f.x,true);view.setFloat32(at+8,f.y,true);view.setFloat32(at+12,f.z,true);
      view.setUint8(at+16,Number(f.steamId));view.setUint8(at+17,f.team);view.setUint8(at+18,+f.isAlive);
      at+=20;
    }
  }
  if(at!==frames.byteLength)throw Error('frames');
  const blob=new Blob([index,...chunks],{type:'application/octet-stream'});
  return {frames,archive:{blob,root:await digest(index),index:index.length,
    sha:await digest(new Uint8Array(await blob.arrayBuffer())),parts:chunks.length,
    rawRoot:await digest(new TextEncoder().encode(hashes.join(''))),...events,...stats}};
}
