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
  assert.equal((await call('history', 200, admin)).trips[0].reviewed, true);
  await call('reports/' + dashboard.reports[0].id + '/close', 200, admin, {checked:true});
  const requisites = 'trips/' + trip.id + '/requisites';
  const payment = 'trips/' + trip.id + '/payment';
  const feedback = 'trips/' + trip.id + '/feedback';
  const iban = 'UA213223130000026007233566001';
  await call(requisites, 422, winner, {iban:iban.slice(0,-1)+'2'});
  await call(requisites, 403, client, {iban});
  await call(requisites, 200, winner, {iban});
  assert.equal((await call('history', 200, client)).trips[0].iban, iban);
  assert.equal((await call('history', 200, admin)).trips[0].iban, null);
  assert.equal((await call('history', 200, stranger)).trips.length,0);
  await call(payment, 200, client, {status:'confirmed'});
  assert.equal((await call('history', 200, winner)).totals[0].confirmed,0);
  await call(payment, 200, winner, {status:'denied'});
  assert.equal((await call('history', 200, client)).trips[0].payment.status,'denied');
  await call(payment, 200, winner, {status:'confirmed'});
  await call(requisites, 409, winner, {iban:''});
  const totals = (await call('history', 200, winner)).totals[0];
  assert.deepEqual(totals,{country:'UA',count:1,confirmed:25000,unconfirmed:0});
  await call(feedback,400,client,{outcome:'conflict'});
  await call(feedback,200,client,{outcome:'conflict',reason:'comfort',note:'Зависока гучність.'});
  assert.equal((await call('history',200,admin)).trips[0].reviews[0].reason,'comfort');
  assert.deepEqual((await call('history',200,winner)).trips[0].reviews,[]);
  assert.equal((await call('history?kind=incidents',200,admin)).trips.length,1);
  await call('history?kind=incidents',400,client);
  assert.equal((await call('history?kind=confirmed',200,winner)).trips.length,1);
  assert.equal((await call('history?kind=unconfirmed',200,winner)).trips.length,0);

  await call('profile',200,client,{music:'pop'});
  await call('profile',200,winner,{music:'rock'});
  const order2 = {...order,id:randomUUID(),options:{country:'PL'}};
  const {trip:request} = await call('trips',201,client,order2);
  const negotiation = 'trips/'+request.id+'/';
  await call(negotiation+'advance',409,winner,{expected:'requested'});
  await call(negotiation+'offer',200,winner,{fare:30000});
  const [offer] = (await call('dashboard',200,client)).trips[0].offers;
  assert.deepEqual(offer.warnings,['Музика']);
  await call(negotiation+'offer',200,winner,{fare:31000});
  await call(negotiation+'choose',409,client,{driver:offer.driver,fare:offer.fare,terms:JSON.stringify(offer.terms)});
  await call(negotiation+'choose',200,client,{driver:offer.driver,fare:31000,terms:JSON.stringify(offer.terms)});
  assert.equal((await call('dashboard',200,winner)).trips[0].trip.fare,31000);
  assert.equal((await call('trips',201,client,order2)).trip.fare,31000);
  await call('settings', 200, owner.token, {amount:'100',asset:'SOL · Solana',roads:[]});
  assert.equal((await call('dashboard', 200, client)).fee.amount, '100');
  await call('revoke', 200, owner.token, {id:adminId});
  await call('dashboard', 401, admin);
});
