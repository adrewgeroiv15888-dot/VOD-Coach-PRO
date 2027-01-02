'use strict';


self.onmessage = async ({data:file}) => {
  const bookmarked=/\.(aqreplay|aqsummary)$/i.test(file.name);
  if(bookmarked||/\.zq2$/i.test(file.name)){
    try{
      const data=await LocalV2.reopen(file,percent=>postMessage({percent}),bookmarked);
      postMessage(data,[data.frames,data.pose.buffer]);
    }catch{postMessage({code:bookmarked?'bookmark':'archive'})}
    return;
  }
  importScripts('./wasm_exec.js');
  let offset=0, mark=-1;
  const reader=new FileReaderSync();
  self.failed=code=>postMessage({code:code||'parse'});
  if(!file.size || file.size>512*1024**2) return failed('size');
  self.compressed=/\.dem\.zst$/i.test(file.name);
  self.readSlice=n=>{
    const bytes=new Uint8Array(reader.readAsArrayBuffer(file.slice(offset,offset+Math.min(n,262144))));
    if(!bytes.length && offset<file.size) throw Error();
    offset+=bytes.length;
    const percent=Math.floor(offset/file.size*100);
    if(percent!==mark) postMessage({percent:mark=percent});
    return bytes;
  };
  try {
    const go=new Go();
    const response=await fetch('./parser.wasm',{credentials:'omit',redirect:'error'});
    if(!response.ok) return failed('runtime');
    const {instance}=await WebAssembly.instantiate(await response.arrayBuffer(),go.importObject);
    let report;
    self.deliver=(meta,frames,clean,tags)=>{
      if(offset!==file.size) return failed('parse');
      report={meta:JSON.parse(new TextDecoder().decode(meta)),frames:frames.buffer,clean,tags};
    };
    go.exit=code=>{if(code) failed('parse')};
    await go.run(instance);
    if(!report)return;
    const {meta,frames,clean}=report;
    const memory=instance.exports.mem.buffer.byteLength;
    postMessage({packing:true});
    try{
      const data=await LocalV2.replay(clean,frames.byteLength/20);
      if(data.archive.rounds!==meta.Rounds.length)throw Error();
      data.gear=LocalV2.localGear(frames,report.tags,data.frames);
      postMessage({meta,memory,...data},[data.frames,data.pose.buffer]);
    }catch{
      // Never publish a partial archive or discard the usable Go report.
      postMessage({meta,memory,frames},[frames]);
    }
  } catch { failed(offset?'parse':'runtime') }
};
