// Node-specific data mixer resilience adapter. No wallet, RPC, or order transport.
import {readFileSync} from 'node:fs';import {createHash} from 'node:crypto';import {pathToFileURL} from 'node:url';
export const SOURCE_PINS=Object.freeze({
 'qa-blockchain-binary-mixer.mjs':'195b5ccb4bb4a72b62c7ce5a466a6ca476b286dc27f7fc320e5b732e873370e2',
 'qa-bot-original.mjs':'ef5bc003c1ad71098a5038d4dc391f9ec318032ab2f78fcca10b1ccef6483100',
 'qa-bot-multisymbol.mjs':'eb67040a656a9d284b6b23de1ae5ec7dab8c137320538c11220986f85ea38329',
 'qa-bot-unified.mjs':'3beb9b20d2c28012d485c8ce64dad3baf561f757db4fc5606c8930a6741e5366'
});
export async function loadPinned(name){
 if(!Object.hasOwn(SOURCE_PINS,name))throw Error('UNKNOWN_PINNED_SOURCE');
 const bytes=readFileSync(new URL('../unified-paper/'+name,import.meta.url));
 if(createHash('sha256').update(bytes).digest('hex')!==SOURCE_PINS[name])throw Error('SOURCE_PIN_MISMATCH');
 // Evaluate only the exact verified bytes; no file-race between check and import.
 return import('data:text/javascript;base64,'+bytes.toString('base64'));
}
const exact=(x,k)=>x&&typeof x==='object'&&!Array.isArray(x)&&Object.keys(x).length===k.length&&k.every(a=>Object.hasOwn(x,a));
const integer=x=>Number.isSafeInteger(x)&&x>=0;
const hash=x=>typeof x==='string'&&/^0x[0-9a-f]{64}$/.test(x);
const BASE=1798240000000;
const FLAGS=Object.freeze({scope:'SYNTHETIC_DATA_ONLY',wallet_access:false,financial_posting:false,live_order:false,production_ready:false,controller_authorized:false});
const hold=reason=>({status:'HOLD',reason,...FLAGS});
function validRecord(row,now) {
 if(!exact(row,['block','tx_hashes']))return false;
 const x=row.block,t=row.tx_hashes;
 return exact(x,['height','hash','parent_hash','timestamp_ms','transaction_count','gas_used','gas_limit'])&&integer(x.height)&&x.height>=1&&hash(x.hash)&&hash(x.parent_hash)&&x.hash!==x.parent_hash&&
 integer(x.timestamp_ms)&&x.timestamp_ms<=now&&now-x.timestamp_ms<=60000&&integer(x.gas_used)&&integer(x.gas_limit)&&x.gas_used<=x.gas_limit&&x.gas_limit>0&&
 Array.isArray(t)&&t.length<=10000&&x.transaction_count===t.length&&t.every(hash)&&new Set(t).size===t.length;
}
export async function verifyFixturePair(input,now){
 if(!integer(now)||!exact(input,['format','a','b'])||input.format!=='CYBRA_MIXER_FIXTURE_V1'||!Array.isArray(input.a)||!Array.isArray(input.b)||input.a.length<1||input.a.length>32||input.a.length!==input.b.length)return hold('FIXTURE_SCHEMA');
 let rows;try{rows=structuredClone(input);}catch{return hold('FIXTURE_SCHEMA');}
 if(![...rows.a,...rows.b].every(r=>validRecord(r,now)))return hold('RECORD_OR_FRESHNESS');
 for(const lane of [rows.a,rows.b])for(let i=1;i<lane.length;i++){const curr=lane[i].block,prev=lane[i-1].block;if(curr.height!==prev.height+1||curr.parent_hash!==prev.hash||curr.timestamp_ms<prev.timestamp_ms)return hold('CHAIN_CONTINUITY');}
 try{
  const {qaBinaryMixerFactory}=await loadPinned('qa-blockchain-binary-mixer.mjs'),m=qaBinaryMixerFactory();
  const check=async lane=>m.batch(lane,r=>m.block(r.block,r.tx_hashes),3);
  const [a,b]=await Promise.all([check(rows.a),check(rows.b)]);
  if(a.some((r,i)=>r.sha256!==b[i].sha256||r.records!==b[i].records))return hold('BINARY_DISAGREEMENT');
  return {status:'PASS',records:a.length,transactions:a.reduce((n,r)=>n+r.records,0),digests:a.map(r=>r.sha256),...FLAGS};
 }catch{return hold('SOURCE_OR_MIXER_FAILURE');}
}
export function mixerFixture(){
 const hx=x=>'0x'+x.toString(16).padStart(64,'0');
 const a=[1,2,3].map(i=>({block:{height:i,hash:hx(i),parent_hash:hx(i-1),timestamp_ms:BASE+i*1000,transaction_count:2,gas_used:21000,gas_limit:30000000},tx_hashes:[hx(100+i),hx(200+i)]}));
 return {format:'CYBRA_MIXER_FIXTURE_V1',a,b:structuredClone(a)};
}
if(process.argv[1]&&pathToFileURL(process.argv[1]).href===import.meta.url){
 if(process.argv.slice(2).join(' ')!=='--self-test'){console.log(JSON.stringify(hold('FIXTURE_ONLY')));process.exitCode=2;}
 else {const x=await verifyFixturePair(mixerFixture(),BASE+4000);console.log(JSON.stringify(x));if(x.status!=='PASS')process.exitCode=2;}
}

