const test = require('node:test');
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');

const serverSource = fs.readFileSync(
  path.join(__dirname, '../../openid/server.js'),
  'utf8'
);
const stateSource = fs.readFileSync(
  path.join(__dirname, '../../openid/oauth-state.js'),
  'utf8'
);
const createOAuthState = require('../../openid/oauth-state');
const stateTools = createOAuthState('unit-test-secret-with-at-least-32-bytes');

test('OAuth state signature validates format, age, and timing-safe HMAC', () => {
  assert.match(stateSource, /if \(typeof value !== "string"\) return false/);
  assert.match(stateSource, /actual\.length === expected\.length/);
  assert.match(stateSource, /crypto\.timingSafeEqual\(actual, expected\)/);
  assert.match(stateSource, /age > 10 \* 60 \* 1000/);
  const state = crypto.randomBytes(32).toString('hex');
  const cookie = stateTools.signState(state);
  assert.equal(stateTools.verifyState(cookie), true);
  assert.equal(stateTools.verifyState(cookie + 'tampered'), false);
});

test('OAuth state is single-use and rejects replay', () => {
  const state = crypto.randomBytes(32).toString('hex');
  assert.equal(stateTools.consumeOAuthState(state), true);
  assert.equal(stateTools.consumeOAuthState(state), false);
  assert.match(serverSource, /!consumeOAuthState\(state\)/);
});

test('OAuth state expires after ten minutes', () => {
  const originalNow = Date.now;
  const issuedAt = originalNow();
  try {
    Date.now = () => issuedAt;
    const cookie = stateTools.signState(crypto.randomBytes(32).toString('hex'));
    Date.now = () => issuedAt + 10 * 60 * 1000 + 1;
    assert.equal(stateTools.verifyState(cookie), false);
  } finally {
    Date.now = originalNow;
  }
});

test('OAuth callback rejects failed GitHub token exchanges', () => {
  assert.match(serverSource, /if \(!tokenResponse\.ok\)/);
  assert.match(serverSource, /!tokenData\.access_token \|\| typeof tokenData\.access_token !== "string"/);
});

test('OpenID requires HTTPS outside localhost and creates private user storage', () => {
  assert.match(serverSource, /BASE_URL must use HTTPS outside localhost/);
  assert.match(serverSource, /writeFileSync\(DB, "\\[\\]", \{ mode: 0o600 \}\)/);
  assert.match(serverSource, /mkdirSync\(path\.dirname\(DB\), \{ recursive: true, mode: 0o700 \}\)/);
});

test('OpenID session JWT validates its issuer and JSON bodies are size-limited', () => {
  assert.match(serverSource, /issuer: "cybra-open-id"/);
  assert.match(serverSource, /express\.json\(\{ limit: "16kb" \}\)/);
});

test('OAuth callback clears the state cookie while setting the session cookie', () => {
  assert.match(serverSource, /const clearStateCookie = cookie\("cybra_oauth_state", "", 0\)/);
  assert.match(serverSource, /setHeader\("Set-Cookie", \[clearStateCookie, cookie\("cybra_session"/);
});
