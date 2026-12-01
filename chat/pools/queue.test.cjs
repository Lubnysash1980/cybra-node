'use strict';

const {test} = require('node:test');
const assert = require('node:assert/strict');
const {mkdtempSync, rmSync} = require('node:fs');
const {tmpdir} = require('node:os');
const {join} = require('node:path');
const {openPoolQueue} = require('./queue.cjs');

test('routes every supported source and deduplicates identical events', t => {
  const queue = openPoolQueue(':memory:');
  t.after(() => queue.close());
  for (const [kind, pool] of [
    ['ledger.block','ledger-blocks'], ['ledger.token','ledger-tokens'],
    ['chat.assist','ai-chat'], ['ads.classify','ai-ads'], ['taxi.summarize','ai-taxi'],
  ]) {
    const job = queue.enqueue({kind, sourceId:'event:1', payload:{ref:'sample',height:1}});
    assert.equal(job.pool, pool);
    assert.equal(queue.enqueue({kind, sourceId:'event:1', payload:{height:1,ref:'sample'}}).id, job.id);
    assert.throws(() => queue.enqueue({kind,sourceId:'event:1',payload:{height:2}}), /already used/);
    assert.equal(queue.claim(pool).id, job.id);
    assert.equal(queue.claim(pool), null);
  }
  assert.throws(() => queue.enqueue({kind:'mining.share'}), /submitMiningShare/);
  assert.throws(() => queue.enqueue({kind:'shell',sourceId:'x',payload:{}}), /Unsupported/);
});

test('reclaims expired work after restart and rejects stale completion', t => {
  const dir = mkdtempSync(join(tmpdir(),'cybra-pools-'));
  const file = join(dir,'queue.sqlite');
  let clock = 1000;
  let queue = openPoolQueue(file, {now:() => clock});
  t.after(() => {
    queue.close();
    rmSync(dir,{recursive:true,force:true});
  });
  const event = {kind:'chat.assist',sourceId:'message:1',payload:{ref:'sample'}};
  queue.enqueue(event);
  const first = queue.claim('ai-chat',1000);
  queue.close();
  clock += 1000;
  queue = openPoolQueue(file,{now:() => clock});
  const next = queue.claim('ai-chat',1000);
  assert.equal(next.id,first.id);
  assert.equal(next.attempts,2);
  assert.equal(queue.settle({...first,success:true}), false);
  assert.equal(queue.settle({...next,success:true,result:{ref:'answer'}}), true);
  assert.equal(queue.enqueue(event).status,'done');
});

test('stops retrying after five failures', t => {
  const queue = openPoolQueue(':memory:');
  t.after(() => queue.close());
  const event = {kind:'taxi.summarize',sourceId:'trip:1',payload:{ref:'sample'}};
  queue.enqueue(event);
  for (let attempt = 1; attempt <= 5; attempt++) {
    const job = queue.claim('ai-taxi');
    assert.equal(job.attempts,attempt);
    assert.equal(queue.settle({...job,success:false}),true);
  }
  assert.equal(queue.claim('ai-taxi'),null);
  assert.equal(queue.enqueue(event).status,'failed');
});

test('checks mining proof targets and enqueues each valid nonce once', t => {
  let clock = 1000;
  const queue = openPoolQueue(':memory:', {now:() => clock});
  t.after(() => queue.close());
  const easy = 'f'.repeat(64);
  const hard = '1'.padStart(64,'0');
  const params = {workerId:'farm-a',templateHash:'a'.repeat(64),shareTarget:easy,blockTarget:hard,ttlMs:1000};
  assert.throws(() => queue.issueMiningJob({...params,shareTarget:hard,blockTarget:easy}), /easier/);
  const job = queue.issueMiningJob(params);
  const input = {jobId:job.id,workerId:job.workerId,nonce:'0000000000000000'};
  assert.equal(queue.submitMiningShare({...input,workerId:'farm-b'}).reason,'unknown-job');
  assert.throws(() => queue.submitMiningShare({...input,nonce:'invalid'}), /nonce/);
  const valid = queue.submitMiningShare(input);
  assert.equal(valid.accepted,true);
  assert.equal(valid.share.work,'1');
  assert.match(valid.share.hash,/^[0-9a-f]{64}$/);
  assert.equal(queue.submitMiningShare(input).reason,'duplicate');
  const pending = queue.claim('mining-shares');
  assert.equal(pending.id,valid.queueId);
  assert.equal(pending.payload.workerId,'farm-a');
  assert.equal(queue.claim('mining-shares'),null);
  const strict = queue.issueMiningJob({...params,shareTarget:hard});
  assert.equal(queue.submitMiningShare({...input,jobId:strict.id}).reason,'below-target');
  clock += 1000;
  assert.equal(queue.submitMiningShare({...input,nonce:'0000000000000001'}).reason,'expired-job');
});
