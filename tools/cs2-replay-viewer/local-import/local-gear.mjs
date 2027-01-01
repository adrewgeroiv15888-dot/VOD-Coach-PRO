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
