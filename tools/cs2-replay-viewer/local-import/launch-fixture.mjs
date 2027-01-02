// Synthetic two-round file for the packaged browser smoke. No match inputs.
import {create,toBinary} from '@bufbuild/protobuf';
import {ReplayDataSchema} from '../src/lib/types/replay/replay_pb.ts';
import {pack} from '../share/windows.mjs';
import {saveSheet} from './summary.mjs';
import {saveReplay} from './resume.mjs';
import {rootOf} from '../share/windows.mjs';
const snapshot=process.argv.includes('--snapshot');
const players=Array.from({length:10},(_,i)=>({steamId:BigInt(i+1),name:'Игрок '+(i+1),team:i<5?2:3}));
const rounds=[1,2].map(n=>({roundNumber:n,winnerTeam:3,startTick:1+(n-1)*128,freezetimeEndTick:17+(n-1)*128,endTick:n*128}));
const frames=Array.from({length:64},(_,i)=>players.map(({steamId,team},j)=>({
  steamId,team,tick:1+i*4,isAlive:!(j===6&&i>=45),x:30*j+1,y:2*i+1,z:1,health:100
}))).flat();
const {manifest,chunks}=await pack(toBinary(ReplayDataSchema,create(ReplayDataSchema,{
  header:{mapName:'de_fixture',tickRate:64,totalTicks:256},players,rounds,frames,kills:[{tick:180,killerSteamId:3n,victimSteamId:7n}]
})));
const blob=new Blob([JSON.stringify(manifest),...chunks]);
const source={blob,root:await rootOf(manifest)},mark={index:1,number:2,slot:3,side:2,tick:163};
const result=process.argv.includes('--sheet')?await saveSheet(source,mark,[2,0,
  players.map((_,i)=>[i+1,'11',2,+(i===2),+(i===6),0,i===2?100:null,i===6?1:2])]):
  snapshot?await saveReplay(source,{...mark,stats:[3,2,2,0,1,0,0,100,2]}):blob;
process.stdout.write(Buffer.from(await result.arrayBuffer()));
