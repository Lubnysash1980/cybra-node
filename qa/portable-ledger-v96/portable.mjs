// Portable V95 sealed Ledger package, local-only. No network or worker execution.
import {createHash,randomBytes,createCipheriv,createDecipheriv,hkdfSync,timingSafeEqual} from 'node:crypto';
import {gunzipSync} from 'node:zlib';
import fs from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
export const PIN=Object.freeze({build:'4fd96fad9e0c5430',capsule_sha256:'20da3623ca026536774dfde1c75639e7a745dbc67b51711cb1dd1940555e9caf',worker_sha256:'d2935cff24b9d809baed0c0087af3e8ef0e8966e608ed185ea37ac98c322ee96',launcher_prefix_sha256:'3ffb003cb6a35b5cc2b4914bf8832eb5e8a652415009f8437f16bcb52ba8c5ee',launcher_tail_sha256:'cf29ae8520e88a65896ae9ecc96471a6d6bd9f4b4b184030fd1b47130d914394'});
export const PIN_V96=Object.freeze({build:'8500fcdba089ae28',capsule_sha256:'cc04ec401b8cc7be15bfe9f4e1c04eba66e1b9d066505c8084ae39e9592cfb21',worker_sha256:'542dd139b52c247107e8656481b37a935e9fd6dc4912a903f4f2a3e9e50abe24',launcher_prefix_sha256:'2349a5b9534ccec1a01de947d2112634417185c1cfe45b08817280757cbef245',launcher_tail_sha256:'cf29ae8520e88a65896ae9ecc96471a6d6bd9f4b4b184030fd1b47130d914394'});
export const PINS=Object.freeze({[PIN.build]:PIN,[PIN_V96.build]:PIN_V96});
const getPin=build=>typeof build==='string'&&Object.hasOwn(PINS,build)?PINS[build]:null;
const MAX=52*1024*1024,MAX_STATE=16*1024*1024,MAX_CONTENT=36*1024*1024;
const MARKER='qaOfflineLedgerClient(qaBrowserLedgerCodec,qaBrowserRuntimeFactory,qaOfflineFrameShim,makeOfflineLauncher,';
const TAIL=');</script></body></html>';
const OUTER='CYBRA_PORTABLE_RECOVERY_V1';
const dec=new TextDecoder('utf-8',{fatal:true});
const h=(s,n)=>typeof s==='string'&&s.length===n&&/^[0-9a-f]+$/.test(s);
const exact=(x,keys)=>x&&typeof x==='object'&&!Array.isArray(x)&&Object.keys(x).length===keys.length&&keys.every(k=>Object.hasOwn(x,k));
const fail=(ok,reason)=>{if(!ok)throw Error(reason)};
export const sha256=x=>createHash('sha256').update(x).digest('hex');
const json=x=>JSON.parse(dec.decode(x));
const base64=(s,max)=>{
 fail(typeof s==='string'&&s.length>0&&s.length<=Math.ceil(max/3)*4&&/^[A-Za-z0-9+/]+={0,2}$/.test(s),'B64');
 const b=Buffer.from(s,'base64');fail(b.length<=max&&b.toString('base64')===s,'B64');return b;
};
const equal=(a,b)=>a.length===b.length&&timingSafeEqual(a,b);
const scope={financial_posting:false,live_order:false,production_ready:false};
function verifyEnvelope(v){
 fail(exact(v,['format','build','salt','iv','ciphertext','sha256'])&&v.format==='CYBRA_BROWSER_LEDGER_ENVELOPE_V1'&&!!getPin(v.build)&&h(v.salt,32)&&h(v.iv,24)&&h(v.sha256,64),'INNER_SCHEMA_OR_BUILD');
 const head={format:v.format,build:v.build,salt:v.salt,iv:v.iv},core={...head,ciphertext:v.ciphertext};
 fail(sha256(JSON.stringify(core))===v.sha256,'INNER_CIPHERTEXT_SHA');
 const ciphertext=base64(v.ciphertext,MAX_CONTENT+16);fail(ciphertext.length>=17,'INNER_CIPHERTEXT');
 ciphertext.fill(0);
 return v;
}
export function checkTrustedHtml(bytes) {
 fail(Buffer.isBuffer(bytes)&&bytes.length>0&&bytes.length<=MAX,'HTML_LIMIT');
 const html=dec.decode(bytes),i=html.lastIndexOf(MARKER);
 fail(i>=0&&html.endsWith(TAIL),'HTML_WRAPPER');
 const off=i+MARKER.length;
 const v=JSON.parse(html.slice(off,-TAIL.length)),pin=getPin(v?.build);
 fail(!!pin&&sha256(html.slice(0,off))===pin.launcher_prefix_sha256&&sha256(TAIL)===pin.launcher_tail_sha256,'UNPINNED_HTML_WRAPPER');
 // Exact canonical object text produced by the pinned launcher. Prevent
 // alternative representations or injection outside the inert encrypted object.
 fail(JSON.stringify(v)===html.slice(off,-TAIL.length),'HTML_NONCANONICAL');
 return verifyEnvelope(v);
}
function assertKey(k){fail(Buffer.isBuffer(k)&&k.length===32,'KEY_LENGTH');}
function validateRuntime(c,pin){
 fail(c&&c.format==='CYBRA_BROWSER_CAPSULE_V1'&&c.build===pin.build&&c.sha256===pin.capsule_sha256&&c.worker_sha256===pin.worker_sha256,'UNPINNED_CAPSULE');
 const gz=base64(c.data,4*1024*1024);
 fail(sha256(gz)===pin.capsule_sha256,'CAPSULE_SHA');
 const unpacked=gunzipSync(gz,{maxOutputLength:MAX_STATE});
 try{
  const rt=json(unpacked);
  fail(rt.format==='CYBRA_BROWSER_RUNTIME_V1'&&rt.build===pin.build&&rt.worker_sha256===pin.worker_sha256&&typeof rt.worker==='string'&&sha256(rt.worker)===pin.worker_sha256&&rt.financial_posting===false&&rt.production_ready===false,'RUNTIME_HASH_OR_SCOPE');
  fail(typeof rt.sql_js==='string'&&h(rt.sql_js_sha256,64)&&sha256(rt.sql_js)===rt.sql_js_sha256,'SQL_JS_SHA');
  const wasm=base64(rt.wasm_b64,2*1024*1024);
  fail(h(rt.wasm_sha256,64)&&sha256(wasm)===rt.wasm_sha256,'WASM_SHA');
  fail(Array.isArray(rt.migrations)&&rt.migrations.length===95&&new Set(rt.migrations.map(m=>m.tag)).size===rt.migrations.length,'MIGRATIONS');
  for(const m of rt.migrations)fail(typeof m.sql==='string'&&/^\d{4}_[a-z_]+$/.test(m.tag)&&h(m.sha256,64)&&sha256(m.sql)===m.sha256,'MIGRATION_SHA');
  return {migrations:rt.migrations.length,wasm_sha256:rt.wasm_sha256,sql_js_sha256:rt.sql_js_sha256};
 }finally{unpacked.fill(0);}
}
function validateState(s,pin) {
 if(s===null)return {checkpoint_present:false,database_sha256:null,media_count:0};
 fail(exact(s,['format','build','database','database_sha256','media','financial_posting'])&&s.format==='CYBRA_BROWSER_DB_V1'&&s.build===pin.build&&s.financial_posting===false&&Array.isArray(s.media)&&s.media.length<=200,'STATE_SCHEMA');
 const db=base64(s.database,MAX_STATE);
 try{fail(db.length>=100&&db.subarray(0,16).toString('ascii')==='SQLite format 3\0'&&h(s.database_sha256,64)&&sha256(db)===s.database_sha256,'DB_SHA_OR_HEADER');}finally{db.fill(0);}
 let mediaBytes=0;const keys=new Set();
 for(const m of s.media){
  fail(exact(m,['key','data','sha256','httpMetadata'])&&typeof m.key==='string'&&m.key.length>0&&m.key.length<=300&&!keys.has(m.key)&&h(m.sha256,64),'MEDIA_SCHEMA');
  keys.add(m.key);
  const b=base64(m.data,MAX_STATE);
  try{mediaBytes+=b.length;fail(mediaBytes<=8*1024*1024&&sha256(b)===m.sha256,'MEDIA_SHA_OR_LIMIT');}finally{b.fill(0);}
 }
 return {checkpoint_present:true,database_sha256:s.database_sha256,media_count:s.media.length};
}
export function verifyInnerHtml(bytes,tokenA,tokenB){
 assertKey(tokenA);assertKey(tokenB);fail(!equal(tokenA,tokenB),'TWO_DISTINCT_OWNER_TOKENS');
 const e=checkTrustedHtml(bytes),pin=getPin(e.build);
 const pair=Buffer.concat([tokenA,tokenB]),key=Buffer.from(hkdfSync('sha256',pair,Buffer.from(e.salt,'hex'),Buffer.from('CYBRA_BROWSER_LEDGER_DUAL_V1'),32));
 const ct=base64(e.ciphertext,MAX_CONTENT+16);
 let clear,partial;
 try{
  const d=createDecipheriv('aes-256-gcm',key,Buffer.from(e.iv,'hex'));
  d.setAAD(Buffer.from(JSON.stringify({format:e.format,build:e.build,salt:e.salt,iv:e.iv})));
  d.setAuthTag(ct.subarray(-16));partial=d.update(ct.subarray(0,-16));clear=Buffer.concat([partial,d.final()]);
  const body=json(clear);
  fail(exact(body,['capsule','state','financial_posting','production_ready'])&&body.financial_posting===false&&body.production_ready===false,'INNER_SCOPE');
  const runtime=validateRuntime(body.capsule,pin),state=validateState(body.state,pin);
  return {format:'CYBRA_INNER_PORTABLE_VERIFIER_V1',status:'LOCAL_INTEGRITY_PASS',build:pin.build,launcher_sha256:sha256(bytes),envelope_sha256:e.sha256,capsule_sha256:pin.capsule_sha256,worker_sha256:pin.worker_sha256,...runtime,...state,
  worker_executed:false,actual_sqlite_integrity_checked:false,physical_device_verified:false,passkey_verified:false,owner_account_authenticated:false,...scope};
 }finally{pair.fill(0);key.fill(0);ct.fill(0);clear?.fill(0);partial?.fill(0);}
}
export function wrapBytes(bytes,key) {
 assertKey(key);fail(Buffer.isBuffer(bytes)&&bytes.length>0&&bytes.length<=MAX,'WRAP_LIMIT');
 const iv=randomBytes(12);
 const head={format:OUTER,size:bytes.length,sha256:sha256(bytes),iv:iv.toString('hex')};
 const header=Buffer.from(JSON.stringify(head)),len=Buffer.alloc(4);len.writeUInt32BE(header.length);
 const c=createCipheriv('aes-256-gcm',key,iv);c.setAAD(header);const payload=Buffer.concat([len,header,c.update(bytes),c.final(),c.getAuthTag()]);
 return Buffer.concat([payload,Buffer.from(sha256(payload),'hex')]);
}
export function openWrapper(raw,key) {
 assertKey(key);fail(Buffer.isBuffer(raw)&&raw.length>100&&raw.length<=MAX+2048,'OUTER_LIMIT');
 const payload=raw.subarray(0,-32);fail(equal(Buffer.from(sha256(payload),'hex'),raw.subarray(-32)),'OUTER_SHA');
 const n=payload.readUInt32BE(0);fail(n>0&&n<=1024&&4+n+16<payload.length,'OUTER_HEADER');
 const header=payload.subarray(4,4+n),v=json(header);
 fail(exact(v,['format','size','sha256','iv'])&&v.format===OUTER&&Number.isInteger(v.size)&&v.size>0&&v.size<=MAX&&h(v.sha256,64)&&h(v.iv,24)&&payload.length===4+n+v.size+16,'OUTER_SCHEMA');
 const d=createDecipheriv('aes-256-gcm',key,Buffer.from(v.iv,'hex'));d.setAAD(header);d.setAuthTag(payload.subarray(-16));
 let part,clear;try{part=d.update(payload.subarray(4+n,-16));clear=Buffer.concat([part,d.final()]);fail(sha256(clear)===v.sha256,'RESTORE_SHA');return clear;}catch(err){clear?.fill(0);throw err;}finally{part?.fill(0);}
}
function readBound(p,max,secret=false){
 const pre=fs.lstatSync(p);fail(pre.isFile()&&!pre.isSymbolicLink()&&pre.size<=max&&pre.size>0,'FILE_SCOPE');
 const fd=fs.openSync(p,fs.constants.O_RDONLY|(fs.constants.O_NOFOLLOW||0));
 try{
 const st=fs.fstatSync(fd);fail(st.isFile()&&st.dev===pre.dev&&st.ino===pre.ino&&st.size===pre.size,'FILE_CHANGED');
 if(secret&&process.platform!=='win32')fail((st.mode&0o077)===0,'KEY_FILE_PERMISSIONS');
 const dst=Buffer.alloc(st.size+1);
 try{let off=0;while(off<dst.length){const n=fs.readSync(fd,dst,off,dst.length-off,off);if(!n)break;off+=n;}fail(off===st.size&&fs.fstatSync(fd).size===st.size,'FILE_CHANGED');return Buffer.from(dst.subarray(0,off));}finally{dst.fill(0);}
 }finally{fs.closeSync(fd);}
}
function readKey(p){const b=readBound(p,65,true);try{const s=dec.decode(b);fail(/^[a-f0-9]{64}\n?$/.test(s),'KEY_FILE_FORMAT');return Buffer.from(s.trim(),'hex');}finally{b.fill(0);}}
function createNew(p,data){const fd=fs.openSync(p,'wx',0o600);let ok=false;try{let at=0;while(at<data.length){const n=fs.writeSync(fd,data,at,data.length-at);fail(n>0,'WRITE_FAILED');at+=n;}fs.fsyncSync(fd);ok=true;}finally{fs.closeSync(fd);if(!ok)try{fs.unlinkSync(p);}catch{}}}
function outputPair(p1,data1,p2,data2){
 fail(path.resolve(p1)!==path.resolve(p2)&&fs.realpathSync(path.dirname(p1))!==fs.realpathSync(path.dirname(p2)),'SEPARATE_OWNER_STORAGE_REQUIRED');
 // Exclusive writes; do not delete pre-existing files. Output only on success.
 createNew(p1,data1);
 try{createNew(p2,data2);}catch(err){try{fs.unlinkSync(p1);}catch{}throw err;}
}
const print=o=>console.log(JSON.stringify(o,null,2));
function readKeys(...paths){const keys=[];try{for(const p of paths)keys.push(readKey(p));return keys;}catch(e){for(const k of keys)k.fill(0);throw e;}}
export function run(args){
 if(args.length===0){print({format:'CYBRA_PORTABLE_V1_MENU',scope:'OFFLINE_ENCRYPTED_LEDGER_ONLY',commands:['--keygen OWNER_A_FILE OWNER_B_FILE','--verify HTML OWNER_A_FILE OWNER_B_FILE','--seal HTML OWNER_A_FILE OWNER_B_FILE NEW_PACKAGE NEW_RECOVERY_KEY_FILE','--restore PACKAGE RECOVERY_KEY_FILE OWNER_A_FILE OWNER_B_FILE NEW_HTML'],note:'Keep all keys separate. MAIN blocked; no worker execution.'});return;}
 const [cmd,...v]=args;
 if(cmd==='--keygen'&&v.length===2){const a=randomBytes(32),b=randomBytes(32);try{outputPair(v[0],Buffer.from(a.toString('hex')+'\n'),v[1],Buffer.from(b.toString('hex')+'\n'));print({status:'OWNER_TOKENS_GENERATED_LOCAL_ONLY',files:2,...scope});}finally{a.fill(0);b.fill(0);}return;}
 if(cmd==='--verify'&&v.length===3){const [a,b]=readKeys(v[1],v[2]);let html;try{html=readBound(v[0],MAX);print(verifyInnerHtml(html,a,b));}finally{a.fill(0);b.fill(0);html?.fill(0);}return;}
 if(cmd==='--seal'&&v.length===5){const [a,b]=readKeys(v[1],v[2]),key=randomBytes(32);let html,wrapped,ret;try{html=readBound(v[0],MAX);const check=verifyInnerHtml(html,a,b);wrapped=wrapBytes(html,key);ret=openWrapper(wrapped,key);fail(equal(html,ret),'WRAP_READBACK');outputPair(v[3],wrapped,v[4],Buffer.from(key.toString('hex')+'\n'));print({...check,status:'LOCAL_SEAL_AND_READBACK_PASS',outer_sha256:sha256(wrapped),recovery_key_generated:true,recovery_key_server_copy:false});}finally{a.fill(0);b.fill(0);key.fill(0);html?.fill(0);wrapped?.fill(0);ret?.fill(0);}return;}
 if(cmd==='--restore'&&v.length===5){const [key,a,b]=readKeys(v[1],v[2],v[3]);let raw,html;try{raw=readBound(v[0],MAX+2048);html=openWrapper(raw,key);const check=verifyInnerHtml(html,a,b);createNew(v[4],html);print({...check,status:'LOCAL_EXACT_RESTORE_PASS',outer_sha256:sha256(raw)});}finally{key.fill(0);a.fill(0);b.fill(0);raw?.fill(0);html?.fill(0);}return;}
 throw Error('ONLY_OFFLINE_PORTABLE_COMMANDS');
}
if(process.argv[1]&&pathToFileURL(process.argv[1]).href===import.meta.url){
 try{run(process.argv.slice(2));}catch(err){const m=String(err?.message||'');print({status:'BLOCKED',code:/^[A-Z][A-Z0-9_]{1,80}$/.test(m)?m:'AUTH_OR_IO_FAILURE',...scope});process.exitCode=2;}
}

