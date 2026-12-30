// No file inputs. Rebuild under Node 24.22.3 (gzip implementation pinned by the resulting digest).
import {create,toBinary} from '@bufbuild/protobuf';
import {ReplayDataSchema} from '../../src/lib/types/replay/replay_pb.ts';
import {pack,digest,inspect} from '../windows.mjs';
import {writeFileSync} from 'node:fs';
import {join} from 'node:path';
const save=(name,data)=>writeFileSync(join(process.argv[2],name),data,{flag:'wx'});
// A floor and two low platforms, metres, generated here from scratch.
const vertices=[];
for(const [x,y,z,r] of [[0,0,0,16],[-8,.1,-7,1],[8,.1,7,1]]){
  vertices.push(x-r,y,z-r,x+r,y,z+r,x+r,y,z-r,x-r,y,z-r,x-r,y,z+r,x+r,y,z+r);
}
const bin=Buffer.from(new Float32Array(vertices).buffer);
const json=JSON.stringify({asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],
 meshes:[{primitives:[{attributes:{POSITION:0},material:0}]}],materials:[{doubleSided:true,
 pbrMetallicRoughness:{baseColorFactor:[.15,.28,.4,1],metallicFactor:0}}],
 buffers:[{byteLength:bin.length}],bufferViews:[{buffer:0,byteLength:bin.length}],
 accessors:[{bufferView:0,componentType:5126,count:vertices.length/3,type:'VEC3',min:[-16,0,-16],max:[16,.101,16]}]});
const text=Buffer.from(json.padEnd(Math.ceil(json.length/4)*4));
const words=(...numbers)=>Buffer.from(new Uint32Array(numbers).buffer);
const scene=Buffer.concat([words(0x46546c67,2,28+text.length+bin.length,text.length,0x4e4f534a),text,words(bin.length,0x004e4942),bin]);
const encode=o=>toBinary(ReplayDataSchema,create(ReplayDataSchema,o));
const map='de_lattice',samples=50643;
const players=Array.from({length:10},(_,i)=>({steamId:BigInt(i+1),name:'Игрок '+(i+1),team:i<5?2:3}));
const start=i=>1+4*Math.floor(samples*i/24);
const rounds=Array.from({length:24},(_,i)=>({roundNumber:i+1,startTick:start(i),
  freezetimeEndTick:start(i)+320,endTick:start(i+1)-1}));
const parts=[encode({header:{mapName:map,tickRate:64,totalTicks:samples*4},players,rounds})];
const wave=n=>Math.abs(n%1024-512)-256;
for(let j=0;j<samples;j+=200){
  const frames=[];
  for(let n=j;n<Math.min(samples,j+200);n++){
    for(let i=0;i<10;i++){
      const x=wave(n*3+i*107)+i*8,y=wave(n*2+i*173)-i*8;
      frames.push({steamId:players[i].steamId,tick:1+4*n,team:players[i].team,isAlive:true,
        x,y,z:1,yaw:(n+i*31)%360,pitch:2,health:100,armor:75,eyeX:x,eyeY:y,eyeZ:65,hasEyePosition:true,
        onGround:true,velocityX:16*(wave((n+1)*3+i*107)-wave(n*3+i*107)),
        velocityY:16*(wave((n+1)*2+i*173)-wave(n*2+i*173)),magazine:30,reserve:90});
    }
  }
  parts.push(encode({frames}));
}
const {manifest,chunks}=await pack(Buffer.concat(parts));
const index=Buffer.from(JSON.stringify(manifest)),file=Buffer.concat([index,...chunks]);
const pin={map,root:await digest(index),index:index.length,file:await digest(file),size:file.length,
  scene:await digest(scene),sceneBytes:scene.length,count:chunks.length,...inspect(manifest)};
console.log(pin);
save('fixture.zq2',file);save('fixture.glb',scene);
save('pin.json',JSON.stringify(pin,null,2)+'\n');
