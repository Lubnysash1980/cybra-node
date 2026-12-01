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

test('private rooms isolate messages and persist across restarts', async t => {
 const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'cybra-chat-'));
 let server;
 t.after(async () => {
  if (server?.listening) await new Promise(resolve => server.close(resolve));
  fs.rmSync(dir, {recursive:true, force:true});
 });
 async function start() {
  server = createChat({dir});
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  return 'http://127.0.0.1:' + server.address().port;
 }
 let base = await start();
 const request = (endpoint, options) => fetch(base + endpoint, options);
 async function newRoom() {
  const response = await request('/api/rooms', {method:'POST'});
  assert.equal(response.status, 201);
  return (await response.json()).key;
 }
 const first = await newRoom();
 const second = await newRoom();
 assert.match(first, /^[A-Za-z0-9_-]{43}$/);
 assert.notEqual(first, second);
 const headers = {'X-CYBRA-Room':first, 'Content-Type':'application/json'};
 assert.equal((await request('/api/messages', {method:'POST', headers, body:'{"text":"Приватне"}'})).status, 201);
 const read = async key => (await (await request('/api/messages', {
  headers:key ? {'X-CYBRA-Room':key} : {},
 })).json()).messages;
 assert.deepEqual(await read(second), []);
 assert.deepEqual(await read(), []);
 assert.equal((await request('/api/messages', {headers:{'X-CYBRA-Room':'a'.repeat(43)}})).status, 404);
 await new Promise(resolve => server.close(resolve));
 base = await start();
 assert.equal((await read(first))[0].text, 'Приватне');
});

test('CYBRA ID mode checks the session and binds messages to the verified login', async t => {
 const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'cybra-chat-'));
 const id = http.createServer((req, res) => {
  assert.equal(req.url, '/api/me');
  assert.equal(req.headers.cookie, 'cybra_session=valid');
  res.writeHead(200, {'Content-Type':'application/json'});
  res.end(JSON.stringify({authenticated:true,user:{login:'cybra-user'}}));
 });
 id.listen(0,'127.0.0.1');
 await once(id, 'listening');
 const server = createChat({dir, identityPort:id.address().port});
 server.listen(0, '127.0.0.1');
 await once(server, 'listening');
 t.after(async () => {
  await new Promise(resolve => server.close(resolve));
  if (id.listening) await new Promise(resolve => id.close(resolve));
  fs.rmSync(dir, {recursive:true, force:true});
 });
 const base = 'http://127.0.0.1:' + server.address().port;
 const room = options => fetch(base + '/api/rooms', {method:'POST', ...options});
 assert.equal((await room()).status, 401);
 const headers = {Cookie:'other=ignored; cybra_session=valid'};
 assert.equal((await fetch(base + '/api/messages', {headers})).status, 400);
 const created = await room({headers});
 assert.equal(created.status, 201);
 const {key} = await created.json();
 assert.equal((await fetch(base + '/api/messages', {headers:{'X-CYBRA-Room':key}})).status, 401);
 const sent = await fetch(base + '/api/messages', {
  method:'POST',
  headers:{...headers, 'X-CYBRA-Room':key, 'Content-Type':'application/json'},
  body:JSON.stringify({text:'Hello',author:'unverified'}),
 });
 assert.equal(sent.status, 201);
 assert.equal((await sent.json()).message.author, 'cybra-user');
 await new Promise(resolve => id.close(resolve));
 assert.equal((await room({headers})).status, 503);
});
