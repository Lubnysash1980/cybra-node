'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { reconcile } = require('./freshness-reconcile');
const a = {component_id:'module_405_task_engine', status:'review_due'};
const b = {component_id:'module_128_dashboard', status:'review_due'};
const idA = 'freshness.module_405_task_engine';
const idB = 'freshness.module_128_dashboard';

test('first cycle creates exactly one proposal per due component', () => {
  const r = reconcile([a,b], []);
  assert.equal(r.new_proposals.length,2);
  assert.deepEqual(r.pending_ids,[idB,idA]);
  assert.deepEqual(r.repeated_ids,[]);
});
test('same checkpoint across cycles never creates duplicate proposals', () => {
  const first = reconcile([a],[]);
  const restored = JSON.parse(JSON.stringify(first.pending_ids));
  const second = reconcile([a,b],restored);
  assert.equal(second.new_proposals.length,1);
  assert.equal(second.new_proposals[0].diagnostic_id,idB);
  assert.deepEqual(second.repeated_ids,[idA]);
  const third = reconcile([b,a],second.pending_ids);
  assert.deepEqual(third.new_proposals,[]);
  assert.deepEqual(third.repeated_ids,[idB,idA]);
});
test('missing or current component does not close an open diagnostic', () => {
  for (const rows of [[],[{...a,status:'current'}]]) {
    const r = reconcile(rows,[idA]);
    assert.deepEqual(r.unconfirmed_ids,[idA]);
    assert.deepEqual(r.pending_ids,[idA]);
    assert.equal(r.completed_count,0);
  }
});
test('reappearing pending diagnostic retains identity', () => {
  const middle = reconcile([],[idA]);
  const r = reconcile([a],middle.pending_ids);
  assert.deepEqual(r.new_proposals,[]);
  assert.deepEqual(r.repeated_ids,[idA]);
});
test('checkpoint rejects duplicate and malformed IDs', () => {
  for (const ids of [null,[idA,idA],['../invalid'],[123]]) {
    assert.throws(()=>reconcile([a],ids),TypeError);
  }
});
test('reconciliation does not mutate inputs', () => {
  const rows = Object.freeze([Object.freeze(a)]);
  const prior = Object.freeze([idB]);
  assert.deepEqual(reconcile(rows,prior).pending_ids,[idB,idA]);
  assert.deepEqual(prior,[idB]);
});
