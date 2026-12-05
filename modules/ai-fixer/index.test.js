'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { buildTask, submitDiagnostic, fixCode } = require('./index');
test('punctuation remains literal in one argument', () => {
  const msg = 'diagnostic ; $ " & | ( )';
  const args = buildTask(msg, 'test file.js');
  assert.equal(args.length, 2);
  assert.equal(args[0], 'task');
  assert.ok(args[1].endsWith(msg));
});
test('invalid and oversized inputs are rejected', () => {
  for (const msg of ['', null, 'x'.repeat(2049), 'bad\x00text']) {
    assert.equal(submitDiagnostic(msg, 'x.js').status, 'invalid');
  }
  assert.equal(submitDiagnostic('error', 'bad\nfile').status, 'invalid');
});
test('default dispatch is blocked', () => {
  assert.deepEqual(submitDiagnostic('error', 'x.js'),
    {status:'blocked_pending_review', completed:false});
});
test('fake runner gets arguments, not shell text', () => {
  let calls = 0;
  const result = submitDiagnostic('sample & text', 'x.js', {
    runner(command, args, opts) {
      calls++;
      assert.equal(command, 'cybra-it');
      assert.deepEqual(args, buildTask('sample & text', 'x.js'));
      assert.equal(opts.shell, false);
      assert.equal(opts.timeout, 10000);
    }
  });
  assert.equal(calls, 1);
  assert.deepEqual(result, {status:'cli_exit_ok_unverified', completed:false});
});
test('runner failure never claims completion', () => {
  const r = submitDiagnostic('error', 'x.js', {runner(){throw Error('fake');}});
  assert.deepEqual(r, {status:'dispatch_failed', completed:false});
});
test('legacy return stays false and never launches CLI', async () => {
  assert.equal(await fixCode('error', 'x.js'), false);
});
