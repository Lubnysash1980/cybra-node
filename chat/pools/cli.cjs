'use strict';

const {openPoolQueue} = require('./queue.cjs');

async function main() {
  const [, , filename, operation] = process.argv;
  if (!filename || !['enqueue','claim','settle','inspect','issue-mining','submit-share','settle-round'].includes(operation)) {
    throw new Error('Usage: node chat/pools/cli.cjs <database> <enqueue|claim|settle|inspect|issue-mining|submit-share|settle-round>');
  }
  let size = 0;
  const chunks = [];
  for await (const chunk of process.stdin) {
    size += chunk.length;
    if (size > 32768) throw new Error('Input exceeds 32 KiB');
    chunks.push(chunk);
  }
  const input = JSON.parse(Buffer.concat(chunks).toString('utf8'));
  process.umask(0o077);
  const queue = openPoolQueue(filename);
  try {
    const actions = {
      enqueue: () => queue.enqueue(input),
      claim: () => queue.claim(input.pool, input.leaseMs),
      settle: () => queue.settle(input),
      inspect: () => queue.inspect(input.id),
      'issue-mining': () => queue.issueMiningJob(input),
      'submit-share': () => queue.submitMiningShare(input),
      'settle-round': () => queue.settleMiningRound(input),
    };
    process.stdout.write(JSON.stringify(actions[operation]()) + '\n');
  } finally {
    queue.close();
  }
}

main().catch(error => {
  process.stderr.write(error.message + '\n');
  process.exitCode = 1;
});
