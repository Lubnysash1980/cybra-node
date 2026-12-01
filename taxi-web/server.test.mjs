import assert from 'node:assert/strict';
import { execFileSync, spawn } from 'node:child_process';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createInterface } from 'node:readline';
import test from 'node:test';
import { randomUUID } from 'node:crypto';
import { advance } from './domain/trips.mjs';

test('device node authorizes four roles and shares the mobile lifecycle', {timeout:15000}, async t => {
  const dir = mkdtempSync(join(tmpdir(), 'cybra-taxi-'));
  const env = {...process.env, PORT:'0', HOST:'127.0.0.1', CYBRA_TAXI_DB:join(dir, 'test.sqlite')};
  const server = new URL('./server.mjs', import.meta.url).pathname;
  const owner = JSON.parse(execFileSync(process.execPath, [server, 'owner'], {env, encoding:'utf8'}));
  const child = spawn(process.execPath, [server], {env, stdio:['ignore','pipe','inherit']});
  t.after(async () => {
    if (child.exitCode === null && child.signalCode === null) {
      const closed = new Promise(resolve => child.once('close', resolve));
      child.kill();
      await closed;
    }
    rmSync(dir, {recursive:true, force:true});
  });
  const reader = createInterface({input:child.stdout});
  const {value:line} = await reader[Symbol.asyncIterator]().next();
  const base = line.match(/http:\/\/\S+/)[0];
  assert.equal((await fetch(base)).status, 200);
  async function call(path, expected, token, body) {
    const headers = token ? {Cookie:'cybra_taxi=' + token} : {};
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    const res = await fetch(base + '/api/' + path, {headers, method:body === undefined ? 'GET' : 'POST', body:JSON.stringify(body)});
    const value = await res.json();
    assert.equal(res.status, expected, JSON.stringify(value));
    return value;
  }
  const {token:client} = await call('accounts', 201, owner.token, {role:'client', name:'Клієнт'});
  const {token:stranger} = await call('accounts', 201, owner.token, {role:'client', name:'Інший клієнт'});
  const {token:driver} = await call('accounts', 201, owner.token, {role:'driver', name:'Водій'});
  const {token:secondDriver} = await call('accounts', 201, owner.token, {role:'driver', name:'Інший водій'});
  const {token:admin,id:adminId} = await call('accounts', 201, owner.token, {role:'admin', name:'Адмін'});
  await call('session', 403, null, {token:client, role:'owner'});
  await call('session', 200, null, {token:client, role:'client'});
  await call('accounts', 403, admin, {role:'admin',name:'Гість'});
  await call('dashboard', 401);
  await call('trips', 403, owner.token, {});
  const order = {id:randomUUID(), pickup:'Вокзал', destination:'Центр', fare:25000};
  const {trip} = await call('trips', 201, client, order);
  assert.deepEqual((await call('trips', 201, client, order)).trip, trip);
  await call('trips', 409, stranger, order);
  assert.equal((await call('dashboard', 200, stranger)).trips.length, 0);
  const step = 'trips/' + trip.id + '/advance';
  await call(step, 403, admin, {expected:'requested'});
  const accepted = advance(trip, 'driver');
  const claims = await Promise.all([
    fetch(base + '/api/' + step, {method:'POST', headers:{Cookie:'cybra_taxi=' + driver,'Content-Type':'application/json'},
      body:JSON.stringify({expected:'requested', mobile:accepted})}),
    fetch(base + '/api/' + step, {method:'POST', headers:{Cookie:'cybra_taxi=' + secondDriver,'Content-Type':'application/json'},
      body:JSON.stringify({expected:'requested'})})
  ]);
  assert.deepEqual(claims.map(res => res.status).sort(), [200,404]);
  const winner = claims[0].ok ? driver : secondDriver;
  await call(step, 404, stranger, {expected:'accepted'});
  const {trip:arrived} = await call(step, 200, winner, {expected:'accepted'});
  await call(step, 422, winner, {expected:'arrived'});
  assert.equal(arrived.status, 'arrived');
  await call(step, 200, client, {expected:'arrived'});
  const {trip:complete} = await call(step, 200, client, {expected:'boarding'});
  assert.equal(complete.status, 'completed');
  await call(step, 409, client, {expected:'boarding'});
  await call('trips/' + trip.id + '/report', 200, client, {body:'Питання щодо поїздки'});
  await call('trips/' + trip.id + '/review', 200, admin, {checked:true});
  const dashboard = await call('dashboard', 200, admin);
  assert.equal(dashboard.trips[0].reviewed, true);
  await call('reports/' + dashboard.reports[0].id + '/close', 200, admin, {checked:true});
  await call('settings', 200, owner.token, {amount:'100',asset:'SOL · Solana',roads:[]});
  assert.equal((await call('dashboard', 200, client)).fee.amount, '100');
  await call('revoke', 200, owner.token, {id:adminId});
  await call('dashboard', 401, admin);
});
