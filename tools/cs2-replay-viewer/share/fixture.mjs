// Synthetic only. Run outside static hosting, seed only a disposable local D1/R2.
import {create,toBinary} from '@bufbuild/protobuf';
import {ReplayDataSchema} from '../src/lib/types/replay/replay_pb.ts';
import {sanitize} from './sanitize.mjs';
import {createHash,randomBytes} from 'node:crypto';
import {mkdtempSync,writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
const dir=mkdtempSync(join(tmpdir(),'zequant-'));
const write=(name,data)=>writeFileSync(join(dir,name),data,{mode:0o600,flag:'wx'});
const hash=x=>createHash('sha256').update(x).digest('hex');
const bin=Buffer.from(new Float32Array([-15,0,-15,15,0,-15,15,0,15,-15,0,-15,15,0,15,-15,0,15]).buffer);
const json=JSON.stringify({asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],
 meshes:[{primitives:[{attributes:{POSITION:0},material:0}]}],materials:[{doubleSided:true}],
 buffers:[{byteLength:bin.length}],bufferViews:[{buffer:0,byteLength:bin.length}],
 accessors:[{bufferView:0,componentType:5126,count:6,type:'VEC3',min:[-15,0,-15],max:[15,0,15]}]});
const text=Buffer.from(json.padEnd(Math.ceil(json.length/4)*4));
const words=(...numbers)=>Buffer.from(new Uint32Array(numbers).buffer);
const scene=Buffer.concat([words(0x46546c67,2,28+text.length+bin.length,text.length,0x4e4f534a),text,words(bin.length,0x004e4942),bin]);
write('fixture.glb',scene);
write('hash',hash(scene));
const map='de_fixture';
const players=[{steamId:101n},{steamId:202n}];
const frames=[];
const windows=process.argv.includes('--windows');
const end=windows?16000:385;
for(let tick=1;tick<=end;tick+=windows?1:4)players.forEach(({steamId},i)=>frames.push({
 steamId,tick,team:i+2,isAlive:true,x:windows?Math.sin(tick)*120:tick-180,y:i?80:-80,z:1,health:100
}));
write('fixture.zqr',sanitize(toBinary(ReplayDataSchema,create(ReplayDataSchema,{
 header:{mapName:map,tickRate:64},players,frames,
 rounds:[{roundNumber:1,startTick:1,endTick:192},{roundNumber:2,startTick:193,endTick:end}]
})),map));
let sql="INSERT INTO scenes(map,hash,bytes) VALUES('de_fixture','"+hash(scene)+"',"+scene.length+");\n";
for(const uid of process.argv.includes('--assets-only')?[]:['one','two']){
 const code=randomBytes(32).toString('hex');
 write(uid,code);
 sql+="INSERT INTO owners(uid,login) VALUES('"+uid+"','"+hash(code)+"');\n";
}
write('seed.sql',sql);
console.log(dir);
