'use strict';

const {randomBytes, randomUUID} = require('node:crypto');
const {DatabaseSync} = require('node:sqlite');
const {target, hex256, verifyShare} = require('./mining.cjs');
const {settlement} = require('./settlement.cjs');

const routes = Object.freeze({
  'ledger.block': 'ledger-blocks',
  'ledger.token': 'ledger-tokens',
  'mining.share': 'mining-shares',
  'chat.assist': 'ai-chat',
  'ads.classify': 'ai-ads',
  'taxi.summarize': 'ai-taxi',
});
const maxAttempts = 5;

function encode(value) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    throw new TypeError('Expected an object');
  }
  const json = JSON.stringify(value, (_key, entry) => {
    if (!entry || typeof entry !== 'object' || Array.isArray(entry)) return entry;
    return Object.fromEntries(Object.keys(entry).sort().map(key => [key, entry[key]]));
  });
  if (Buffer.byteLength(json) > 16384) throw new RangeError('Payload exceeds 16 KiB');
  return json;
}

function openPoolQueue(filename, {now = Date.now} = {}) {
  const db = new DatabaseSync(filename);
  db.exec(`
    PRAGMA busy_timeout = 5000;
    PRAGMA journal_mode = WAL;
    CREATE TABLE IF NOT EXISTS pool_jobs (
      id TEXT PRIMARY KEY,
      source_id TEXT NOT NULL,
      kind TEXT NOT NULL,
      pool TEXT NOT NULL,
      payload TEXT NOT NULL,
      status TEXT NOT NULL DEFAULT 'queued',
      attempts INTEGER NOT NULL DEFAULT 0,
      lease_token TEXT,
      lease_until INTEGER,
      result TEXT,
      created_at INTEGER NOT NULL,
      UNIQUE (kind, source_id)
    );
    CREATE TABLE IF NOT EXISTS mining_jobs (
      id TEXT PRIMARY KEY,
      workerId TEXT NOT NULL,
      challenge TEXT NOT NULL,
      templateHash TEXT NOT NULL,
      shareTarget TEXT NOT NULL,
      blockTarget TEXT NOT NULL,
      expiresAt INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS mining_rounds (
      template_hash TEXT PRIMARY KEY,
      receipt TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS mining_jobs_by_template ON mining_jobs (templateHash);
    CREATE INDEX IF NOT EXISTS pool_jobs_next
      ON pool_jobs (pool, status, created_at, id);
  `);

  const insert = db.prepare(`
    INSERT INTO pool_jobs (id, source_id, kind, pool, payload, created_at)
    VALUES (?, ?, ?, ?, ?, ?)
    ON CONFLICT (kind, source_id) DO NOTHING
  `);
  const existing = db.prepare('SELECT id, payload, status FROM pool_jobs WHERE kind = ? AND source_id = ?');
  const expire = db.prepare(`
    UPDATE pool_jobs SET status = CASE WHEN attempts >= ? THEN 'failed' ELSE 'queued' END,
      lease_token = NULL, lease_until = NULL
    WHERE pool = ? AND status = 'leased' AND lease_until <= ?
  `);
  const claim = db.prepare(`
    UPDATE pool_jobs SET status = 'leased', lease_token = ?, lease_until = ?, attempts = attempts + 1
    WHERE id = (
      SELECT id FROM pool_jobs WHERE pool = ? AND status = 'queued'
      ORDER BY attempts, created_at, id LIMIT 1
    )
    RETURNING id, kind, pool, payload, attempts, lease_until AS leaseUntil
  `);
  const inspect = db.prepare(`
    SELECT id, kind, pool, status, attempts, result FROM pool_jobs WHERE id = ?
  `);
  const settle = db.prepare(`
    UPDATE pool_jobs SET status = CASE WHEN ? THEN 'done' WHEN attempts >= ? THEN 'failed' ELSE 'queued' END,
      result = ?, lease_token = NULL, lease_until = NULL
    WHERE id = ? AND status = 'leased' AND lease_token = ? AND lease_until > ?
  `);

  const insertMiningJob = db.prepare(`
    INSERT INTO mining_jobs (id, workerId, challenge, templateHash, shareTarget, blockTarget, expiresAt)
    VALUES (?, ?, ?, ?, ?, ?, ?)
  `);
  const getMiningJob = db.prepare('SELECT * FROM mining_jobs WHERE id = ? AND workerId = ?');

  const differentBlockTarget = db.prepare('SELECT 1 FROM mining_jobs WHERE templateHash = ? AND blockTarget <> ? LIMIT 1');
  const getRound = db.prepare('SELECT receipt FROM mining_rounds WHERE template_hash = ?');
  const insertRound = db.prepare('INSERT INTO mining_rounds (template_hash, receipt) VALUES (?, ?)');
  const roundShares = db.prepare(`
    SELECT jobs.*, pool_jobs.source_id AS sourceId,
      json_extract(pool_jobs.payload,'$.nonce') AS nonce
    FROM pool_jobs JOIN mining_jobs AS jobs ON jobs.id = json_extract(pool_jobs.payload,'$.jobId')
    WHERE pool_jobs.kind = 'mining.share' AND jobs.templateHash = ?
    ORDER BY pool_jobs.source_id
  `);

  function transaction(operation) {
    db.exec('BEGIN IMMEDIATE');
    try {
      const result = operation();
      db.exec('COMMIT');
      return result;
    } catch (error) {
      db.exec('ROLLBACK');
      throw error;
    }
  }

  function enqueue({kind, sourceId, payload}) {
    if (!Object.hasOwn(routes, kind)) throw new RangeError('Unsupported job type');
    if (typeof sourceId !== 'string' || !/^[A-Za-z0-9:._-]{1,160}$/.test(sourceId)) {
      throw new TypeError('Invalid source ID');
    }
    const body = encode(payload);
    const created = insert.run(randomUUID(), sourceId, kind, routes[kind], body, now()).changes === 1;
    const job = existing.get(kind, sourceId);
    if (job.payload !== body) throw new Error('Source ID already used with a different payload');
    return {id:job.id, pool:routes[kind], status:job.status, created};
  }

  return {
    enqueue(event) {
      if (event.kind === 'mining.share') throw new Error('Use submitMiningShare to verify mining shares');
      return enqueue(event);
    },

    issueMiningJob({workerId, templateHash, shareTarget, blockTarget, ttlMs = 60000}) {
      if (typeof workerId !== 'string' || !/^[A-Za-z0-9:._-]{1,120}$/.test(workerId)) {
        throw new TypeError('Invalid worker ID');
      }
      if (typeof templateHash !== 'string' || !hex256.test(templateHash)) {
        throw new TypeError('Invalid template hash');
      }
      if (target(blockTarget) > target(shareTarget)) throw new RangeError('Block target is easier than the share target');
      if (!Number.isInteger(ttlMs) || ttlMs < 1000 || ttlMs > 900000) throw new RangeError('Invalid mining job lifetime');
      const job = {
        id:randomUUID(), workerId, challenge:randomBytes(32).toString('hex'),
        templateHash, shareTarget, blockTarget, expiresAt:now() + ttlMs,
      };
      return transaction(() => {
        if (getRound.get(templateHash)) throw new Error('Mining round is closed');
        if (differentBlockTarget.get(templateHash,blockTarget)) throw new Error('Round block target differs');
        insertMiningJob.run(job.id, workerId, job.challenge, templateHash, shareTarget, blockTarget, job.expiresAt);
        return job;
      });
    },

    submitMiningShare({jobId, workerId, nonce}) {
      if (typeof jobId !== 'string' || typeof workerId !== 'string') throw new TypeError('Invalid mining job or worker ID');
      return transaction(() => {
        const job = getMiningJob.get(jobId, workerId);
        if (!job) return {accepted:false, reason:'unknown-job'};
        if (getRound.get(job.templateHash)) return {accepted:false, reason:'closed-round'};
        if (job.expiresAt <= now()) return {accepted:false, reason:'expired-job'};
        const share = verifyShare(job, nonce);
        if (!share.meetsShareTarget) return {accepted:false, reason:'below-target'};
        const entry = enqueue({
          kind:'mining.share',
          sourceId:job.id + ':' + nonce,
          payload:{jobId, workerId, templateHash:job.templateHash, shareTarget:job.shareTarget, ...share},
        });
        return {
          accepted:entry.created,
          reason:entry.created ? undefined : 'duplicate',
          queueId:entry.id,
          share,
        };
      });
    },

    settleMiningRound({templateHash,reward}) {
      if (typeof templateHash !== 'string' || !hex256.test(templateHash)) {
        throw new TypeError('Invalid template hash');
      }
      return transaction(() => {
        const saved = getRound.get(templateHash);
        if (saved) {
          const receipt = JSON.parse(saved.receipt);
          if (receipt.reward !== reward) throw new Error('Round already settled with a different reward');
          return receipt;
        }
        const shares = [];
        let blockTarget;
        for (const job of roundShares.iterate(templateHash)) {
          if (job.sourceId !== job.id + ':' + job.nonce) continue;
          blockTarget ??= job.blockTarget;
          if (job.blockTarget !== blockTarget) throw new Error('Round block target differs');
          const proof = verifyShare(job,job.nonce);
          if (!proof.meetsShareTarget) continue;
          shares.push({jobId:job.id,workerId:job.workerId,shareTarget:job.shareTarget,blockTarget:job.blockTarget,...proof});
        }
        const receipt = settlement(templateHash,reward,shares);
        insertRound.run(templateHash,JSON.stringify(receipt));
        return receipt;
      });
    },

    claim(pool, leaseMs = 60000) {
      if (!Object.values(routes).includes(pool)) throw new RangeError('Unknown pool');
      if (!Number.isInteger(leaseMs) || leaseMs < 1000 || leaseMs > 900000) {
        throw new RangeError('Lease must be between 1 second and 15 minutes');
      }
      const timestamp = now();
      const token = randomUUID();
      expire.run(maxAttempts, pool, timestamp);
      const job = claim.get(token, timestamp + leaseMs, pool);
      return job ? {...job, payload:JSON.parse(job.payload), token} : null;
    },

    settle({id, token, success, result = {}}) {
      if (typeof id !== 'string' || typeof token !== 'string' || typeof success !== 'boolean') {
        throw new TypeError('Invalid completion');
      }
      return settle.run(Number(success), maxAttempts, encode(result), id, token, now()).changes === 1;
    },

    inspect(id) {
      const job = inspect.get(id);
      return job ? {...job, result:job.result === null ? null : JSON.parse(job.result)} : null;
    },

    close() {
      db.close();
    },
  };
}

module.exports = {openPoolQueue};
