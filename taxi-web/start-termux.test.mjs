import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtemp, readFile, rm, stat } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createInterface } from 'node:readline';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

test('Termux launcher provisions private demo accounts and reuses them on restart', {timeout:20000}, async () => {
  const dir = await mkdtemp(join(tmpdir(),'cybra-termux-test-'));
  const launcher = fileURLToPath(new URL('./start-termux.sh',import.meta.url));
  const env = {...process.env,CYBRA_TAXI_DEMO_DIR:dir};
  const address = 'http://127.0.0.1:3715';
  const keysPath = join(dir,'keys.json');

  async function checkLaunch(check) {
    const watchdog = AbortSignal.timeout(8000);
    const child = spawn('bash',[launcher,'--demo'],{env,cwd:dir,stdio:['ignore','pipe','pipe']});
    const closed = new Promise(resolve => child.once('close',resolve));
    const stop = () => child.kill('SIGKILL');
    watchdog.addEventListener('abort',stop,{once:true});
    const output = createInterface({input:child.stdout});
    let stderr = '';
    child.stderr.setEncoding('utf8').on('data',chunk => { stderr += chunk; });
    try {
      let listening = false;
      for await (const line of output) {
        if (line === 'CYBRA Taxi · ' + address) {
          listening = true;
          break;
        }
      }
      assert.ok(listening,stderr || 'The launcher did not start the server');
      await check(watchdog);
    } finally {
      watchdog.removeEventListener('abort',stop);
      child.kill('SIGKILL');
      await closed;
    }
  }

  try {
    let firstKeys;
    await checkLaunch(async signal => {
      assert.equal((await stat(keysPath)).mode & 0o777,0o600);
      firstKeys = JSON.parse(await readFile(keysPath,'utf8'));
      assert.deepEqual(Object.keys(firstKeys).sort(),['admin','client','driver','owner']);
      for (const [role,token] of Object.entries(firstKeys)) {
        const ui = await fetch(address + '/?role=' + role,{signal});
        assert.equal(ui.status,200);
        assert.match(await ui.text(),/<title>CYBRA Taxi<\/title>/);
        const login = await fetch(address + '/api/session',{
          signal,method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({role,token})
        });
        assert.equal(login.status,200);
        assert.equal((await login.json()).account.role,role);
        if (role === 'client') {
          const cookie = login.headers.get('set-cookie').split(';')[0];
          const dashboard = await fetch(address + '/api/dashboard',{signal,headers:{Cookie:cookie}});
          assert.equal((await dashboard.json()).verified,true);
        }
      }
    });
    await checkLaunch(async signal => {
      assert.deepEqual(JSON.parse(await readFile(keysPath,'utf8')),firstKeys);
      const response = await fetch(address + '/api/session',{
        signal,method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({role:'client',token:firstKeys.client})
      });
      assert.equal(response.status,200);
    });
  } finally {
    await rm(dir,{recursive:true,force:true});
  }
});
