const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '../..');
const aiFixer = fs.readFileSync(path.join(root, 'modules/ai-fixer/index.js'), 'utf8');
const rpc = fs.readFileSync(path.join(root, 'modules/rpc/index.js'), 'utf8');

test('AI task dispatch does not interpolate input into a shell command', () => {
  assert.ok(aiFixer.includes("execFileSync('cybra-it', ['task', taskText]"));
  assert.doesNotMatch(aiFixer, /execSync\\(/);
});

test('BSC RPC selection verifies chain ID and does not log raw endpoint URLs', () => {
  assert.match(rpc, /network\\.chainId !== BigInt\\(BSC_CHAIN_ID\\)/);
  assert.match(rpc, /function rpcLabel\\(rawUrl\\)/);
  assert.match(rpc, /connected to \\$\\{label\\}/);
  assert.doesNotMatch(rpc, /connected to \\$\\{url\\}/);
});
