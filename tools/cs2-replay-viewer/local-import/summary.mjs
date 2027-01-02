// AQS1 is a display-only score sheet followed by an unchanged AQR1.
// SHA-256 detects corruption. It cannot identify the author or authenticate a DEM.
import {digest} from '../share/windows.mjs';
import {saveReplay} from './resume.mjs';
import {ratio} from './sources.mjs';

const header=4096, bookmark=224, max=98304+513*132096+320;
const encode=new TextEncoder(),decode=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true});
const count=(v,limit)=>Number.isSafeInteger(v)&&v>=0&&v<=limit;
function requireSheet(ok){if(!ok)throw Error('summary')}

export function checkSheet(sheet,meta,model,kills,mark){
  const rounds=model.rounds,n=rounds.length,length=meta.Players.length;
  requireSheet(Array.isArray(sheet)&&sheet.length===3&&length>=10&&length<=64&&n&&n<=100&&
    !model.scoreReason&&count(meta.Rate,1024)&&meta.Rate>0);
  const [ct,t,rows]=sheet;
  requireSheet(count(ct,n)&&count(t,n)&&ct+t===n&&model.score===ct+' : '+t&&
    Array.isArray(rows)&&rows.length===length&&Array.isArray(kills)&&kills.length<=8192);
  const totals=rows.map((row,i)=>{
    requireSheet(Array.isArray(row)&&row.length===8);
    const [id,mask,played,k,d,a,hp,kast]=row;
    requireSheet(id===i+1&&typeof mask==='string'&&mask.length===n&&!/[^01]/.test(mask)&&
      count(played,n)&&played>0&&played===mask.replaceAll('0','').length&&
      count(k,8192)&&count(d,8192)&&count(a,8192)&&
      (hp===null||count(hp,1e6))&&(kast===null||count(kast,played)));
    return [0,0,0];
  });
  if(mark)requireSheet(rows[mark.slot-1]?.[1][mark.index]==='1');
  for(const [i,r] of rounds.entries()){
    requireSheet(r.Number===i+1&&!r.conflicts.size&&r.Start<r.Live&&r.Live<r.End&&!r.outcomeConflict);
    const active=new Set(rows.filter(row=>row[1][i]==='1').map(row=>row[0]));
    const sides=[...active].map(id=>r.roster.get(id));
    requireSheet(active.size===10&&[2,3].every(side=>sides.filter(s=>s===side).length===5)&&
      model.confirmsAlive(r,r.Live,Math.min(r.End,r.Live+Math.floor(meta.Rate/4)),active));
  }
  // Compare only event counts. Repeated victims do not establish survival,
  // pawn ownership, trade credit or the validity of any saved percentage.
  for(const {tick,by,victim,assist} of kills){
    const i=rounds.findIndex(r=>tick>=r.Start&&tick<=r.End);
    if(i<0)continue;
    requireSheet(tick>=rounds[i].Live&&tick!==rounds[i+1]?.Start);
    for(const id of [by,victim,...(assist===0?[]:[assist])])
      requireSheet(count(id,length)&&id>0&&rows[id-1][1][i]==='1');
    if(by!==victim)totals[by-1][0]++;
    totals[victim-1][1]++;
    if(assist)totals[assist-1][2]++;
  }
  requireSheet(totals.every((row,i)=>row.every((v,j)=>rows[i][3+j]===v)));
}

export function makeSheet(meta,model,data,kills,archive){
  if(!model.direct||!model.verifiedRoster||model.scoreReason||!archive||archive.size+header+bookmark>max)return;
  const rows=data.players.map(p=>{
    const mask=data.lineup?meta.LineupV1[p.id-1].Sides.replace(/[23]/g,'1'):'1'.repeat(model.rounds.length);
    const adr=meta.Players[p.id-1].ADR,hp=Math.round(adr*p.played);
    return [p.id,mask,p.played,...p.stats.slice(0,3),hp/p.played===adr?hp:null,p.contributed??null];
  });
  const sheet=[...model.score.split(' : ').map(Number),rows];
  if(JSON.stringify(['AQS1','0'.repeat(64),sheet]).length>header-64)return;
  try{checkSheet(sheet,meta,model,kills);return sheet}catch{return undefined}
}

export function displayRows(sheet){
  return sheet[2].map(([id,,played,k,d,a,hp,kast])=>({id,played,stats:[k,d,a,
    hp===null?'—':ratio(hp,played),kast===null?'—':ratio(100*kast,played)+'%']}));
}

async function binding(file){
  return digest(new Uint8Array(await file.slice(0,bookmark).arrayBuffer()));
}
export async function saveSheet(source,mark,sheet){
  requireSheet(!mark.stats&&sheet[2][mark.slot-1]?.[1][mark.index]==='1');
  const replay=await saveReplay(source,mark);
  const json=JSON.stringify(['AQS1',await binding(replay),sheet]);
  const bytes=encode.encode(json.padEnd(header-64));
  requireSheet(bytes.length===header-64&&replay.size+header<=max);
  return new Blob([bytes,await digest(bytes),replay],{type:'application/octet-stream'});
}
export async function splitSheet(file){
  requireSheet(file.size>header+bookmark&&file.size<=max);
  const raw=new Uint8Array(await file.slice(0,header).arrayBuffer());
  const bytes=raw.subarray(0,header-64);
  requireSheet(await digest(bytes)===decode.decode(raw.subarray(header-64)));
  const text=decode.decode(bytes);
  requireSheet(/^\["AQS1","[0-9a-f]{64}",[\d\[\], "nul]+$/.test(text));
  let depth=0;
  for(const c of text){
    if(c==='[')requireSheet(++depth<=4);
    if(c===']')requireSheet(--depth>=0);
  }
  const replay=file.slice(header);
  const value=JSON.parse(text);
  requireSheet(Array.isArray(value)&&value.length===3&&value[0]==='AQS1'&&
    value[1]===await binding(replay)&&JSON.stringify(value).padEnd(header-64)===text);
  return {sheet:value[2],replay};
}
