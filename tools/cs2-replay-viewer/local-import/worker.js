'use strict';
importScripts('./wasm_exec.js');

self.onmessage = async ({data:file}) => {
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
    self.deliver=(meta,frames)=>{
      if(offset!==file.size) return failed('parse');
      postMessage({meta:JSON.parse(new TextDecoder().decode(meta)),frames:frames.buffer,
        memory:instance.exports.mem.buffer.byteLength},[frames.buffer]);
    };
    go.exit=code=>{if(code) failed('parse')};
    await go.run(instance);
  } catch { failed(offset?'parse':'runtime') }
};
