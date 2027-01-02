// Direct import only. A group is meaningful only with its exact FireV1 row.
// Reject malformed layers as a whole; the independently checked centers remain.
export function firePoints(rows,encoded){
  if(!Array.isArray(rows)||rows.length>256||typeof encoded!=='string'||encoded.length>94900)return;
  try{
    const raw=atob(encoded);
    if(!raw||btoa(raw)!==encoded)return;
    const data=new DataView(Uint8Array.from(raw,c=>c.charCodeAt(0)).buffer);
    const groups=new Map();
    let at=0;
    const xyz=()=>Array.from({length:3},()=>{at+=4;return data.getFloat32(at-4,true)});
    while(at<data.byteLength){
      const index=data.getUint8(at++),count=data.getUint8(at++);
      const start=data.getUint32(at,true),end=data.getUint32(at+4,true);at+=8;
      if(!count||count>16||groups.has(index)||!Array.isArray(rows[index])||
         ![start,end,...xyz()].every((v,j)=>v===rows[index][j]))return;
      const points=[];
      for(let i=0;i<count;i++){
        const from=start+data.getUint16(at,true),until=start+data.getUint16(at+2,true);at+=4;
        const [x,y,z]=xyz();
        if(from>=until||until>end||![x,y,z].every(v=>Number.isFinite(v)&&v!==0&&Math.abs(v)<=1e6))return;
        points.push({from,until,x,y,z});
      }
      let covered=start;
      for(const p of points.sort((a,b)=>a.from-b.from)){
        if(p.from>covered)return;
        covered=Math.max(covered,p.until);
      }
      if(covered!==end)return;
      groups.set(index,points);
    }
    return groups;
  }catch{return}
}

export function fireFrame(active,tick){
  return active?.map(event=>event.points?
    {...event,cells:event.points.filter(p=>p.from<=tick&&tick<p.until)}:event);
}
