'use strict';
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const {randomUUID} = require('node:crypto');
function createChat({dir = path.join(os.homedir(), '.local/share/cybra-chat')} = {}) {
  fs.mkdirSync(dir, {recursive:true, mode:0o700});
  const file = path.join(dir,'messages.json');
  let messages = fs.existsSync(file) ? JSON.parse(fs.readFileSync(file,'utf8')) : [];
  if (!Array.isArray(messages)) throw new Error('Invalid chat history');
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
      if(req.method==='GET' && url.pathname==='/api/messages') return send(200,{messages});
      if(req.method==='POST' && url.pathname==='/api/messages') {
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
        const next=[...messages,message].slice(-1000);
        const tmp=file+'.tmp';
        fs.writeFileSync(tmp,JSON.stringify(next),{mode:0o600});
        fs.renameSync(tmp,file);
        messages=next;
        return send(201,{message});
      }
      return send(404,{error:'Not found'});
    } catch { if(!res.headersSent) send(500,{error:'Chat service error'}); else res.end(); }
  });
}
if(require.main===module) {
  const port=Number(process.env.CYBRA_CHAT_PORT||8790);
  if(!Number.isInteger(port)||port<1024||port>65535) throw new Error('Invalid port');
  const server=createChat();
  server.requestTimeout=15000;
  server.listen(port,'127.0.0.1',()=>console.log('CYBRA Chat local test: http://127.0.0.1:'+port));
  for(const signal of ['SIGTERM','SIGINT']) process.on(signal,()=>server.close(()=>process.exit(0)));
}
module.exports={createChat};
