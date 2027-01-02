import {access} from "./access.mjs";
const headers={
  'Cache-Control':'private, no-store',
  'Referrer-Policy':'no-referrer',
  'X-Content-Type-Options':'nosniff',
  'Cross-Origin-Resource-Policy':'same-origin',
  'Content-Security-Policy':"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self' blob:; img-src blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
};
const error=status=>new Response(null,{status,headers});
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
      return error(404);
    }catch{return error(503)}
  }
};
