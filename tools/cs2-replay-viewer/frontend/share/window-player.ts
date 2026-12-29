import {fromBinary} from '@bufbuild/protobuf';
import {ReplayDataSchema,type PlayerFrame} from '$lib/types/replay/replay_pb';
import {inspect,verifyPart,windowIndex,type Manifest} from '../../share/windows.mjs';
import {receive} from './transfer';

export async function windowPlayer(bytes:Uint8Array,token:string,lifetime:AbortSignal){
  if(bytes.length>98304)throw Error('Слишком большой индекс.');
  const m:Manifest=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(bytes));
  inspect(m);
  async function part(i:number,signal:AbortSignal){
    const response=await receive(token,`window/${i}`,AbortSignal.any([signal,AbortSignal.timeout(30000)]));
    const data=await verifyPart(m,i,response);
    signal.throwIfAborted();
    return fromBinary(ReplayDataSchema,data,{readUnknownFields:false});
  }
  const replay=await part(0,lifetime);
  let index=0,cache=new Map<number,PlayerFrame[]>();
  const locate=(t:number)=>windowIndex(m.parts,t);
  async function load(tick:number,signal:AbortSignal){
    const target=locate(tick);
    const next=new Map<number,PlayerFrame[]>();
    for(let i=Math.max(1,target-1);i<=Math.min(m.parts.length-1,target+1);i++){
      signal.throwIfAborted();
      next.set(i,cache.get(i)??(await part(i,signal)).frames);
    }
    signal.throwIfAborted();
    cache=next;index=target;replay.frames=Array.from(next.values()).flat();
  }
  await load(replay.rounds[0].startTick,lifetime);
  const bounds=m.parts.slice(1).map(p=>p.slice(7) as number[]);
  const extent=[Math.min(...bounds.map(b=>b[0])),Math.max(...bounds.map(b=>b[1])),
    Math.min(...bounds.map(b=>b[2])),Math.max(...bounds.map(b=>b[3]))];
  return {replay,extent,load,contains:(t:number)=>locate(t)===index};
}
