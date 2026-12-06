import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { pathToFileURL } from 'node:url';

const site = 'https://misto-doshka-ua.outstandingsandpiper4.chatgpt.site';
const run = promisify(execFile);
async function get(path) {
  const { stdout } = await run('curl', [
    '--silent', '--show-error', '--max-time', '12', '--retry', '1', '--retry-max-time', '18',
    '--max-filesize', '4000000', '--write-out', '\n%{http_code}', site + path
  ], { maxBuffer: 4_500_000, encoding: 'utf8' });
  const at = stdout.lastIndexOf('\n');
  return { code: Number(stdout.slice(at + 1)), body: stdout.slice(0, at) };
}
const revisions = /^[a-f0-9]{16}$/;
export function verifyVersion(page, api) {
  if (page.code !== 200 || api.code !== 200) throw new Error('Homepage or version endpoint not reachable');
  const value = JSON.parse(api.body);
  const htmlBuild = /data-board-build="([a-f0-9]{16})"/.exec(page.body)?.[1];
  if (value.site !== 'cybra-board' || typeof value.build !== 'string' ||
      !revisions.test(value.build) || value.build !== htmlBuild)
    throw new Error('Published page and API revision do not match');
  return value.build;
}
export async function smoke(read = get) {
  const [page, api, ...responses] = await Promise.all([
    read('/'), read('/api/site-version'),
    ...[['/api/ads'], ['/api/clips'], ['/manifest.webmanifest'], ['/api/orders'],
        ['/contracts'], ['/fee-vault-settings']].map(([path]) => read(path))
  ]);
  const revision = verifyVersion(page, api);
  const [ads, clips, pwa, orders, contracts, ledger] = responses;
  if (ads.code !== 200 || !Array.isArray(JSON.parse(ads.body))) throw new Error('Catalog is unavailable');
  if (clips.code !== 200 || !Array.isArray(JSON.parse(clips.body).clips)) throw new Error('Clips is unavailable');
  if (pwa.code !== 200 || JSON.parse(pwa.body).display !== 'standalone') throw new Error('Installable app manifest is unavailable');
  if (orders.code !== 401 || contracts.code !== 404 || ledger.code !== 404) throw new Error('Guest access protections changed');
  return revision;
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    let revision;
    for (let attempt = 0; attempt < 2; attempt++) {
      try { revision = await smoke(); break; }
      catch (error) {
        if (attempt) throw error;
        await new Promise(resolve => setTimeout(resolve, 2000));
      }
    }
    console.log('CYBRA board: public HTTPS checks passed. Published revision: ' + revision);
  } catch (error) {
    console.error('CYBRA board check failed:', error.message);
    process.exitCode = 1;
  }
}
