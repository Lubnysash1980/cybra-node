'use strict';
const fs = require('node:fs');
const path = require('node:path');
const { reconcile } = require('./freshness-reconcile');
const NAME = 'neuro-freshness-checkpoint.json';

// Caller supplies an existing private, trusted NEURO ctl directory.
// This is metadata, not a task queue. No live scheduler or executor is called.
function read(file) {
  const fd = fs.openSync(file, fs.constants.O_RDONLY | fs.constants.O_NOFOLLOW);
  try {
    const st = fs.fstatSync(fd);
    if (!st.isFile() || st.size > 262144 || (st.mode & 0o077))
      throw new Error('invalid checkpoint file');
    const data = JSON.parse(fs.readFileSync(fd, 'utf8'));
    if (!data || data.schema !== 1 || !Number.isSafeInteger(data.version) ||
        data.version < 0 || data.version >= Number.MAX_SAFE_INTEGER)
      throw new Error('invalid checkpoint version');
    if (data.source_commit !== undefined && (typeof data.source_commit !== 'string' || !/^[0-9a-f]{40}$/.test(data.source_commit)))
      throw new Error('invalid source commit');
    reconcile([], data.pending_ids);
    return data;
  } finally { fs.closeSync(fd); }
}

function locked(directory, fn) {
  const dir = path.resolve(directory);
  const st = fs.lstatSync(dir);
  if (!st.isDirectory() || (st.mode & 0o022))
    throw new Error('untrusted checkpoint directory');
  const file = path.join(dir, NAME);
  const lock = file + '.lock';
  const fd = fs.openSync(lock, 'wx', 0o600);
  try { return fn(file, dir); }
  finally { fs.closeSync(fd); fs.unlinkSync(lock); }
}

function write(file, dir, data) {
  const temp = file + '.tmp';
  const fd = fs.openSync(temp, 'wx', 0o600);
  try {
    try {
      fs.writeFileSync(fd, JSON.stringify(data) + '\n');
      fs.fsyncSync(fd);
    } finally { fs.closeSync(fd); }
    fs.renameSync(temp, file);
    const dfd = fs.openSync(dir, 'r');
    try { fs.fsyncSync(dfd); } finally { fs.closeSync(dfd); }
  } finally {
    if (fs.existsSync(temp)) fs.unlinkSync(temp);
  }
}

function initialize(directory) {
  return locked(directory, (file, dir) => {
    try { fs.lstatSync(file); throw new Error('checkpoint already exists'); }
    catch (e) { if (e.code !== 'ENOENT') throw e; }
    const state = {schema:1, version:0, pending_ids:[]};
    write(file, dir, state);
    return state;
  });
}

function advance(directory, expectedVersion, rows, sourceCommit) {
  if (sourceCommit !== undefined && (typeof sourceCommit !== 'string' || !/^[0-9a-f]{40}$/.test(sourceCommit)))
    throw new TypeError('invalid source commit');
  if (!Number.isSafeInteger(expectedVersion) || expectedVersion < 0)
    throw new TypeError('invalid expected version');
  return locked(directory, (file, dir) => {
    const prior = read(file);
    if (prior.version !== expectedVersion) throw new Error('checkpoint conflict');
    const result = reconcile(rows, prior.pending_ids);
    const state = {schema:1, version:prior.version + 1, pending_ids:result.pending_ids};
    if (sourceCommit !== undefined) state.source_commit = sourceCommit;
    write(file, dir, state);
    return {...result, version:state.version, ...(sourceCommit === undefined ? {} : {source_commit:sourceCommit})};
  });
}
function status(directory) {
  return locked(directory, (file) => read(file));
}
module.exports = { initialize, advance, status };
