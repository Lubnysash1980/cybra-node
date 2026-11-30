'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const source = fs.readFileSync(
  path.resolve(__dirname, '../../pancake-v3-pool-creator.js'),
  'utf8'
);

test('Pancake V3 creator only accepts WalletConnect accounts on BNB Chain', () => {
  assert.match(source, /session\.namespaces\?\.eip155\?\.accounts \|\| \[\]/);
  assert.match(source, /value\.startsWith\('eip155:56:'\)/);
  assert.match(source, /Wallet session is not connected to BNB Chain/);
  assert.doesNotMatch(source, /session\.namespaces\.eip155\.accounts\[0\]/);
});

test('Pancake V3 creator validates and checksum-normalizes the wallet address', () => {
  assert.match(source, /if \(!ethers\.isAddress\(address\)\)/);
  assert.match(source, /account = ethers\.getAddress\(address\)/);
});
