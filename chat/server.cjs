'use strict';
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const {createHash, randomBytes, randomUUID} = require('node:crypto');
function createChat({dir = path.join(os.homedir(), '.local/share/cybra-chat'), identityPort = 0} = {}) {
  if (!Number.isInteger(identityPort) || identityPort < 0 || identityPort > 65535) throw new Error('Invalid CYBRA ID port');
  fs.mkdirSync(dir, {recursive:true, mode:0o700});
  const lobby = path.join(dir, 'messages.json');
  const rooms = path.join(dir, 'rooms');
  fs.mkdirSync(rooms, {recursive:true, mode:0o700});

  function roomFile(key) {
    const hash = createHash('sha256').update(key).digest('hex');
    return path.join(rooms, hash + '.json');
  }

  function readHistory(file) {
    const messages = JSON.parse(fs.readFileSync(file, 'utf8'));
    if (!Array.isArray(messages)) throw new Error('Invalid chat history');
    return messages;
  }

  async function getIdentity(req) {
    const session = req.headers.cookie?.split(';').map(value => value.trim())
      .find(value => /^cybra_session=[A-Za-z0-9._%-]+$/.test(value));
    if (!session) return null;
    const response = await fetch('http://127.0.0.1:' + identityPort + '/api/me', {
      headers:{Cookie:session},
      redirect:'error',
      signal:AbortSignal.timeout(2500),
    });
    if ([401, 403, 404].includes(response.status)) return null;
    if (!response.ok) throw new Error('CYBRA ID unavailable');
    const data = await response.json();
    return data.authenticated === true && typeof data.user?.login === 'string' ? data.user.login : null;
  }

  const assets = {'/':['index.html','text/html; charset=utf-8'],'/client.js':['client.js','text/javascript; charset=utf-8']};
  return http.createServer(async (req,res) => {
    const host = '127.0.0.1:'+req.socket.localPort;
    const send = (status, data, type='application/json; charset=utf-8') => {
      res.writeHead(status, {'Content-Type':type,'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','Content-Security-Policy':"default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"});
      res.end(type.startsWith('application/json') ? JSON.stringify(data) : data);
    };
    if(req.headers.host !== host || (req.headers.origin && req.headers.origin !== 'http://'+host)) return send(403,{error:'Local origin required'});
    try {
      const url = new URL(req.url,'http://'+host);
      if(req.method==='GET' && Object.hasOwn(assets, url.pathname)) {
        const [name,type]=assets[url.pathname]; return send(200,fs.readFileSync(path.join(__dirname,name)),type);
      }
      if(req.method==='GET' && url.pathname==='/health') return send(200,{service:'CYBRA Chat',mode:'local-test',status:'ok'});
      if (req.method === 'GET' && url.pathname === '/api/config') {
        return send(200, {identityUrl:identityPort ? 'http://127.0.0.1:' + identityPort : null});
      }
      const createRoom = req.method === 'POST' && url.pathname === '/api/rooms';
      const messagesRoute = url.pathname === '/api/messages' && ['GET', 'POST'].includes(req.method);
      if (!createRoom && !messagesRoute) return send(404, {error:'Not found'});
      let author;
      if (identityPort) {
        try { author = await getIdentity(req); }
        catch { return send(503, {error:'CYBRA ID unavailable'}); }
        if (!author) return send(401, {error:'CYBRA ID sign-in required'});
      }
      if (createRoom) {
        const key = randomBytes(32).toString('base64url');
        fs.writeFileSync(roomFile(key), '[]', {mode:0o600, flag:'wx'});
        return send(201, {key});
      }
      const key = req.headers['x-cybra-room'];
      let file = lobby;
      if (key !== undefined) {
        if (typeof key !== 'string' || !/^[A-Za-z0-9_-]{43}$/.test(key)) {
          return send(404, {error:'Room not found'});
        }
        file = roomFile(key);
        if (!fs.existsSync(file)) return send(404, {error:'Room not found'});
      } else if (identityPort) {
        return send(400, {error:'Private room required'});
      }
      if (req.method === 'GET') {
        return send(200, {messages:fs.existsSync(file) ? readHistory(file) : []});
      }
      if(!/^application\/json(?:;|$)/i.test(req.headers['content-type']||'')) return send(415,{error:'JSON required'});
      const chunks = [];
      let size = 0;
      for await(const chunk of req) {
        size+=chunk.length;
        if(size>16384) { send(413,{error:'Request too large'}); return; }
        chunks.push(chunk);
      }
      let input;
      try { input=JSON.parse(new TextDecoder('utf-8', {fatal:true}).decode(Buffer.concat(chunks, size))); } catch { return send(400,{error:'Invalid JSON'}); }
      if(!input || typeof input.text!=='string' || !input.text.trim() || input.text.length>2000) return send(400,{error:'Message must contain 1–2000 characters'});
      const message={id:randomUUID(),text:input.text.trim(),createdAt:new Date().toISOString()};
      if (author) message.author = author;
      const history = fs.existsSync(file) ? readHistory(file) : [];
      const next=[...history,message].slice(-1000);
      const tmp=file+'.tmp';
      fs.writeFileSync(tmp,JSON.stringify(next),{mode:0o600});
      fs.renameSync(tmp,file);
      return send(201,{message});
    } catch { if(!res.headersSent) send(500,{error:'Chat service error'}); else res.end(); }
  });
}
if(require.main===module) {
  const port=Number(process.env.CYBRA_CHAT_PORT||8790);
  if(!Number.isInteger(port)||port<1024||port>65535) throw new Error('Invalid port');
  const server=createChat({identityPort:Number(process.env.CYBRA_CHAT_ID_PORT || 0)});
  server.requestTimeout=15000;
  server.listen(port,'127.0.0.1',()=>console.log('CYBRA Chat local test: http://127.0.0.1:'+port));
  for(const signal of ['SIGTERM','SIGINT']) process.on(signal,()=>server.close(()=>process.exit(0)));
}
module.exports={createChat};
