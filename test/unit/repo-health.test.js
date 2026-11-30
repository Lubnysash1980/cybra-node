const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '../..');

test('tracked ignore rules are syntactically clean and exclude local dependencies', () => {
  const ignore = fs.readFileSync(path.join(root, '.gitignore'), 'utf8');
  assert.doesNotMatch(ignore, /^(<<<<<<<|=======|>>>>>>>)( |$)/m);
  assert.match(ignore, /^node_modules\/$/m);
  assert.match(ignore, /^\.env$/m);
});

test('PM2 ecosystem references only scripts that exist in this checkout', () => {
  const ecosystem = require(path.join(root, 'ecosystem.config.js'));
  assert.ok(Array.isArray(ecosystem.apps));
  assert.ok(ecosystem.apps.length > 0);

  const homeCybra = path.join(process.env.HOME || '', 'CYBRA');
  for (const app of ecosystem.apps) {
    if (app.interpreter === 'none' && app.script === 'redis-server') continue;
    const scriptPath = app.script.startsWith(homeCybra)
      ? path.join(root, path.relative(homeCybra, app.script))
      : app.script;
    assert.ok(
      fs.existsSync(scriptPath),
      `PM2 app "${app.name}" points to missing script: ${app.script}`
    );
  }
});

test('npm test is a real test runner, not a deliberate failure placeholder', () => {
  const pkg = JSON.parse(fs.readFileSync(path.join(root, 'package.json'), 'utf8'));
  assert.match(pkg.scripts.test, /node --test/);
  assert.doesNotMatch(pkg.scripts.test, /exit 1/);
});
