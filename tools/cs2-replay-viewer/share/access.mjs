import {inspect,rootOf,verifyPart} from './windows.mjs';
import {validator} from './validate.mjs';
const unit=8*1024*1024;
const hex=/^[a-f0-9]{64}$/;
const encode=bytes=>Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,'0')).join('');
const random=()=>encode(crypto.getRandomValues(new Uint8Array(32)));
const hash=async b=>encode(await crypto.subtle.digest('SHA-256',typeof b==='string'?new TextEncoder().encode(b):b));
const fail=status=>{throw new Response(null,{status})};
const key=(id,i)=>'review-v2/'+id+'/'+i;
const limits={request:100000,login:500,a:10000,b:10000,remove:10000};

// Every update is conditional in SQLite, before I/O. Uncertain attempts remain charged.
async function reserve(db,kind,n=1){
  const max=limits[kind];
  if(n>max||!await db.prepare(`INSERT INTO meters VALUES(?||strftime('%Y-%m','now'),?)
    ON CONFLICT(kind) DO UPDATE SET used=used+excluded.used WHERE used+excluded.used<=? RETURNING used`)
    .bind(kind,n,max).first())fail(429);
}
async function read(req,limit){
  const reader=req.body?.getReader();
  if(!reader)fail(400);
  const bytes=new Uint8Array(limit);
  let length=0;
  try{
    for(;;){
      const {done,value}=await reader.read();
      if(done)break;
      if(value.length>limit-length)fail(413);
      bytes.set(value,length);length+=value.length;
    }
  }finally{await reader.cancel().catch(()=>{})}
  return bytes.subarray(0,length);
}

// Cheap envelope gate before R2. Never accept a raw DEM, RIFF or arbitrary map name.
// Canonical full PB validation remains client-side, after checking the digest.
function envelope(bytes,map){
  const prefix=new TextEncoder().encode(map);
  if(bytes[0]!==10||bytes[1]>64||bytes[2]!==10||bytes[3]!==prefix.length||
    !prefix.every((v,i)=>bytes[4+i]===v))fail(422);
  let p=4+prefix.length;
  const end=2+bytes[1];
  if(end>bytes.length||bytes[p]!==16)fail(422);
  while(p<end){
    const tag=bytes[p++];
    if(tag===45||tag===53)p+=4;
    else if(tag===16||tag===24){
      while(p<end&&bytes[p++]>=128)if(p===end)fail(422);
    }else fail(422);
  }
  if(p!==end||bytes[p]!==18)fail(422);
  let players=0;
  while(bytes[p]===18){
    const next=p+2+bytes[p+1];
    if(++players>64||bytes[p+1]>127||next>bytes.length||
       bytes[p+2]!==8||bytes[p+3]!==players||bytes[p+4]!==18)fail(422);
    const name=new TextEncoder().encode('Игрок '+players);
    if(bytes[p+5]!==name.length||!name.every((v,i)=>bytes[p+6+i]===v))fail(422);
    p=next;
  }
  if(bytes[p]!==26)fail(422);
}

async function serve(req,env,path){
  const db=env.DB;
  const first=(sql,...args)=>db.prepare(sql).bind(...args).first();
  const ok=value=>Response.json(value);
  if((req.headers.has('origin')&&req.headers.get('origin')!==new URL(req.url).origin)||req.headers.get('sec-fetch-site')==='cross-site')fail(403);
  const token=/^Bearer ([a-f0-9]{64})$/.exec(req.headers.get('authorization')||'')?.[1];
  if(!token)fail(403);
  await reserve(db,'request');
  const digest=await hash(token);
  const pin=env.PAID_PIN;
  const localV2=env.WINDOWS_LOCAL==='1'||!!pin;
  async function checkPinned(row){
    if(pin&&(!row||row.sha!==pin.root||row.map!==pin.map||row.scene!==pin.scene||
       row.size!==pin.bytes||row.chunks.length!==pin.index||await hash(row.chunks)!==pin.root))fail(404);
  }
  const packet=/^\/private\/window\/(0|[1-9]\d{0,2})$/.exec(path);
  if(localV2&&req.method==='GET'&&packet){
    const row=await first(`SELECT u.id,u.chunks,u.sha,u.map,u.size,u.scene FROM links l JOIN uploads u ON l.upload=u.id
      JOIN verified_windows v ON v.upload=u.id AND v.sha=u.sha AND v.map=u.map
      JOIN owners o ON o.uid=u.uid JOIN scenes s ON s.map=u.map AND s.hash=u.scene
      WHERE l.digest=? AND l.revoked=0 AND l.expires>unixepoch() AND u.state='ready' AND o.enabled=1 AND s.enabled=1`,digest);
    await checkPinned(row);
    const i=Number(packet[1]),part=row&&JSON.parse(row.chunks).parts[i];
    if(!part||!hex.test(row.id))fail(404);
    if(!await first(`UPDATE window_reads SET left_count=left_count-1 WHERE grant_hash=? AND left_count>0
      AND EXISTS(SELECT 1 FROM links WHERE digest=? AND revoked=0 AND expires>unixepoch())
      RETURNING left_count`,digest,digest))fail(404);
    await reserve(db,'b');
    const obj=await env.PRIVATE.get(key(row.id,i));
    if(!obj||obj.size!==part[1])fail(404);
    if(pin&&encode(obj.checksums?.sha256)!==part[0])fail(404);
    return new Response(obj.body,{headers:{'Content-Type':'application/octet-stream',
      'Content-Length':String(part[1]),'X-Content-SHA256':part[0]}});
  }
  if(req.method==='GET'&&['/private/replay','/private/scene'].includes(path)){
    const grant=await first(`UPDATE links SET remaining=remaining-1 WHERE digest=? AND
      remaining>0 AND revoked=0 AND expires>unixepoch() RETURNING upload`,digest);
    if(!grant)fail(404);
    const row=await first(`SELECT u.*,s.bytes FROM uploads u JOIN approved_replays v ON v.upload=u.id AND v.sha=u.sha AND v.map=u.map JOIN scenes s ON s.map=u.map AND s.hash=u.scene
      JOIN owners o ON o.uid=u.uid WHERE u.id=? AND u.state='ready' AND s.enabled=1 AND o.enabled=1`,grant.upload);
    if(!row||![row.sha,row.id,row.scene].every(x=>hex.test(x)))fail(404);
    await checkPinned(row);
    if(pin&&row.bytes!==pin.sceneBytes)fail(404);
    const scene=path.endsWith('scene'),count=scene?1:Math.ceil(row.size/unit);
    if(!localV2&&row.chunks.startsWith('{'))fail(404);
    if(!scene&&row.chunks.startsWith('{')){
      return new Response(row.chunks,{headers:{'Content-Type':'application/json','X-Content-SHA256':row.sha}});
    }
    await reserve(db,'b',count);
    const headers={'Content-Type':'application/octet-stream','X-Content-SHA256':scene?row.scene:row.sha,
      'Content-Length':String(scene?row.bytes:row.size)};
    if(scene){
      const obj=await env.SCENES.get('approved/'+row.scene);
      if(!obj||obj.size!==row.bytes)fail(404);
      if(pin){
        const body=await obj.arrayBuffer();
        if(await hash(body)!==pin.scene)fail(404);
        return new Response(body,{headers});
      }
      return new Response(obj.body,{headers});
    }
    let i=0,reader;
    const stream=new ReadableStream({
      async pull(control){
        for(;;){
        if(!reader){
          if(i===count)return control.close();
          const obj=await env.PRIVATE.get(key(row.id,i));
          if(!obj||obj.size!==Math.min(unit,row.size-i*unit))throw Error('Incomplete replay');
          reader=obj.body.getReader();i++;
        }
        const part=await reader.read();
        if(part.done){reader.releaseLock();reader=null}
        else return control.enqueue(part.value);
        }
      },
      cancel(){return reader?.cancel()}
    });
    return new Response(stream,{headers});
  }
  if(req.method!=='POST')fail(404);
  if(path==='/owner/login'){
    await reserve(db,'login');
    const session=random();
    const account=await first(`INSERT INTO sessions SELECT ?,uid,unixepoch()+3600 FROM owners
      WHERE login=? AND enabled=1 RETURNING expires`,await hash(session),digest);
    if(!account)fail(403);
    return ok({session,expires:account.expires});
  }
  const who=await first(`SELECT uid FROM sessions JOIN owners USING(uid)
    WHERE digest=? AND expires>unixepoch() AND enabled=1`,digest);
  if(!who)fail(403);
  const uid=who.uid;
  if(path==='/owner/logout'){
    await first('DELETE FROM sessions WHERE digest=? RETURNING uid',digest);
    return ok({});
  }
  if(path==='/owner/history'){
    const rows=await db.prepare(`SELECT id,map,size,substr(chunks,1,1)='{' AS windows,
      CASE WHEN state='discarding' THEN state
      WHEN busy IS NOT NULL AND until<=unixepoch() THEN 'uncertain'
      WHEN busy IS NOT NULL THEN 'writing'
      WHEN state='ready' AND NOT EXISTS(SELECT 1 FROM approved_replays v WHERE v.upload=uploads.id
        AND v.sha=uploads.sha AND v.map=uploads.map) THEN 'unchecked' ELSE state END state,done,created,
      (SELECT count(*) FROM links WHERE upload=id AND revoked=0 AND expires>unixepoch()
        AND (remaining>0 OR EXISTS(SELECT 1 FROM window_reads WHERE grant_hash=links.digest AND left_count>0))) active
      FROM uploads WHERE uid=? ORDER BY created DESC LIMIT 100`).bind(uid).all();
    return ok(rows.results);
  }
  const windows=path==='/owner/windows';
  if(pin&&path==='/owner/start')fail(404);
  if(windows&&!localV2)fail(403);
  if(windows||path==='/owner/start'){
    let data;
    const raw=await read(req,pin?pin.index:windows?98304:4096);
    if(pin&&(raw.length!==pin.index||await hash(raw)!==pin.root))fail(422);
    try{data=JSON.parse(new TextDecoder().decode(raw))}catch{fail(400)}
    let {size,sha,map,chunks}=data||{};
    let fields;
    if(windows){
      try{
        size=inspect(data).bytes;
        map=data.meta[0];
        const canonical={v:2,meta:data.meta,parts:data.parts};
        fields=JSON.stringify(canonical);
        if(fields!==new TextDecoder().decode(raw))fail(422);
        sha=await rootOf(canonical);
      }catch{fail(422)}
    }else{
      if(!Number.isSafeInteger(size)||size<=0||size>32*unit)fail(413);
      if(typeof sha!=='string'||typeof map!=='string'||!hex.test(sha)||!/^de_[a-z0-9_]{2,40}$/.test(map)||!Array.isArray(chunks)||
         chunks.length!==Math.ceil(size/unit)||!chunks.every(x=>typeof x==='string'&&hex.test(x)))fail(400);
      fields=JSON.stringify(chunks);
    }
    const asset=await first('SELECT hash,bytes FROM scenes WHERE map=? AND enabled=1',map);
    if(!asset||!hex.test(asset.hash)||(pin&&(asset.hash!==pin.scene||asset.bytes!==pin.sceneBytes)))fail(422);
    await first(`INSERT OR IGNORE INTO uploads(id,uid,map,scene,sha,size,chunks)
      SELECT ?,?,?,?,?,?,? WHERE
      (SELECT coalesce(sum(size),0) FROM uploads)+(SELECT coalesce(sum(bytes),0) FROM scenes)+?<=8589934592 AND
      (SELECT coalesce(sum(size),0) FROM uploads WHERE uid=?)+?<=1073741824 AND
      (SELECT count(*) FROM uploads WHERE uid=?)<100 RETURNING id`,
      random(),uid,map,asset.hash,sha,size,fields,size,uid,size,uid);
    const row=await first('SELECT * FROM uploads WHERE uid=? AND sha=?',uid,sha);
    if(!row)fail(429);
    if(row.busy)fail(409);
    if(row.map!==map||row.chunks!==fields||row.size!==size||row.state==='discarding')fail(409);
    return ok({id:row.id,done:row.done,state:row.state});
  }
  const match=/^\/owner\/([a-f0-9]{64})\/(part|finish|discard|link|revoke)(?:\/(\d{1,3}))?$/.exec(path);
  if(!match)fail(404);
  const [,id,op,number]=match;
  const row=await first('SELECT * FROM uploads WHERE id=? AND uid=?',id,uid);
  if(!row)fail(404);
  await checkPinned(row);
  const manifest=row.chunks.startsWith('{')?JSON.parse(row.chunks):null;
  if(manifest&&!localV2)fail(404);
  const count=manifest?manifest.parts.length:Math.ceil(row.size/unit);
  // Reserve only after claiming a pinned operation. A meter failure can
  // release our own claim here because no R2 call has been dispatched yet.
  async function reserveClaim(kind,n,lock,state){
    try{await reserve(db,kind,n)}
    catch(error){
      if(lock)await first(`UPDATE uploads SET busy=NULL,until=0
        WHERE id=? AND uid=? AND busy=? AND state=? RETURNING id`,id,uid,lock,state);
      throw error;
    }
  }
  if(op==='part'){
    const i=Number(number);
    if(!Number.isInteger(i)||i>=count||row.state!=='pending'||row.done!==i)fail(409);
    const length=manifest?manifest.parts[i][1]:Math.min(unit,row.size-i*unit);
    const bytes=await read(req,length);
    if(manifest){
      try{await verifyPart(manifest,i,bytes)}catch{fail(422)}
    }else{
      if(bytes.length!==length||await hash(bytes)!==JSON.parse(row.chunks)[i])fail(422);
      if(i===0)envelope(bytes,row.map);
    }
    if(!pin)await reserve(db,'a');
    const lock=random();
    if(!await first(`UPDATE uploads SET busy=?,until=unixepoch()+900 WHERE id=? AND uid=? AND
      state='pending' AND done=? AND busy IS NULL AND until<=unixepoch() RETURNING id`,lock,id,uid,i))fail(409);
    if(pin)await reserveClaim('a',1,lock,'pending');
    // A rejected PUT can still commit remotely. Only a confirmed completion
    // permits releasing the fence, even after the diagnostic deadline.
    const put=await env.PRIVATE.put(key(id,i),bytes,manifest?{sha256:manifest.parts[i][0]}:undefined);
    if(!put||put.size!==length)fail(503);
    try{
      const saved=await first(`UPDATE uploads SET done=done+1,busy=NULL,until=0
        WHERE id=? AND busy=? AND state='pending' RETURNING done`,id,lock);
      if(!saved)fail(409);
      return ok(saved);
    }catch(error){
      await first('UPDATE uploads SET busy=NULL,until=0 WHERE id=? AND busy=? RETURNING id',id,lock);
      throw error;
    }
  }
  if(op==='finish'&&manifest){
    // done advances by CAS only after validation and checksum-confirmed storage.
    // The immutable ordered manifest commits to the roster, all tick ranges and hashes.
    if(row.done!==count||row.busy||row.size!==inspect(manifest).bytes||row.sha!==await rootOf(manifest))fail(409);
    if(row.state==='ready')return ok({id});
    if(!await first(`INSERT OR IGNORE INTO verified_windows SELECT id,sha,map FROM uploads
      WHERE id=? AND uid=? AND state='pending' AND done=? AND busy IS NULL AND sha=? RETURNING upload`,
      id,uid,count,row.sha))fail(409);
    return ok({id});
  }
  if(op==='finish'){
    if(row.state==='ready'&&await first('SELECT upload FROM verified_v1 WHERE upload=? AND sha=? AND map=?',id,row.sha,row.map))return ok({id});
    if(!['pending','ready'].includes(row.state)||row.done!==count||row.busy)fail(409);
    const check=validator(row.map);
    await reserve(db,'b',count);
    const stream=new crypto.DigestStream('SHA-256');
    for(let i=0;i<count;i++){
      const obj=await env.PRIVATE.get(key(id,i));
      if(!obj||obj.size!==Math.min(unit,row.size-i*unit))fail(409);
      const reader=obj.body.getReader(),writer=stream.getWriter();
      let received=0;
      try{
        for(;;){
          const {done,value}=await reader.read();
          if(done)break;
          if((received+=value.length)>obj.size)fail(422);
          try{check.write(value)}catch{fail(422)}
          await writer.write(value);
        }
        if(received!==obj.size)fail(422);
      }finally{
        writer.releaseLock();
        await reader.cancel().catch(()=>{});
      }
    }
    try{check.finish()}catch{fail(422)}
    await stream.close();
    if(encode(await stream.digest)!==row.sha)fail(422);
    if(!await first(`INSERT OR IGNORE INTO verified_v1 SELECT id,sha,map FROM uploads WHERE id=? AND uid=? AND done=? AND
      state IN ('pending','ready') AND busy IS NULL RETURNING upload`,id,uid,count))fail(409);
    return ok({id});
  }
  if(op==='discard'){
    // A pinned discard may reclaim only an expired DELETE on immutable keys.
    // Never take over a PUT, even if its diagnostic deadline has expired.
    const lock=pin?'delete:'+random():null;
    const locked=await first(`UPDATE uploads SET state='discarding',busy=?,until=CASE WHEN ? IS NULL THEN 0 ELSE unixepoch()+900 END
      WHERE id=? AND uid=? AND state IN ('pending','discarding') AND until<=unixepoch()
      AND (busy IS NULL OR (? IS NOT NULL AND state='discarding' AND busy GLOB 'delete:*'))
      RETURNING done`,lock,lock,id,uid,lock);
    if(!locked)fail(409);
    // Use the prefix at the state transition, not the earlier SELECT. A completed
    // PUT may have lost its D1 confirmation, but no later part can then exist.
    if(pin&&(!Number.isSafeInteger(locked.done)||locked.done<0||locked.done>count))fail(409);
    const keys=pin?Math.min(count,locked.done+1):count;
    await reserveClaim('remove',keys,lock,'discarding');
    // A failed DELETE or D1 completion keeps the storage reservation. Only
    // the current attempt may finalize, even if an older response arrives late.
    await env.PRIVATE.delete(Array.from({length:keys},(_,i)=>key(id,i)));
    const removed=await first(`DELETE FROM uploads WHERE id=? AND uid=?
      AND state='discarding' AND busy IS ? RETURNING id`,id,uid,lock);
    if(pin&&!removed)fail(409);
    return ok({});
  }
  if(op==='revoke'){
    await db.prepare('UPDATE links SET revoked=1 WHERE upload=?').bind(id).run();
    return ok({});
  }
  const link=random();
  if(!await first(`INSERT INTO links(digest,upload,expires) SELECT ?,id,unixepoch()+86400
    FROM uploads WHERE id=? AND uid=? AND state='ready' AND
    EXISTS(SELECT 1 FROM approved_replays v WHERE v.upload=uploads.id AND v.sha=uploads.sha AND v.map=uploads.map) AND
    (SELECT count(*) FROM links WHERE upload=? AND revoked=0 AND expires>unixepoch()
      AND (remaining>0 OR EXISTS(SELECT 1 FROM window_reads WHERE grant_hash=links.digest AND left_count>0)))<8
    RETURNING expires`,await hash(link),id,uid,id))fail(409);
  return ok({link});
}

export async function access(req,env,path,headers){
  let reply;
  try{reply=await serve(req,env,path)}
  catch(e){reply=e instanceof Response?e:new Response(null,{status:503})}
  const out=new Response(reply.body,reply);
  for(const [k,v] of Object.entries(headers))out.headers.set(k,v);
  return out;
}
