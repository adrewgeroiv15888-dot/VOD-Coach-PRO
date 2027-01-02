import {latestFrameIndex,holdsPose} from '../src/lib/replay/index.ts';
// Private localPoses tags. Index 0 deliberately has no compatible model.
export const weapons=['','snip_awp','pist_deagle','pist_glock18','pist_usp_silencer'];
export const labels=['','AWP','Desert Eagle','Glock-18','USP-S'];

// Clean sorts participants within each tick. Join local tags by tick and slot,
// never by archive offset alone. Nothing here enters the ZQ2 blob.
export function localGear(raw,tags,clean){
  if(!(tags instanceof Uint8Array)||raw.byteLength!==clean.byteLength||tags.length*20!==raw.byteLength)return;
  const a=new DataView(raw),b=new DataView(clean),out=new Uint8Array(tags.length);
  const slots=new Uint8Array(65);
  for(let i=0;i<tags.length;){
    const tick=a.getUint32(i*20,true);
    let j=i;
    while(j<tags.length&&a.getUint32(j*20,true)===tick){
      const id=a.getUint8(j*20+16);
      if(!id||id>64||slots[id]||tags[j]>=weapons.length)return;
      slots[id]=tags[j++]+1;
    }
    for(;i<j;i++){
      const id=b.getUint8(i*20+16);
      if(!slots[id]||b.getUint32(i*20,true)!==tick)return;
      out[i]=slots[id]-1;slots[id]=0;
    }
  }
  return out;
}

// Absolute replay time. A sampled pose cannot backdate a shot or bridge a
// missing sample, weapon change, death, or new life.
export function glockAge({shots,samples,rate,tick,startTick,endTick},id,duration){
  if(!shots?.length||!(rate>0)||tick>endTick)return;
  const shot=shots[latestFrameIndex(shots,tick)],list=samples.get(id);
  if(!shot?.glock||shot.player!==id||shot.tick<=startTick||!list)return;
  const age=(tick-shot.tick)/rate;
  if(!(age>=0&&age<duration))return;
  const i=latestFrameIndex(list,shot.tick),last=latestFrameIndex(list,tick);
  if(i<0||list[i].tick!==shot.tick||list[i-1]?.tick===shot.tick)return;
  const step=Math.max(1,Math.round(rate/16));
  if(tick-list[last].tick>=step)return;
  for(let j=i;j<=last;j++){
    const f=list[j];
    if(!f.isAlive||f.gear!==3||!f.eye)return;
    if(j>i&&(f.tick-list[j-1].tick>step||holdsPose(list[j-1],f,rate)))return;
  }
  return age;
}
