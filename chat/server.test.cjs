'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const {once}=require('node:events');
const {createChat}=require('./server.cjs');
test('local chat: health, validation, origin, history, restart',async t=>{
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'cybra-chat-'));
 let server;
 t.after(async()=>{if(server?.listening)await new Promise(r=>server.close(r));fs.rmSync(dir,{recursive:true,force:true});});
 async function start(){server=createChat({dir});server.listen(0,'127.0.0.1');await once(server,'listening');return 'http://127.0.0.1:'+server.address().port;}
 let base=await start();
 assert.equal((await fetch(base+'/health')).status,200);
 assert.equal((await fetch(base+'/')).status,200);
 assert.equal((await fetch(base+'/client.js')).status,200);
 const post=(text,headers={})=>fetch(base+'/api/messages',{method:'POST',headers:{'Content-Type':'application/json',...headers},body:JSON.stringify({text})});
 assert.equal((await post('')).status,400);
 assert.equal((await post('x'.repeat(2001))).status,400);
 assert.equal((await post('test',{Origin:'https://example.com'})).status,403);
 assert.equal((await post('Привіт CYBRA')).status,201);
 assert.equal((await (await fetch(base+'/api/messages')).json()).messages[0].text,'Привіт CYBRA');
 await new Promise(r=>server.close(r));base=await start();
 assert.equal((await (await fetch(base+'/api/messages')).json()).messages.length,1);
 assert.equal((await fetch(base+'/unknown')).status,404);
});
