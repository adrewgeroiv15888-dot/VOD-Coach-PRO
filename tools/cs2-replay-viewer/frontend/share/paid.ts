import {inspect,type Manifest} from '../../share/windows.mjs';

declare const __LATTICE__: false | {map:string;frames:number;root:string;file:string;size:number;index:number;scene:string;sceneBytes:number;count:number};
export const pin=typeof __LATTICE__!=='undefined'&&__LATTICE__;

export async function uploadFixture(file:File,signal:AbortSignal,
  hash:(data:Uint8Array<ArrayBuffer>)=>Promise<string>,
  post:(path:string,body?:BodyInit)=>Promise<any>,say:(s:string)=>void){
  const invalid=()=>new Error('Разрешён только неизменённый fixture.zq2 из комплекта v2.');
  if(!pin||file.name!=='fixture.zq2'||file.size!==pin.size)throw invalid();
  const bytes=new Uint8Array(await file.arrayBuffer());
  const index=bytes.subarray(0,pin.index);
  if(await hash(bytes)!==pin.file||await hash(index)!==pin.root)throw invalid();
  const manifest:Manifest=JSON.parse(new TextDecoder().decode(index));
  if(inspect(manifest).bytes!==bytes.length-index.length||manifest.parts.length!==pin.count)throw invalid();
  signal.throwIfAborted();
  const task=await post('windows',index);
  if(!/^[a-f0-9]{64}$/.test(task.id)||!Number.isInteger(task.done)||task.done<0||task.done>pin.count)throw invalid();
  let offset=pin.index;
  for(const [i,part] of manifest.parts.entries()){
    if(i>=task.done){
      // Sequential, <= 4 packets per second even on localhost. No automatic retries.
      await new Promise(resolve=>setTimeout(resolve,250));
      signal.throwIfAborted();
      say('Окно '+(i+1)+' из '+pin.count+' · прервите и выберите тот же файл для продолжения');
      await post(task.id+'/part/'+i,bytes.subarray(offset,offset+part[1]));
    }
    offset+=part[1];
  }
  await post(task.id+'/finish');
}
