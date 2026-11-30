const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const source = fs.readFileSync(
  path.join(__dirname, '../../openid/server.js'),
  'utf8'
);

test('OAuth state verification validates input and buffer lengths before timing-safe compare', () => {
  assert.match(source, /if \(typeof value !== "string"\) return false/);
  assert.match(source, /actual\.length === expected\.length/);
  assert.match(source, /crypto\.timingSafeEqual\(actual, expected\)/);
  assert.doesNotMatch(source, /timingSafeEqual\(\s*Buffer\.from\(value\)/);
});

test('OAuth callback rejects failed GitHub token exchanges', () => {
  assert.match(source, /if \(!tokenResponse\.ok\)/);
  assert.match(source, /!tokenData\.access_token \|\| typeof tokenData\.access_token !== "string"/);
});

test('OpenID requires HTTPS outside localhost and creates private user storage', () => {
  assert.match(source, /BASE_URL must use HTTPS outside localhost/);
  assert.match(source, /writeFileSync\(DB, "\[\]", \{ mode: 0o600 \}\)/);
  assert.match(source, /mkdirSync\(path\.dirname\(DB\), \{ recursive: true, mode: 0o700 \}\)/);
});

test('OAuth callback clears the state cookie while setting the session cookie', () => {
  assert.match(source, /const clearStateCookie = cookie\("cybra_oauth_state", "", 0\)/);
  assert.match(source, /setHeader\("Set-Cookie", \[clearStateCookie, cookie\("cybra_session"/);
});
