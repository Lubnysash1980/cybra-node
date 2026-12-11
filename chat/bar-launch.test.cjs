'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const {spawn} = require('node:child_process');
const net = require('node:net');
const root = path.resolve(__dirname, '..');
test('BAR chat starts independently of wallet setup and working directory', {timeout:15000}, async () => {
  const home = await fs.mkdtemp(path.join(os.tmpdir(), 'cybra-chat-bar-'));
  let child;
  try {
    const port = await new Promise((resolve,reject) => {
      const s = net.createServer();
      s.once('error',reject);
      s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(e=>e?reject(e):resolve(p));});
    });
    child=spawn('bash',[path.join(root,'bar'),'--chat'],{
      cwd:home,env:{PATH:process.env.PATH,HOME:home,CYBRA_CHAT_PORT:String(port)},
      stdio:['ignore','pipe','pipe']
    });
    const closed=new Promise(resolve=>child.once('close',resolve));
    try {
      let ready=false, stderr='';
      child.stderr.on('data',c=>stderr+=c);
      for(let i=0;i<60;i++){
        if(child.exitCode!==null) break;
        try{
          const r=await fetch('http://127.0.0.1:'+port+'/health',{signal:AbortSignal.timeout(250)});
          if(r.ok){const data=await r.json();assert.equal(data.service,'CYBRA Chat');ready=true;break;}
        }catch{}
        await new Promise(r=>setTimeout(r,100));
      }
      assert.ok(ready,stderr || 'Local chat failed health check');
      assert.equal(await fs.stat(path.join(home,'.local/share/cybra-chat')).then(s=>s.isDirectory()),true);
    }finally{child.kill('SIGKILL');await closed;}
  }finally{await fs.rm(home,{recursive:true,force:true});}
});
