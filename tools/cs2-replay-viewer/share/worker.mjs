import {access} from "./access.mjs";
const headers={
  'Cache-Control':'private, no-store',
  'Referrer-Policy':'no-referrer',
  'X-Content-Type-Options':'nosniff',
  'Cross-Origin-Resource-Policy':'same-origin',
  'Content-Security-Policy':"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self' blob:; img-src blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
};
const error=status=>new Response(null,{status,headers});
const grantSQL=`UPDATE grants SET remaining=remaining-1
 WHERE digest=? AND expires>unixepoch() AND revoked=0 AND remaining>0 RETURNING replay,scene`;
const budgetSQL=`INSERT INTO reads(month,used) VALUES(strftime('%Y-%m','now'),1)
 ON CONFLICT(month) DO UPDATE SET used=used+1 WHERE used<10000 RETURNING used`;
export default {
  async fetch(req,env){
    try{
      const url=new URL(req.url);
      if(url.search)return error(404);
      if(env.SCENES&&/^\/(private|owner)\//.test(url.pathname))return access(req,env,url.pathname,headers);
      if(req.method!=='GET')return error(404);
      if(url.pathname==='/'||/^\/assets\/[\w.-]+\.(js|css)$/.test(url.pathname)){
        const asset=await env.ASSETS.fetch(req);
        if(!asset.ok)return error(404);
        const response=new Response(asset.body,asset);
        for(const [k,v] of Object.entries(headers))response.headers.set(k,v);
        return response;
      }
      const kind=({'/private/replay':'replay','/private/scene':'scene'})[url.pathname];
      if(!kind)return error(404);
      const token=/^Bearer ([a-f0-9]{64})$/.exec(req.headers.get('authorization')||'')?.[1];
      if(!token||req.headers.get('sec-fetch-site')==='cross-site')return error(403);
      const hash=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(token));
      const digest=Array.from(new Uint8Array(hash),n=>n.toString(16).padStart(2,'0')).join('');
      const grant=await env.DB.prepare(grantSQL).bind(digest).first();
      if(!grant)return error(404);
      const id=grant[kind];
      if(!/^[a-f0-9]{64}$/.test(id))return error(503);
      if(!await env.DB.prepare(budgetSQL).first())return error(429);
      const obj=await env.PRIVATE.get('share-v1/'+kind+'/'+id);
      if(!obj)return error(404);
      if(!Number.isSafeInteger(obj.size)||obj.size<=0||obj.size>(kind==='scene'?128:256)*1048576){
        await obj.body.cancel();
        return error(413);
      }
      return new Response(obj.body,{headers:{...headers,'Content-Type':'application/octet-stream',
        'Content-Length':String(obj.size),'X-Content-SHA256':id}});
    }catch{return error(503)}
  }
};
