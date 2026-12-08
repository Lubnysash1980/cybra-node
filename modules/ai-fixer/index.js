'use strict';
const path = require('node:path');
const ROOT = path.resolve(__dirname, '../..');

function buildTask(errorMsg, filePath) {
  if (typeof errorMsg !== 'string' || typeof filePath !== 'string' ||
      !errorMsg.trim() || !filePath.trim() ||
      errorMsg.length > 2048 || filePath.length > 512 ||
      /[\x00-\x1f\x7f]/.test(filePath) || /[\x00\x1b]/.test(errorMsg)) {
    throw new TypeError('invalid diagnostic');
  }
  return ['task', '[AI-FIX REQUEST] Помилка в ' + filePath + ': ' + errorMsg];
}

function submitDiagnostic(errorMsg, filePath, options = {}) {
  let args;
  try { args = buildTask(errorMsg, filePath); }
  catch { return { status: 'invalid', completed: false }; }
  // Only a test double is supported until the CLI contract is independently reviewed.
  if (typeof options.runner !== 'function') {
    return { status: 'blocked_pending_review', completed: false };
  }
  try {
    const execution = options.runner('cybra-it', args, {
      cwd: ROOT, shell: false, timeout: 10000, stdio: 'ignore'
    });
    if (!execution || execution.status !== 0 || execution.error || execution.signal) {
      return { status: 'dispatch_failed', completed: false };
    }
    return { status: 'cli_exit_ok_unverified', completed: false };
  } catch {
    return { status: 'dispatch_failed', completed: false };
  }
}

// Legacy callers expect a boolean indicating completion, not submission.
async function fixCode(errorMsg, filePath) {
  const result = submitDiagnostic(errorMsg, filePath);
  console.log('[ai-fixer] ' + result.status);
  return false;
}
module.exports = { fixCode, buildTask, submitDiagnostic };
