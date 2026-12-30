// Local test only. Generate ephemeral credentials outside the package. Never used by entry.mjs.
import {generateKeyPairSync,sign,randomBytes} from 'node:crypto';
import {writeFileSync,mkdtempSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
const dir=mkdtempSync(join(tmpdir(),'local-only-'));
const {publicKey,privateKey}=generateKeyPairSync('rsa',{modulusLength:2048});
const pub={...publicKey.export({format:'jwk'}),kid:'local',alg:'RS256'};
const iss='https://local-only.cloudflareaccess.com',aud=randomBytes(32).toString('hex');
const now=Math.floor(Date.now()/1000);
const b64=obj=>Buffer.from(JSON.stringify(obj)).toString('base64url');
const data=b64({kid:pub.kid,alg:pub.alg})+'.'+b64({iss,aud:[aud],iat:now,exp:now+3600,type:'app',sub:'test'});
const write=(k,v)=>writeFileSync(join(dir,k),v,{mode:0o600,flag:'wx'});
write('assertion',data+'.'+sign('RSA-SHA256',Buffer.from(data),privateKey).toString('base64url'));
write('vars','STAGE_HOST=127.0.0.1\nACCESS_ISSUER='+iss+'\nACCESS_AUD='+aud+"\nACCESS_PUBLIC_KEYS='"+JSON.stringify([pub])+"'\n");
console.log(dir);
