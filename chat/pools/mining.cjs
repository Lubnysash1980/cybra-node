'use strict';

const {createHash} = require('node:crypto');
const hex256 = /^[a-f0-9]{64}$/;

function target(value) {
  if (typeof value !== 'string' || !hex256.test(value) || /^0+$/.test(value)) {
    throw new TypeError('Expected a nonzero 256-bit lowercase hex target');
  }
  return BigInt('0x' + value);
}

function verifyShare(job, nonce) {
  if (typeof nonce !== 'string' || !/^[a-f0-9]{16}$/.test(nonce)) {
    throw new TypeError('Expected a 64-bit lowercase hex nonce');
  }
  const hash = createHash('sha256').update('CYBRA-POOL-PROOF-v1\0')
    .update(Buffer.from(job.challenge + job.templateHash + nonce, 'hex')).digest('hex');
  const value = BigInt('0x' + hash);
  const shareTarget = target(job.shareTarget);
  return {
    nonce,
    hash,
    meetsShareTarget: value <= shareTarget,
    meetsBlockTarget: value <= target(job.blockTarget),
    work: ((1n << 256n) / (shareTarget + 1n)).toString(),
  };
}

module.exports = {target, hex256, verifyShare};
