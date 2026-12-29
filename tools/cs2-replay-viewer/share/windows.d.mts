export type Manifest={v:2,meta:[string,number,number,number,number],parts:[string,...number[]][]};
export function pack(bytes:Uint8Array,signal?:AbortSignal):Promise<{manifest:Manifest,chunks:Uint8Array<ArrayBuffer>[]}>
export function inspect(m:Manifest):{frames:number,bytes:number,raw:number,complexity:number}
export function verifyPart(m:Manifest,i:number,packed:Uint8Array):Promise<Uint8Array<ArrayBuffer>>
export function windowIndex(parts:Manifest['parts'],tick:number):number
