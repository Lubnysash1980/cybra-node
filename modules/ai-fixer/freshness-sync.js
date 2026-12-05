'use strict';
const fs = require('node:fs');
const {execFileSync} = require('node:child_process');
const {advance} = require('./freshness-checkpoint');
const SHA = /^[0-9a-f]{40}$/;
const MODULE = /^module_[0-9]+_[A-Za-z0-9_]+$/;

// Read Git objects only from an explicitly selected trusted local checkout.
// No fetch, checkout, hooks, component code, or executor invocation.
function inventory(directory, expectedSha) {
  if (typeof expectedSha !== 'string' || !SHA.test(expectedSha))
    throw new TypeError('expected full commit SHA');
  const root = fs.realpathSync(directory);
  const env = Object.fromEntries(Object.entries(process.env).filter(([k])=>!k.startsWith('GIT_')));
  env.GIT_OPTIONAL_LOCKS = '0';
  env.GIT_NO_LAZY_FETCH = '1';
  const git = (...args) => execFileSync('git', ['--no-replace-objects','-C',root,...args],
    {encoding:'utf8', timeout:10000, maxBuffer:1024*1024, env, stdio:['ignore','pipe','pipe']});
  if (fs.realpathSync(git('rev-parse','--show-toplevel').trim()) !== root ||
      git('rev-parse','--verify','HEAD').trim() !== expectedSha)
    throw new Error('source checkout or commit mismatch');
  const rows = [];
  for (const entry of git('ls-tree','-z',expectedSha+':modules').split('\0').filter(Boolean)) {
    const tab = entry.indexOf('\t');
    const meta = entry.slice(0,tab).split(' ');
    const name = entry.slice(tab+1);
    if (meta[0] === '040000' && meta[1] === 'tree' && MODULE.test(name)) {
      rows.push({component_id:name,status:'review_due'});
    }
  }
  if (!rows.length || rows.length > 1000) throw new Error('empty or oversized module inventory');
  return rows;
}

function sync(directory, expectedVersion, source, expectedSha) {
  const rows = inventory(source, expectedSha);
  // Git inventory is not functional evidence; all imported rows remain review-only.
  return advance(directory, expectedVersion, rows, expectedSha);
}
module.exports = { inventory, sync };
