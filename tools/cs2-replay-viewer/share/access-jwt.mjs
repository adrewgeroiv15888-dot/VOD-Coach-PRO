// Access must also protect the Worker at Cloudflare. Only operator-pinned
// public keys are accepted here. Never use a key or issuer supplied by a token.
function decode(s){
  if(!/^[a-zA-Z0-9_-]+$/.test(s))throw Error();
  return Uint8Array.from(atob(s.replaceAll('-','+').replaceAll('_','/')),c=>c.charCodeAt(0));
}
const parse=s=>JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(decode(s)));
export async function authenticated(req,env){
  try{
    const token=req.headers.get('Cf-Access-Jwt-Assertion');
    if(!token||token.length>8192||!/^https:\/\/[a-z0-9-]+\.cloudflareaccess\.com$/.test(env.ACCESS_ISSUER)||
       !/^[a-f0-9]{64}$/.test(env.ACCESS_AUD))return false;
    const sections=token.split('.');
    if(sections.length!==3)return false;
    const [head,payload,signature]=sections;
    const h=parse(head);
    if(h.alg!=='RS256'||typeof h.kid!=='string'||!h.kid||h.crit!==undefined||h.b64!==undefined)return false;
    const keys=JSON.parse(env.ACCESS_PUBLIC_KEYS);
    if(!Array.isArray(keys)||keys.length>2)return false;
    const pub=keys.find(k=>k.kid===h.kid&&k.kty==='RSA'&&!k.d&&k.alg==='RS256');
    if(!pub)return false;
    const key=await crypto.subtle.importKey('jwk',pub,{name:'RSASSA-PKCS1-v1_5',hash:'SHA-256'},false,['verify']);
    if(key.algorithm.modulusLength<2048||!await crypto.subtle.verify('RSASSA-PKCS1-v1_5',key,
      decode(signature),new TextEncoder().encode(head+'.'+payload)))return false;
    const c=parse(payload),now=Math.floor(Date.now()/1000);
    return c.iss===env.ACCESS_ISSUER&&Array.isArray(c.aud)&&c.aud.includes(env.ACCESS_AUD)&&
      c.type==='app'&&typeof c.sub==='string'&&c.sub.length>0&&
      Number.isSafeInteger(c.iat)&&c.iat<=now&&Number.isSafeInteger(c.exp)&&now<c.exp&&
      (c.nbf===undefined||(Number.isSafeInteger(c.nbf)&&c.nbf<=now));
  }catch{return false}
}
