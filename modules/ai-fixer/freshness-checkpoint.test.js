'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {initialize, advance} = require('./freshness-checkpoint');
const row = {component_id:'module_405_task_engine', status:'review_due'};
function fixture(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(),'freshness-'));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  return dir;
}
test('persisted checkpoint prevents repeat across separate calls', t=>{
  const dir=fixture(t);
  assert.equal(initialize(dir).version,0);
  assert.equal(advance(dir,0,[row]).new_proposals.length,1);
  const r=advance(dir,1,[row]);
  assert.equal(r.version,2);
  assert.equal(r.new_proposals.length,0);
  assert.equal(r.repeated_ids.length,1);
});
test('stale writer rejected and current version preserved', t=>{
  const dir=fixture(t); initialize(dir); advance(dir,0,[row]);
  assert.throws(()=>advance(dir,0,[]),/conflict/);
  assert.equal(advance(dir,1,[]).unconfirmed_ids.length,1);
});
test('missing checkpoint cannot silently reset', t=>{
  const dir=fixture(t);
  assert.throws(()=>advance(dir,0,[row]),/ENOENT/);
});
test('explicit initialization cannot overwrite checkpoint', t=>{
  const dir=fixture(t); initialize(dir);
  assert.throws(()=>initialize(dir),/already exists/);
});
test('existing lock fails closed', t=>{
  const dir=fixture(t); initialize(dir);
  fs.writeFileSync(path.join(dir,'neuro-freshness-checkpoint.json.lock'),'');
  assert.throws(()=>advance(dir,0,[row]),/EEXIST/);
});
test('corruption never becomes an empty checkpoint', t=>{
  const dir=fixture(t); initialize(dir);
  fs.writeFileSync(path.join(dir,'neuro-freshness-checkpoint.json'),'bad');
  assert.throws(()=>advance(dir,0,[row]),SyntaxError);
});
