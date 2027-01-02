import {splitSheet,checkSheet} from './summary.mjs';
import {checkSnapshot} from './snapshot.mjs';
import {indexReport} from './model.mjs';
import {splitReplay} from './resume.mjs';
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
  const {frames,events,hashes,pose,hud,meta}=await decode(manifest,stats,i=>chunks[i],true);
  const blob=new Blob([index,...chunks],{type:'application/octet-stream'});
  return {frames,pose,hud,verifiedCount:meta.Players.length,archive:{blob,root:await digest(index),index:index.length,
    sha:await digest(new Uint8Array(await blob.arrayBuffer())),parts:chunks.length,
    rawRoot:await digest(new TextEncoder().encode(hashes.join(''))),...events,...stats}};
}

async function decode(manifest,stats,read,direct=false,checkAssists=false){
  const frames=new ArrayBuffer(stats.frames*20),view=new DataView(frames);
  const hashes=[],pose=new Float32Array(stats.frames*8);
  let at=0,events,meta,hud;
  for(let i=0;i<manifest.parts.length;i++){
    const raw=await verifyPart(manifest,i,await read(i));
    hashes.push(await digest(raw));
    const data=fromBinary(ReplayDataSchema,raw,{readUnknownFields:false});
    if(!i){
      hud={kills:data.kills.map(k=>({tick:k.tick,by:Number(k.killerSteamId),victim:Number(k.victimSteamId),
        ...((k.victimX||k.victimY)&&Number.isFinite(k.victimX)&&Number.isFinite(k.victimY)?
          {victimX:k.victimX,victimY:k.victimY}:{}),
        ...(direct||checkAssists?{assist:Number(k.assisterSteamId)}:{})})),
        bombs:data.bombs.map(({tick,eventType,playerSteamId,hasKit})=>({tick,eventType,
          ...(direct?{by:Number(playerSteamId),kit:hasKit}:{})}))};
      events={kills:data.kills.length,bombs:data.bombs.length,rounds:data.rounds.length};
      if(!data.rounds.length||data.rounds.length>100)throw Error('rounds');
      meta={Map:data.header.mapName,Rate:data.header.tickRate,
        Players:data.players.map(p=>({Name:p.name})),
        Rounds:data.rounds.map(r=>({Number:r.roundNumber,Start:r.startTick,End:r.endTick,
          Live:r.freezetimeEndTick,Winner:r.winnerTeam}))};
      continue;
    }
    for(const f of data.frames){
      view.setUint32(at,f.tick,true);
      view.setFloat32(at+4,f.x,true);view.setFloat32(at+8,f.y,true);view.setFloat32(at+12,f.z,true);
      view.setUint8(at+16,Number(f.steamId));view.setUint8(at+17,f.team);view.setUint8(at+18,+f.isAlive);
      const off=at/20*8;
      pose[off]=f.yaw;pose[off+1]=f.pitch;
      pose[off+2]=f.eyeX;pose[off+3]=f.eyeY;pose[off+4]=f.eyeZ;
      pose[off+5]=+f.hasEyePosition+2*Number(f.isDucking);
      // Only expose a positive recorded HP sample to the direct DEM report.
      if(f.isAlive&&f.health>0&&f.health<=100)pose[off+5]+=4*f.health;
      pose[off+6]=f.velocityX;pose[off+7]=f.velocityY;
      at+=20;
    }
  }
  if(at!==frames.byteLength)throw Error('frames');
  return {meta,frames,events,hashes,pose,hud};
}

// Canonical v2 has one JSON object with flat ASCII strings and nested arrays.
// Its first closing brace is the boundary. Never guess a boundary from gzip.
export async function reopen(file,progress=()=>{},bookmarked=false){
  const saved=bookmarked&&/\.aqsummary$/i.test(file.name)?await splitSheet(file):null;
  if(saved)file=saved.replay;
  const entry=bookmarked?await splitReplay(file):null;
  if(entry)file=entry.blob;
  const maxIndex=98304;
  if(!Number.isSafeInteger(file.size)||file.size<2||file.size>maxIndex+513*132096)throw Error('size');
  async function slice(start,n){
    const bytes=new Uint8Array(await file.slice(start,start+n).arrayBuffer());
    if(bytes.length!==n)throw Error('short');
    return bytes;
  }
  const prefix=await slice(0,Math.min(file.size,maxIndex));
  let offset=prefix.indexOf(125)+1;
  if(!offset)throw Error('index');
  const index=prefix.subarray(0,offset);
  const text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(index);
  const m=JSON.parse(text);
  if(JSON.stringify({v:m.v,meta:m.meta,parts:m.parts})!==text)throw Error('canonical');
  const stats=inspect(m);
  const reopened=await digest(index);
  if(entry&&entry.root!==reopened)throw Error('different replay');
  if(stats.frames>800000||offset+stats.bytes!==file.size)throw Error('size');
  const {meta,frames,pose,hud}=await decode(m,stats,async i=>{
    const bytes=await slice(offset,m.parts[i][1]);
    offset+=bytes.length;
    progress(Math.floor(100*i/m.parts.length));
    return bytes;
  },false,!!saved||!!entry?.mark.stats);
  if(saved){
    if(entry.mark.stats)throw Error('summary');
    const model=indexReport(meta,frames,null,null,hud.bombs);
    checkSheet(saved.sheet,meta,model,hud.kills,entry.mark);
    entry.mark.sheet=saved.sheet;
    for(const k of hud.kills)delete k.assist;
  }
  if(entry?.mark.stats){
    const model=indexReport(meta,frames,null,null,hud.bombs);
    checkSnapshot(entry.mark,meta,model,hud.kills);
    for(const k of hud.kills)delete k.assist;
  }
  return {meta,frames,pose,hud,reopened,mark:entry?.mark,copy:file.slice(0)};
}

export {localGear} from './local-gear.mjs';
