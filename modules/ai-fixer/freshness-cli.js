'use strict';
const fs = require('node:fs');
const { initialize, advance, status } = require('./freshness-checkpoint');
const { sync } = require('./freshness-sync');
const MAX = 1024 * 1024;
function input() {
  const chunks = [];
  let size = 0;
  const buf = Buffer.alloc(8192);
  for (;;) {
    const n = fs.readSync(0, buf, 0, buf.length, null);
    if (!n) break;
    size += n;
    if (size > MAX) throw new Error('snapshot too large');
    chunks.push(Buffer.from(buf.subarray(0,n)));
  }
  return JSON.parse(Buffer.concat(chunks).toString('utf8'));
}
try {
  const [command, directory, version, ...extra] = process.argv.slice(2);
  if (!directory || (command === 'sync' ? extra.length !== 2 : extra.length !== 0)) throw new Error('invalid arguments');
  let result;
  if (command === 'init' && version === undefined) result = initialize(directory);
  else if (command === 'status' && version === undefined) result = status(directory);
  else if (command === 'sync' && /^(0|[1-9][0-9]*)$/.test(version || '')) {
    result = sync(directory, Number(version), extra[0], extra[1]);
  }
  else if (command === 'stage' && /^(0|[1-9][0-9]*)$/.test(version || '')) {
    const rows = input();
    result = advance(directory, Number(version), rows);
  } else throw new Error('invalid arguments');
  process.stdout.write(JSON.stringify(result) + '\n');
} catch (e) {
  process.stderr.write('freshness checkpoint rejected: ' + (e.code || e.name) + '\n');
  process.exitCode = 1;
}
