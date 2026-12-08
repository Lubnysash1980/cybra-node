'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { submitDiagnostic } = require('./index');
const run = runner => submitDiagnostic('synthetic failure', 'fixture.js', {runner});
test('missing executor fails closed', () => {
  assert.equal(submitDiagnostic('failure','fixture.js').status,'blocked_pending_review');
});
test('executor exception fails closed', () => {
  assert.deepEqual(run(() => {throw new Error('failure');}), {status:'dispatch_failed',completed:false});
});
test('nonzero exit must fail', () => {
  assert.deepEqual(run(() => ({status:1})), {status:'dispatch_failed',completed:false});
});
test('zero exit is not proof of repair', () => {
  assert.deepEqual(run(() => ({status:0})), {status:'cli_exit_ok_unverified',completed:false});
});
test('missing exit evidence must fail', () => {
  assert.deepEqual(run(() => ({})), {status:'dispatch_failed',completed:false});
});
test('invalid diagnostic never invokes executor', () => {
  assert.equal(submitDiagnostic('', 'fixture.js', {runner:()=>assert.fail('unexpected dispatch')}).status,'invalid');
});
