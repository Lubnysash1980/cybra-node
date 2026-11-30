'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { sqrtPriceX96FromQuotePrice, calculatePositionTicks } = require('../../modules/pool_v3/math');

const Q96 = 1n << 96n;

test('1:1 price with equal decimals maps to Q96', () => {
  assert.equal(sqrtPriceX96FromQuotePrice('1', 18, 18, true), Q96);
});

test('quote price accounts for token decimal differences', () => {
  const forward = sqrtPriceX96FromQuotePrice('1', 18, 6, true);
  const reverse = sqrtPriceX96FromQuotePrice('1', 6, 18, false);
  assert.equal(forward, Q96 / 1000000n);
  assert.equal(reverse, Q96 * 1000000n);
});

test('rejects zero price and invalid decimal counts', () => {
  assert.throws(() => sqrtPriceX96FromQuotePrice('0', 18, 18, true));
  assert.throws(() => sqrtPriceX96FromQuotePrice('1', 37, 18, true));
});

test('token0-only liquidity range is above current tick', () => {
  const ticks = calculatePositionTicks(0, 60, 120, true);
  assert.ok(ticks.tickLower > 0);
  assert.ok(ticks.tickUpper > ticks.tickLower);
});

test('token1-only liquidity range is below current tick', () => {
  const ticks = calculatePositionTicks(0, 60, 120, false);
  assert.ok(ticks.tickUpper < 0);
  assert.ok(ticks.tickLower < ticks.tickUpper);
});

test('rejects a range beyond Uniswap tick bounds', () => {
  assert.throws(() => calculatePositionTicks(887200, 60, 1000, true));
});
