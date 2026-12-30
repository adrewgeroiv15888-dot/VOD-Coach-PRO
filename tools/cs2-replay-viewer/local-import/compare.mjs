// Test only: pipe the private native protobuf locally, never persist or upload it.
import {readFileSync,writeFileSync} from 'node:fs';
import {fromBinary,toBinary} from '@bufbuild/protobuf';
import {ReplayDataSchema} from '../src/lib/types/replay/replay_pb.ts';
import {sanitize} from '../share/sanitize.mjs';
import {replay} from './replay.mjs';
const clean=sanitize(readFileSync(0));
const a=fromBinary(ReplayDataSchema,clean);
a.frames.sort((x,y)=>x.tick-y.tick||Number(x.steamId-y.steamId));
const {archive:{blob,...summary}}=await replay(toBinary(ReplayDataSchema,a),a.frames.length);
writeFileSync(process.argv[2],JSON.stringify(summary),{flag:'wx',mode:0o600});
console.log(summary);
