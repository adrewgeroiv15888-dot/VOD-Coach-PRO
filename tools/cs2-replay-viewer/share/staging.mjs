import {authenticated} from './access-jwt.mjs';
// Isolated synthetic-only entry. Access MUST protect the entire hostname at the edge.
// A header alone is not proof of identity. Never expose a bypass route.
import worker from './worker.mjs';
const sha='328b40a9d3e65c02554765cd9193c40b2b893545a38ba28ba1980a70891271ce';
const deny=status=>new Response(null,{status,headers:{'Cache-Control':'no-store'}});
export default {
  async fetch(req,env){
    try{
      const {hostname,pathname,protocol}=new URL(req.url);
      const local=hostname==='127.0.0.1'&&env.STAGE_HOST==='127.0.0.1';
      if(!local&&(protocol!=='https:'||hostname!==env.STAGE_HOST||
         !await authenticated(req,env)))return deny(403);
      if(!env.DB||!env.PRIVATE||!env.SCENES||!env.API_GATE||!env.LOGIN_GATE)return deny(503);
      if(/^\/(owner|private)\//.test(pathname)){
        const key=local?'local':req.headers.get('CF-Connecting-IP');
        if(!key)return deny(403);
        if(!(await env.API_GATE.limit({key})).success)return deny(429);
        if(pathname==='/owner/login'&&!(await env.LOGIN_GATE.limit({key})).success)return deny(429);
        if(req.method==='POST'&&(pathname==='/owner/start'||pathname==='/owner/windows'||pathname.includes('/part/'))){
          if(pathname==='/owner/windows')return deny(403);
          const start=pathname==='/owner/start';
          const limit=start?4096:5633;
          const reader=req.body?.getReader();
          if(!reader)return deny(400);
          const data=new Uint8Array(limit);
          let n=0;
          try{
            for(;;){
              const {value,done}=await reader.read();
              if(done)break;
              if(value.length>limit-n)return deny(413);
              data.set(value,n);n+=value.length;
            }
          }finally{await reader.cancel().catch(()=>{})}
          if(start){
            let info;
            try{info=JSON.parse(new TextDecoder().decode(data.subarray(0,n)))}catch{return deny(400)}
            if(info?.map!=='de_fixture'||info.sha!==sha||info.size!==5633||
               !Array.isArray(info.chunks)||info.chunks.length!==1||info.chunks[0]!==sha)return deny(422);
          }else if(n!==5633||Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',data)),
            b=>b.toString(16).padStart(2,'0')).join('')!==sha)return deny(422);
          req=new Request(req,{body:data.slice(0,n)});
        }
      }
      return await worker.fetch(req,env);
    }catch{return deny(503)}
  }
};
