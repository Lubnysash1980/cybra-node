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
