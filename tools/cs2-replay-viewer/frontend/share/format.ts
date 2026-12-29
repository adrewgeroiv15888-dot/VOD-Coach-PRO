// Only operator-reviewed, self-contained GLB files. This is not a sandbox for untrusted models.
export function checkScene(bytes:Uint8Array){
  const v=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);
  const fail=()=>{throw Error('Нужна отдельная проверенная сцена GLB 2 без внешних ресурсов.')};
  if(bytes.length<28||bytes.length>128*1048576||v.getUint32(0,true)!==0x46546c67||
     v.getUint32(4,true)!==2||v.getUint32(8,true)!==bytes.length||v.getUint32(16,true)!==0x4e4f534a)fail();
  const end=20+v.getUint32(12,true);
  if(end>8*1048576||end+8>=bytes.length||v.getUint32(end+4,true)!==0x004e4942||
     end+8+v.getUint32(end,true)!==bytes.length)fail();
  const gltf=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(bytes.subarray(20,end)),(key,value)=>{
    if(key==='uri'||key==='extensions'||key==='__proto__')fail();
    return value;
  });
  if(gltf.asset?.version!=='2.0'||!gltf.meshes?.length||gltf.buffers?.length!==1||
     (gltf.images||[]).some((i:{bufferView?:number})=>!Number.isInteger(i.bufferView)))fail();
}
