// Test process only. No disk credentials, no real issuer, never staged.
import {generateKeyPairSync,createHash,sign,randomBytes} from 'node:crypto';
export const sha=bytes=>createHash('sha256').update(bytes).digest('hex');
export function fixture(){
  const {publicKey,privateKey}=generateKeyPairSync('rsa',{modulusLength:2048});
  const key={...publicKey.export({format:'jwk'}),kid:'fixture',alg:'RS256'};
  const env={REPLAY_HOST:'replay.invalid',ACCESS_ISSUER:'https://fixture.cloudflareaccess.com',
    ACCESS_AUD:randomBytes(32).toString('hex'),ACCESS_PUBLIC_KEYS:JSON.stringify([key]),
    SUBJECT_SHA256:sha('test-owner')};
  const encode=value=>Buffer.from(JSON.stringify(value)).toString('base64url');
  const now=Math.floor(Date.now()/1000);
  function token(overrides={}){
    const data=encode({kid:key.kid,alg:key.alg})+'.'+encode({type:'app',sub:'test-owner',
      aud:[env.ACCESS_AUD],iss:env.ACCESS_ISSUER,iat:now-5,exp:now+120,...overrides});
    return data+'.'+sign('RSA-SHA256',Buffer.from(data),privateKey).toString('base64url');
  }
  return {env,owner:token(),guest:token({sub:'test-guest'}),expired:token({exp:now-1}),
    wrongAudience:token({aud:['0'.repeat(64)]}),future:token({nbf:now+90}),wrongIssuer:token({iss:'https://other.invalid'})};
}
