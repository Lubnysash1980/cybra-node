import test from 'node:test';
import assert from 'node:assert/strict';
import {smoke} from './check-board.mjs';
const build = 'abcd1234abcdef12';
const fixture = {
  '/': [200, '<main data-board-build="' + build + '">'],
  '/api/site-version': [200, JSON.stringify({site:'cybra-board', build})],
  '/api/ads': [200,'[]'], '/api/clips': [200,'{"clips":[]}'],
  '/manifest.webmanifest': [200,'{"display":"standalone"}'],
  '/api/orders': [401,''], '/contracts': [404,''], '/fee-vault-settings': [404,'']
};
const replies = (patch = {}) => async path => {
  const [code,body] = patch[path] ?? fixture[path];
  return {code,body};
};
test('reports exact matching revision', async () => assert.equal(await smoke(replies()), build));
test('rejects mixed build versions', async () => assert.rejects(smoke(replies({'/':[200,'<main data-board-build="9999999999999999">']})), /revision/));
test('rejects a guest-access regression', async () => assert.rejects(smoke(replies({'/api/orders':[200,'[]']})), /Guest access/));
