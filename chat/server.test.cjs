'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const http=require('node:http');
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

test('decodes split UTF-8 and rejects malformed bytes', async t => {
 const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'cybra-chat-'));
 const server = createChat({dir});
 t.after(async () => {
  await new Promise(resolve => server.close(resolve));
  fs.rmSync(dir, {recursive:true, force:true});
 });
 server.listen(0, '127.0.0.1');
 await once(server, 'listening');
 const port = server.address().port;

 function post(first, second) {
  return new Promise((resolve, reject) => {
   const request = http.request({
    host:'127.0.0.1', port, path:'/api/messages', method:'POST',
    headers:{'Content-Type':'application/json'},
   }, async response => {
    try {
     const chunks = [];
     for await (const chunk of response) chunks.push(chunk);
     resolve({status:response.statusCode, body:JSON.parse(Buffer.concat(chunks))});
    } catch (error) {
     reject(error);
    }
   });
   request.on('error', reject);
   request.write(first);
   request.end(second);
  });
 }

 const message = 'Привіт 🌻';
 const bytes = Buffer.from(JSON.stringify({text:message}));
 const split = bytes.indexOf(Buffer.from('🌻')) + 2;
 const result = await post(bytes.subarray(0, split), bytes.subarray(split));
 assert.equal(result.status, 201);
 assert.equal(result.body.message.text, message);
 assert.equal((await post(Buffer.concat([Buffer.from('{"text":"'), Buffer.from([0xff])]), '"}')).status, 400);
 assert.equal((await fetch('http://127.0.0.1:' + port + '/constructor')).status, 404);
});
