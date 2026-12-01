'use strict';

const {createHash} = require('node:crypto');

function settlement(templateHash, reward, shares) {
  if (typeof reward !== 'string' || !/^[1-9][0-9]{0,39}$/.test(reward)) {
    throw new TypeError('Reward must be a positive integer string of up to 40 digits');
  }
  if (!shares.some(share => share.meetsBlockTarget)) {
    throw new Error('Round has no verified test block candidate');
  }
  const weights = new Map();
  const digest = createHash('sha256').update('CYBRA-POOL-ROUND-v1\n' + templateHash + '\n');
  let totalWork = 0n;
  for (const share of shares) {
    const work = BigInt(share.work);
    totalWork += work;
    weights.set(share.workerId,(weights.get(share.workerId) || 0n) + work);
    digest.update(JSON.stringify([
      share.jobId,share.workerId,share.nonce,share.hash,share.shareTarget,share.blockTarget,share.work,
    ]) + '\n');
  }
  const rewardUnits = BigInt(reward);
  let remaining = rewardUnits;
  const allocations = [...weights].map(([workerId,work]) => {
    const scaled = rewardUnits * work;
    const amount = scaled / totalWork;
    remaining -= amount;
    return {workerId,work,amount,remainder:scaled % totalWork};
  });
  allocations.sort((a,b) => {
    if (a.remainder !== b.remainder) return a.remainder > b.remainder ? -1 : 1;
    return a.workerId < b.workerId ? -1 : Number(a.workerId !== b.workerId);
  });
  for (const row of allocations) {
    if (remaining === 0n) break;
    row.amount += 1n;
    remaining -= 1n;
  }
  return {
    templateHash,reward,totalWork:totalWork.toString(),shares:shares.length,
    commitment:digest.digest('hex'),
    allocations:allocations.map(({workerId,work,amount}) => ({
      workerId,work:work.toString(),amount:amount.toString(),
    })),
  };
}

module.exports = {settlement};
