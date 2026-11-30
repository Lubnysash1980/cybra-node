const test = require('node:test');
const assert = require('node:assert/strict');

test('PancakeSwap EVM SDK modules resolve and expose required V2/V3 APIs', () => {
  const { ethers } = require('ethers');
  const { ChainId } = require('@pancakeswap/chains');
  const { Token } = require('@pancakeswap/swap-sdk-core');
  const {
    Pool,
    Position,
    NonfungiblePositionManager,
    FeeAmount,
    nearestUsableTick
  } = require('@pancakeswap/v3-sdk');
  const { bscTokens } = require('@pancakeswap/tokens');

  assert.equal(typeof ethers.JsonRpcProvider, 'function');
  assert.equal(typeof ethers.Wallet, 'function');
  assert.ok(ChainId.BSC);
  assert.equal(typeof Token, 'function');
  assert.equal(typeof Pool, 'function');
  assert.equal(typeof Position, 'function');
  assert.equal(typeof NonfungiblePositionManager.addCallParameters, 'function');
  assert.equal(typeof nearestUsableTick(0, 60), 'number');
  assert.ok(FeeAmount);
  assert.ok(bscTokens);
});

test('PancakeSwap V2/V3 integration files use the declared SDK imports', () => {
  const fs = require('node:fs');
  const path = require('node:path');
  const root = path.resolve(__dirname, '../..');
  for (const file of ['ai-pool-manager.js', 'pancake-v3-pool-creator.js']) {
    const source = fs.readFileSync(path.join(root, file), 'utf8');
    assert.match(source, /require\(['"]@pancakeswap\/v3-sdk['"]\)/);
    assert.match(source, /require\(['"]@pancakeswap\/swap-sdk-core['"]\)/);
  }
});
