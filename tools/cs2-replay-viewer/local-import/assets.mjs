import {weapons} from './local-gear.mjs';
import {digest} from '../share/windows.mjs';
export const shotRole='glock_shoot1_v1';
const roles=new Set([shotRole,'map','ct','t','step_pcm_v1','glock02_pcm_v1',...weapons.slice(1).flatMap(n=>[n,n+'_arms',n+'_idle'])]);
const MiB=1048576;
const check=ok=>{if(!ok)throw Error('Проверьте карту, версию и целостность локального пакета.')};
const uint=(n,max)=>Number.isSafeInteger(n)&&n>=0&&n<=max;
const decoder=new TextDecoder('utf-8',{fatal:true});
export async function plan(file,map){
  check(/^de_[a-z0-9_]{2,40}$/.test(map)&&file.size>4096&&file.size<=384*MiB);
  const text=decoder.decode(await file.slice(0,4096).arrayBuffer());
  const [version,name,parts]=JSON.parse(text);
  check(version===1&&name===map&&Array.isArray(parts)&&parts.length<=roles.size&&parts[0]?.[0]==='map');
  check(JSON.stringify([1,map,parts]).padEnd(4096)===text);
  let offset=4096;
  const seen=new Set(),result=[];
  for(const tuple of parts){
    const [role,size,sha]=tuple;
    check(tuple.length===3&&roles.has(role)&&!seen.has(role)&&
      uint(size,role.endsWith('_pcm_v1')?384044:(role===shotRole||role.endsWith('_idle'))?131072:(role==='map'?256:64)*MiB)&&size>32&&typeof sha==='string'&&/^[a-f0-9]{64}$/.test(sha));
    seen.add(role);
    result.push({role,sha,blob:file.slice(offset,offset+size)});
    offset+=size;
  }
  for(const name of weapons.slice(1)){
    check(seen.has(name)===seen.has(name+'_idle')&&seen.has(name)===seen.has(name+'_arms'));
  }
  if(seen.has(shotRole)){
    const shot=result.find(p=>p.role===shotRole);
    const parts=['pist_glock18','pist_glock18_arms','pist_glock18_idle'].map(r=>result.find(p=>p.role===r));
    check(parts.every(Boolean)&&shot.blob.size+parts[2].blob.size<=131072);
    shot.binding=parts.map(p=>p.sha);
  }
  check(offset===file.size);
  return result;
}

// Only for trusted local desktop exports, not a sandbox for third-party glTF.
export async function validated({role,sha,blob,binding}){
  const bytes=new Uint8Array(await blob.arrayBuffer());
  check(await digest(bytes)===sha);
  if(role===shotRole){
    const data=JSON.parse(decoder.decode(bytes));
    check(Array.isArray(data)&&data.length===4);
    const [source,hashes,duration,frames]=data;
    check(source==='animation/anims/viewmodel/pistol/pistol_glock18/shoot1_glock.vnmclip_c'&&
      binding?.length===3&&Array.isArray(hashes)&&hashes.length===3&&hashes.every((v,i)=>v===binding[i])&&
      Number.isFinite(duration)&&duration>0&&duration<=2&&Array.isArray(frames)&&frames.length>=2&&frames.length<=64);
    for(const f of frames){
      check(Array.isArray(f)&&f.length===frames[0].length&&f.length>=7&&f.length<=512*7&&f.length%7===0&&
        f.every(v=>Number.isFinite(v)&&Math.abs(v)<10000));
      for(let i=0;i<f.length;i+=7)check(Math.hypot(...f.slice(i+3,i+7))>1e-4);
    }
    return {duration,frames};
  }
  if(role==='step_pcm_v1'||role==='glock02_pcm_v1'){
    const v=new DataView(bytes.buffer),u=i=>v.getUint32(i,true),h=i=>v.getUint16(i,true);
    const rate=u(24),channels=h(22),width=2*channels;
    check(u(0)===0x46464952&&u(4)===bytes.length-8&&u(8)===0x45564157&&u(12)===0x20746d66&&
      u(16)===16&&h(20)===1&&(channels===1||channels===2)&&rate>=8000&&rate<=96000&&
      u(28)===rate*width&&h(32)===width&&h(34)===16&&u(36)===0x61746164&&
      u(40)===bytes.length-44&&u(40)>0&&u(40)%width===0&&u(40)<=rate*width*(role==='step_pcm_v1'?1:6)&&u(40)<=384000);
    return {rate,channels,pcm:new DataView(bytes.buffer,44)};
  }
  if(role.endsWith('_idle')){
    const pose=JSON.parse(decoder.decode(bytes));
    const name=role.slice(0,-5),extended=weapons.indexOf(name)>=3;
    check(Array.isArray(pose)&&(extended?pose.length===3&&pose[2]===name:pose.length===2));
    const [names,frame]=pose;
    check(Array.isArray(names)&&names.length>0&&names.length<=512&&new Set(names).size===names.length&&
      names.every(n=>typeof n==='string'&&n.length<=120)&&Array.isArray(frame)&&frame.length===7*names.length&&
      frame.every(n=>Number.isFinite(n)&&Math.abs(n)<10000));
    if(extended)check(names.every((n,i)=>n.length&&Math.hypot(...frame.slice(i*7+3,i*7+7))>1e-4));
    return {names,frame};
  }
  const v=new DataView(bytes.buffer),u=i=>v.getUint32(i,true);
  check(u(0)===0x46546c67&&u(4)===2&&u(8)===bytes.length&&u(16)===0x4e4f534a);
  const end=20+u(12),base=end+8;
  check(u(12)<=8*MiB&&base<bytes.length&&u(end+4)===0x004e4942&&base+u(end)===bytes.length);
  const doc=JSON.parse(decoder.decode(bytes.subarray(20,end)),(k,x)=>{
    check(!['uri','extensions','extensionsUsed','extensionsRequired','__proto__','constructor','prototype','sparse','targets','extras'].includes(k));
    if(typeof x==='number')check(Number.isFinite(x));
    return x;
  });
  const agent=role!=='map';
  check(doc.asset?.version==='2.0'&&doc.buffers.length===1&&doc.buffers[0].byteLength===u(end));
  for(const key of ['nodes','scenes','meshes','bufferViews','accessors','animations','images','textures','materials','skins']){
    check(doc[key]===undefined||Array.isArray(doc[key]));
  }
  check(doc.scenes.length===1&&doc.nodes.length<=(agent?512:16000)&&doc.meshes.length>0&&
    doc.meshes.length<=(agent?128:16000)&&doc.bufferViews.length<=40000&&doc.accessors.length<=40000&&
    (doc.images?.length||0)<=512&&(doc.textures?.length||0)<=512&&(doc.materials?.length||0)<=4096);
  for(const b of doc.bufferViews){
    check(b.buffer===0&&uint(b.byteOffset??0,u(end))&&uint(b.byteLength,u(end)-(b.byteOffset??0))&&
      uint(b.byteStride??0,252));
  }
  let total=0;
  for(const a of doc.accessors){
    const b=doc.bufferViews[a.bufferView];
    const unit=({SCALAR:1,VEC2:2,VEC3:3,VEC4:4,MAT4:16})[a.type]*({5120:1,5121:1,5122:2,5123:2,5125:4,5126:4})[a.componentType];
    check(uint(a.bufferView,doc.bufferViews.length-1)&&unit>0&&uint(a.count,5000000)&&a.count>0&&
      uint(a.byteOffset??0,b.byteLength)&&(b.byteStride||unit)>=unit&&
      (a.byteOffset??0)+(b.byteStride||unit)*(a.count-1)+unit<=b.byteLength);
    total+=a.count*unit;
  }
  check(total<=(agent?48:320)*MiB);
  let pixels=0;
  for(const image of doc.images||[]){
    check(image.mimeType==='image/png'&&uint(image.bufferView,doc.bufferViews.length-1));
    const b=doc.bufferViews[image.bufferView],at=base+(b.byteOffset??0);
    check(b.byteLength>=33&&b.byteLength<=24*MiB&&v.getUint32(at)===0x89504e47&&
      v.getUint32(at+4)===0x0d0a1a0a&&v.getUint32(at+12)===0x49484452);
    const w=v.getUint32(at+16),h=v.getUint32(at+20);
    check(w&&h&&w<=4096&&h<=4096);
    pixels+=w*h;
  }
  check(pixels<=(role==='pist_deagle'?56:agent?48:96)*MiB);
  const visited=new Set();
  let draws=0,vertices=0;
  function walk(id,depth){
    check(depth<=64&&uint(id,doc.nodes.length-1)&&!visited.has(id));visited.add(id);
    const node=doc.nodes[id];
    if(node.mesh!=null){
      check(uint(node.mesh,doc.meshes.length-1));
      for(const prim of doc.meshes[node.mesh].primitives){
        check(++draws<=(agent?256:20000));
        vertices+=doc.accessors[prim.indices??prim.attributes.POSITION].count;
      }
    }
    for(const child of node.children||[])walk(child,depth+1);
  }
  for(const root of doc.scenes[0].nodes)walk(root,0);
  check(draws>0&&vertices<=(agent?1000000:40000000));
  let channels=0;
  check((doc.animations?.length||0)<=(agent?128:0)&&(doc.skins?.length||0)<=(agent?16:0));
  for(const skin of doc.skins||[])check(skin.joints.length<=512);
  for(const anim of doc.animations||[]){
    channels+=anim.channels.length;
    check(channels<=20000&&anim.samplers.length<=2048);
  }
  return {buffer:bytes.buffer,draws,pixels,total,vertices,materials:doc.materials?.length||0};
}
