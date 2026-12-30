import {authenticated} from '../access-jwt.mjs';
import worker from '../worker.mjs';
import pin from './pin.json' with {type:'json'};

const deny=status=>new Response(null,{status,headers:{'Cache-Control':'no-store'}});
const owner=/^\/owner\/(?:login|logout|history|windows|[a-f0-9]{64}\/(?:finish|discard|link|revoke|part\/(?:0|[1-9]\d{0,2})))$/;
const guest=/^\/private\/(?:replay|scene|window\/(?:0|[1-9]\d{0,2}))$/;

export default {
  async fetch(req,env){
    try{
      const url=new URL(req.url),path=url.pathname;
      if(url.protocol!=='https:'||url.hostname!==env.STAGE_HOST||url.search||
          !env.STAGE_HOST||env.STAGE_HOST.endsWith('.invalid'))return deny(403);
      const key=req.headers.get('CF-Connecting-IP');
      if(!key)return deny(403);
      if(!(await env.EDGE_V2.limit({key})).success)return deny(429);
      if(!await authenticated(req,env))return deny(403);
      if(!env.DB_V2||!env.MATCHES_V2||!env.GEOMETRY_V2||!env.ASSETS_V2||
         !env.API_V2||!env.LOGIN_V2||env.MATCHES_V2===env.GEOMETRY_V2)return deny(503);
      const api=path.startsWith('/owner/')||path.startsWith('/private/');
      if(api){
        if(!(req.method==='POST'&&owner.test(path)||req.method==='GET'&&guest.test(path)))return deny(404);
        if(!(await env.API_V2.limit({key:'fixture'})).success)return deny(429);
        if(path==='/owner/login'&&!(await env.LOGIN_V2.limit({key})).success)return deny(429);
        const limit=path==='/owner/windows'?pin.index:path.includes('/part/')?132096:0;
        const size=Number(req.headers.get('content-length')||0);
        if(req.headers.has('content-encoding')||!Number.isSafeInteger(size)||size>limit||
           (limit?size<=0:!!req.body&&!req.headers.has('content-length')))return deny(413);
      }
      return await worker.fetch(req,{DB:env.DB_V2,PRIVATE:env.MATCHES_V2,SCENES:env.GEOMETRY_V2,
        ASSETS:env.ASSETS_V2,PAID_PIN:pin});
    }catch{return deny(503)}
  }
};
