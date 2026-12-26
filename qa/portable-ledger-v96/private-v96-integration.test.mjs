import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';import path from 'node:path';import os from 'node:os';import {createRequire} from 'node:module';import {pathToFileURL} from 'node:url';import {spawnSync} from 'node:child_process';
import {PIN_V96 as PIN,verifyInnerHtml,sha256} from './portable.mjs';
const root=process.env.CYBRA_V96_PRIVATE_SOURCE;
if(!root)throw Error('Supply verified V96 source checkout only for synthetic integration');
const imp=p=>import(pathToFileURL(path.join(root,p)));
const {qaBrowserLedger:q,makeOfflineLauncher}=await imp('src/qa-browser-ledger.mjs');
const {qaBrowserRuntimeFactory}=await imp('src/qa-browser-ledger-runtime.mjs');
const worker=(await imp('dist/server/index.js')).default;
const res=await worker.fetch(new Request('https://qa.invalid/api/qa-browser-ledger-capsule',{headers:{'oai-authenticated-user-id':'owner','oai-authenticated-user-email':'owner@example.test'}}),{BOARD_EDITOR_EMAIL:'owner@example.test'});
assert.equal(res.status,200);const capsule=await res.json();assert.equal(capsule.sha256,PIN.capsule_sha256);assert.equal(capsule.worker_sha256,PIN.worker_sha256);
test('real pinned private V96 capsule and SQLite WASM checkpoint verify, seal and restore byte-exact through Node CLI',async()=>{
 const rt=qaBrowserRuntimeFactory(),meta=await q.capsule(capsule),req=createRequire(import.meta.url),SQL=await req(path.join(root,'infra/browser-ledger/sql-wasm.cjs'))({wasmBinary:fs.readFileSync(path.join(root,'infra/browser-ledger/sql-wasm.wasm'))});
 const r=await rt.create(SQL,worker,meta);let state;try{assert.equal((await r.request('/ledger')).status,200);state=await r.exportState();}finally{r.close();}
 const a=q.token(),b=q.token(),envelope=await q.seal(capsule,state,a,b),html=Buffer.from(makeOfflineLauncher(envelope));
 const checked=verifyInnerHtml(html,Buffer.from(a,'hex'),Buffer.from(b,'hex'));assert.equal(checked.checkpoint_present,true);assert.equal(checked.database_sha256,state.database_sha256);assert.equal(checked.physical_device_verified,false);
 const d=fs.mkdtempSync(path.join(os.tmpdir(),'cybra-v95-actual-'));try{
 for(const dir of ['secret-a','secret-b','outer-key','package'])fs.mkdirSync(path.join(d,dir),{mode:0o700});
 const ap=path.join(d,'secret-a','a'),bp=path.join(d,'secret-b','b'),kp=path.join(d,'outer-key','key'),hp=path.join(d,'source.html'),pkg=path.join(d,'package','sealed.cybra'),out=path.join(d,'restored.html');
 fs.writeFileSync(ap,a+'\n',{mode:0o600});fs.writeFileSync(bp,b+'\n',{mode:0o600});fs.writeFileSync(hp,html,{mode:0o600});
 const run=(...args)=>spawnSync(process.execPath,[new URL('./portable.mjs',import.meta.url).pathname,...args],{env:{PATH:process.env.PATH,HOME:d},encoding:'utf8',timeout:30000,maxBuffer:1000000});
 const sealed=run('--seal',hp,ap,bp,pkg,kp);assert.equal(sealed.status,0,sealed.stdout);assert.ok(!sealed.stdout.includes(a)&&!sealed.stdout.includes(b));assert.equal(JSON.parse(sealed.stdout).status,'LOCAL_SEAL_AND_READBACK_PASS');assert.equal(fs.statSync(kp).mode&0o077,0);
 const restored=run('--restore',pkg,kp,ap,bp,out);assert.equal(restored.status,0,restored.stdout);assert.deepEqual(fs.readFileSync(out),html);assert.equal(JSON.parse(restored.stdout).launcher_sha256,sha256(html));assert.notEqual(run('--restore',pkg,kp,ap,bp,out).status,0);assert.deepEqual(fs.readFileSync(out),html);
 const wrong=path.join(d,'secret-b','wrong');fs.writeFileSync(wrong,q.token()+'\n',{mode:0o600});assert.notEqual(run('--verify',hp,ap,wrong).status,0);
 const altered=Buffer.from(html);altered[20]^=1;const bad=path.join(d,'altered.html');fs.writeFileSync(bad,altered);assert.notEqual(run('--verify',bad,ap,bp).status,0);
 const mismatched=Buffer.from(makeOfflineLauncher({...envelope,build:'4fd96fad9e0c5430'}));assert.throws(()=>verifyInnerHtml(mismatched,Buffer.from(a,'hex'),Buffer.from(b,'hex')),/UNPINNED_HTML_WRAPPER/);const unknown=Buffer.from(makeOfflineLauncher({...envelope,build:'0000000000000000'}));assert.throws(()=>verifyInnerHtml(unknown,Buffer.from(a,'hex'),Buffer.from(b,'hex')),/UNPINNED_HTML_WRAPPER/);
 const empty=await q.seal(capsule,null,a,b);const x=verifyInnerHtml(Buffer.from(makeOfflineLauncher(empty)),Buffer.from(a,'hex'),Buffer.from(b,'hex'));assert.equal(x.checkpoint_present,false);
 console.log(JSON.stringify({format:'CYBRA_V96_ACTUAL_PRIVATE_PORTABLE_RECEIPT',build:PIN.build,capsule_sha256:PIN.capsule_sha256,worker_sha256:PIN.worker_sha256,local_synthetic_checkpoint_sha256:state.database_sha256,checks:'CLI_SEAL_RESTORE_WRONG_KEY_TAMPER_NO_OVERWRITE_PASS',device_verified:false,financial_posting:false,live_order:false}));
 }finally{fs.rmSync(d,{recursive:true,force:true});}
});

