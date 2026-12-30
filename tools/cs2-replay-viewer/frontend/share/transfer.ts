import {pin} from './paid.ts';
declare const __SYNTHETIC__:boolean;
import {replayBody} from '../../src/lib/replay/replay-body.ts';

export async function receive(token:string,kind:'replay'|'scene'|`window/${number}`,signal:AbortSignal){
  const res=await fetch('/private/'+kind,{credentials:typeof __SYNTHETIC__!=='undefined'&&__SYNTHETIC__?'same-origin':'omit',cache:'no-store',redirect:'error',
    mode:'same-origin',headers:{Authorization:'Bearer '+token},signal});
  if(!res.ok){
    await res.body?.cancel();
    throw Error(res.status===404||res.status===403?'Ссылка недоступна, отозвана или исчерпана.':
      res.status===429?'Лимит чтения исчерпан.':'Не удалось получить данные повтора.');
  }
  const expected=pin&&(kind==='replay'?pin.root:kind==='scene'?pin.scene:null);
  const bytes=await replayBody(res,signal,kind.startsWith('window/')?132096:
    pin?(kind==='replay'?pin.index:pin.sceneBytes):(kind==='replay'?256:128)*1048576);
  const buffer=bytes.slice().buffer;
  const digest=await crypto.subtle.digest('SHA-256',buffer);
  if((expected&&expected!==res.headers.get('X-Content-SHA256'))||Array.from(new Uint8Array(digest),v=>v.toString(16).padStart(2,'0')).join('')!==res.headers.get('X-Content-SHA256'))
    throw Error('Нарушена целостность данных.');
  return new Uint8Array(buffer);
}
