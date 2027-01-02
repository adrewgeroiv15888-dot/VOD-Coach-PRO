// Bundle helper. Never store credentials under the static assets directory.
import {randomBytes,createHash} from 'node:crypto';
import {mkdtempSync,writeFileSync,readFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import assert from 'node:assert/strict';
const dir=mkdtempSync(join(tmpdir(),'zequant-stage-'));
const write=(name,data)=>writeFileSync(join(dir,name),data,{mode:0o600,flag:'wx'});
const hash=x=>createHash('sha256').update(x).digest('hex');
const scene=readFileSync('fixture.glb'),pb=readFileSync('fixture.zqr');
assert.equal(hash(pb),'328b40a9d3e65c02554765cd9193c40b2b893545a38ba28ba1980a70891271ce');
assert.equal(hash(scene),'1f6c25df9cdd258b43d8b9f46db4b073b5077b927b4c5914e985d0f783998ac3');
write('fixture.zqr',pb);
write('hash',hash(scene));
let sql="INSERT INTO scenes(map,hash,bytes) VALUES('de_fixture','"+hash(scene)+"',"+scene.length+");\n";
for(const uid of ['one','two']){
  const code=randomBytes(32).toString('hex');
  write(uid,code);
  sql+="INSERT INTO owners(uid,login) VALUES('"+uid+"','"+hash(code)+"');\n";
}
write('seed.sql',sql);
console.log(dir);
