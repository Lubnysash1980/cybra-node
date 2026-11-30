'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '../..');
const source = fs.readFileSync(path.join(root, 'ai-pool-manager.js'), 'utf8');

test('Pancake manager uses the shared BSC-validated RPC selector', () => {
  assert.match(source, /require\('\.\/modules\/rpc'\)/);
  assert.match(source, /network\.chainId !== 56n/);
  assert.doesNotMatch(source, /console\.log\([^\n]*\$\{url\}/);
});

test('V2 liquidity uses non-zero slippage bounds and waits for receipt', () => {
  assert.match(source, /amountAMin = amountA \* BigInt\(10000 - slippageBps\)/);
  assert.match(source, /amountBMin = amountB \* BigInt\(10000 - slippageBps\)/);
  assert.match(source, /waitForTransaction\(hash, 1, 120000\)/);
  assert.doesNotMatch(source, /amountA, amountB, 0, 0,/);
});

test('V3 position sorts tokens and selects the one-sided range from token order', () => {
  assert.match(source, /tokenA\.sortsBefore\(tokenB\)/);
  assert.match(source, /calculatePositionTicks\(slot0\.tick, pool\.tickSpacing, delta, isToken0\)/);
  assert.match(source, /amount0: isToken0 \? amountDesired\.toString\(\) : '0'/);
  assert.match(source, /amount1: isToken0 \? '0' : amountDesired\.toString\(\)/);
});

test('AI-generated wallet actions are validated and separately confirmed', () => {
  assert.match(source, /const approved = await confirm/);
  assert.match(source, /loadTokenInfo\(p\.token\)/);
  assert.match(source, /loadTokenInfo\(p\.quoteToken\)/);
  assert.match(source, /loadTokenInfo\(p\.tokenA\)/);
  assert.match(source, /loadTokenInfo\(p\.tokenB\)/);
});
