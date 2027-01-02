// Dedicated origin only. Access must also protect the entire host at the edge.
import {authenticated} from '../share/access-jwt.mjs';

const hex=async bytes=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),
  b=>b.toString(16).padStart(2,'0')).join('');
const headers={
  'Cache-Control':'private, no-store, no-transform',
  'Content-Security-Policy':"default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
  'Referrer-Policy':'no-referrer',
  'X-Content-Type-Options':'nosniff',
  'X-Frame-Options':'DENY',
  'Cross-Origin-Resource-Policy':'same-origin',
  'Cross-Origin-Opener-Policy':'same-origin',
  'Permissions-Policy':'camera=(), microphone=(), geolocation=()',
  'X-DNS-Prefetch-Control':'off'
};
const deny=status=>new Response(null,{status,headers});

async function allowed(req,env){
  if(!/^[a-f0-9]{64}$/.test(env.SUBJECT_SHA256)||!await authenticated(req,env))return false;
  // Read only the subject of the exact assertion verified above. No email or role headers.
  const payload=req.headers.get('Cf-Access-Jwt-Assertion').split('.')[1];
  const raw=Uint8Array.from(atob(payload.replaceAll('-','+').replaceAll('_','/')),c=>c.charCodeAt(0));
  const {sub}=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(raw));
  return await hex(new TextEncoder().encode(sub))===env.SUBJECT_SHA256;
}

async function checkedAsset(binding,pin){
  // Never forward the incoming URL, headers, credentials, range or body to Assets.
  const res=await binding.fetch(new Request('https://assets.invalid/shell.bin',{redirect:'manual'}));
  if(res.status!==200||res.redirected||res.headers.has('Content-Range')||
    (res.headers.has('Content-Length')&&res.headers.get('Content-Length')!==String(pin.size)))throw Error();
  const bytes=new Uint8Array(pin.size),reader=res.body.getReader();
  let at=0;
  try{
    for(;;){
      const {done,value}=await reader.read();
      if(done)break;
      if(at+value.length>bytes.length)throw Error();
      bytes.set(value,at);at+=value.length;
    }
  }finally{await reader.cancel()}
  if(at!==bytes.length||await hex(bytes)!==pin.sha256)throw Error();
  return bytes;
}

export async function gate(req,env,pin){
  try{
    const host=env.REPLAY_HOST;
    if(typeof host!=='string'||!/^(?:[a-z0-9-]+\.)+[a-z]{2,63}$/.test(host)||
      req.url!=='https://'+host+'/'||req.headers.get('Host')!==host||
      !['GET','HEAD'].includes(req.method)||req.body!==null||req.headers.has('Range')||
      req.headers.has('Transfer-Encoding')||!['0',null].includes(req.headers.get('Content-Length'))||
      !await allowed(req,env))return deny(403);
    const bytes=await checkedAsset(env.ASSETS,pin);
    return new Response(req.method==='HEAD'?null:bytes,{headers:{...headers,
      'Content-Type':'text/html; charset=utf-8',
      'Content-Security-Policy':pin.csp+"; frame-ancestors 'none'; object-src 'none'",
    }});
  }catch{return deny(503)}
}
