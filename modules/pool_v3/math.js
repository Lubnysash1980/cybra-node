'use strict';

const Q96 = 1n << 96n;
const MIN_TICK = -887272;
const MAX_TICK = 887272;

function sqrtBigInt(value) {
  if (typeof value !== 'bigint' || value < 0n) throw new TypeError('value must be a non-negative bigint');
  if (value < 2n) return value;
  let x0 = value >> 1n;
  let x1 = (x0 + value / x0) >> 1n;
  while (x1 < x0) {
    x0 = x1;
    x1 = (x0 + value / x0) >> 1n;
  }
  return x0;
}

function sqrtPriceX96FromQuotePrice(priceHuman, decimals0, decimals1, token0IsCybra) {
  if (!Number.isInteger(decimals0) || decimals0 < 0 || decimals0 > 36 ||
      !Number.isInteger(decimals1) || decimals1 < 0 || decimals1 > 36) {
    throw new RangeError('token decimals must be integers between 0 and 36');
  }
  const price18 = require('ethers').parseUnits(String(priceHuman), 18);
  if (price18 <= 0n) throw new RangeError('initial price must be greater than zero');
  const unit18 = 10n ** 18n;
  const unit0 = 10n ** BigInt(decimals0);
  const unit1 = 10n ** BigInt(decimals1);
  // priceHuman is quote-token units per one CYBRA token.
  const numerator = token0IsCybra ? price18 * unit1 : unit18 * unit1;
  const denominator = token0IsCybra ? unit18 * unit0 : price18 * unit0;
  const ratioX192 = (numerator * Q96 * Q96) / denominator;
  if (ratioX192 <= 0n) throw new RangeError('initial price is outside supported precision');
  return sqrtBigInt(ratioX192);
}

function calculatePositionTicks(currentTick, tickSpacing, delta, token0IsCybra) {
  if (!Number.isInteger(currentTick) || !Number.isInteger(tickSpacing) ||
      tickSpacing <= 0 || !Number.isInteger(delta) || delta <= 0) {
    throw new RangeError('invalid tick, spacing, or range delta');
  }
  const minUsable = Math.ceil(MIN_TICK / tickSpacing) * tickSpacing;
  const maxUsable = Math.floor(MAX_TICK / tickSpacing) * tickSpacing;
  const round = value => Math.round(value / tickSpacing) * tickSpacing;
  let tickLower;
  let tickUpper;

  if (token0IsCybra) {
    tickLower = Math.max(minUsable, round(currentTick + delta));
    if (tickLower <= currentTick) tickLower = Math.ceil((currentTick + 1) / tickSpacing) * tickSpacing;
    tickUpper = Math.max(round(currentTick + 2 * delta), tickLower + tickSpacing);
  } else {
    tickUpper = Math.min(maxUsable, round(currentTick - delta));
    if (tickUpper >= currentTick) tickUpper = Math.floor((currentTick - 1) / tickSpacing) * tickSpacing;
    tickLower = Math.min(round(currentTick - 2 * delta), tickUpper - tickSpacing);
  }

  if (tickLower < minUsable || tickUpper > maxUsable || tickLower >= tickUpper ||
      (token0IsCybra ? tickLower <= currentTick : tickUpper >= currentTick)) {
    throw new RangeError('requested position range is outside supported tick bounds');
  }
  return { tickLower, tickUpper };
}

module.exports = { sqrtBigInt, sqrtPriceX96FromQuotePrice, calculatePositionTicks };
