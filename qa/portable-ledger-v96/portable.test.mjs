import test from 'node:test';
import assert from 'node:assert/strict';
import {randomBytes,createHash} from 'node:crypto';
import {spawnSync} from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import {wrapBytes,openWrapper,checkTrustedHtml,verifyInnerHtml} from './portable.mjs';
test('random-key wrapper exact readback and wrong-key failure',()=>{
 const b=Buffer.from('synthetic fixture only'),k=randomBytes(32);
 const a=wrapBytes(b,k),c=wrapBytes(b,k);assert.notDeepEqual(a,c);
 assert.deepEqual(openWrapper(a,k),b);assert.throws(()=>openWrapper(a,randomBytes(32)));assert.throws(()=>wrapBytes(b,Buffer.alloc(31)));
});
test('tampered ciphertext and rehashed attacker envelope still rejected',()=>{
 const k=randomBytes(32),a=wrapBytes(Buffer.from('fixture only'),k),b=Buffer.from(a);b[b.length-50]^=1;
 assert.throws(()=>openWrapper(b,k));createHash('sha256').update(b.subarray(0,-32)).digest().copy(b,b.length-32);assert.throws(()=>openWrapper(b,k));
});
test('untrusted HTML rejected without execution',()=>{
 const bad=Buffer.from('<script>throw Error("must not execute")</script>');
 assert.throws(()=>checkTrustedHtml(bad),/HTML_WRAPPER/);const a=randomBytes(32);assert.throws(()=>verifyInnerHtml(bad,a,a),/TWO_DISTINCT_OWNER_TOKENS/);
});
test('keygen actual CLI creates two separate owner-only secret files, no overwrite',()=>{
 const d=fs.mkdtempSync(path.join(os.tmpdir(),'cybra-portable-test-'));try{
 fs.mkdirSync(path.join(d,'a'));fs.mkdirSync(path.join(d,'b'));const a=path.join(d,'a','key'),b=path.join(d,'b','key');
 const run=(...args)=>spawnSync(process.execPath,[new URL('./portable.mjs',import.meta.url).pathname,...args],{env:{PATH:process.env.PATH,HOME:d},encoding:'utf8',timeout:10000});
 assert.notEqual(run('--keygen',a,path.join(d,'a','same-directory')).status,0);const r=run('--keygen',a,b);assert.equal(r.status,0,r.stdout);
 const ka=fs.readFileSync(a,'utf8'),kb=fs.readFileSync(b,'utf8');assert.match(ka,/^[0-9a-f]{64}\n$/);assert.notEqual(ka,kb);assert.equal(r.stdout.includes(ka.trim()),false);assert.equal(r.stdout.includes(kb.trim()),false);
 if(process.platform!=='win32')assert.equal(fs.statSync(a).mode&0o077,0);
 assert.notEqual(run('--keygen',a,b).status,0);assert.equal(fs.readFileSync(a,'utf8'),ka);assert.notEqual(run('--main','true').status,0);
 }finally{fs.rmSync(d,{recursive:true,force:true});}
});

