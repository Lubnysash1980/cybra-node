import assert from 'node:assert/strict';
import { execFileSync, spawn } from 'node:child_process';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createInterface } from 'node:readline';
import test from 'node:test';
import { randomUUID } from 'node:crypto';
import { advance } from './domain/trips.mjs';
import { latestRequestGate } from './domain/ride-extras.mjs';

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
  const {token:client,id:clientId} = await call('accounts', 201, owner.token, {role:'client', name:'Клієнт'});
  const {token:stranger,id:strangerId} = await call('accounts', 201, owner.token, {role:'client', name:'Інший клієнт'});
  const {token:driver} = await call('accounts', 201, owner.token, {role:'driver', name:'Водій'});
  const {token:secondDriver} = await call('accounts', 201, owner.token, {role:'driver', name:'Інший водій'});
  const {token:admin,id:adminId} = await call('accounts', 201, owner.token, {role:'admin', name:'Адмін'});
  await call('session', 403, null, {token:client, role:'owner'});
  await call('session', 200, null, {token:client, role:'client'});
  await call('accounts', 403, admin, {role:'admin',name:'Гість'});
  await call('dashboard', 401);
  await call('trips', 403, owner.token, {});
  const order = {id:randomUUID(), pickup:'Вокзал', destination:'Центр', fare:25000};
  await call('trips',409,client,order);
  await call('verification',403,client,{account:clientId,verified:true});
  for (const account of [clientId,strangerId]) await call('verification',200,admin,{account,verified:true});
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
  await call(step,409,client,{expected:'arrived'});
  const {code} = await call('trips/'+trip.id+'/seat-code',200,client,{});
  await call('trips/'+trip.id+'/board-seat',200,winner,{passenger:clientId,code});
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
  await call(negotiation+'request-share',200,client,{capacity:3});
  await call(negotiation+'advance',409,winner,{expected:'accepted'});
  await call(negotiation+'approve-share',409,winner,{capacity:2,accepted:true});
  await call(negotiation+'approve-share',200,winner,{capacity:3,accepted:true});
  const expanded=(await call('dashboard',200,winner)).trips[0].manifest;
  assert.equal(expanded.capacity,3);
  assert.equal(expanded.locked,false);
  assert.equal(expanded.seats[0].share,null);
  await call('settings', 200, owner.token, {amount:'100',asset:'SOL · Solana',roads:[]});
  assert.equal((await call('dashboard', 200, client)).fee.amount, '100');
  const extra = [];
  for (const name of ['Місце три','Місце чотири','Без перевірки']) {
    extra.push(await call('accounts',201,owner.token,{role:'client',name}));
  }
  const {trip:group} = await call('trips',201,client,{...order,id:randomUUID(),fare:10001,seats:4});
  const shared = 'trips/'+group.id+'/';
  const invitation = await call(shared+'invite',200,client,{});
  await call('join',200,stranger,invitation);
  await call('verification',200,admin,{account:extra[0].id,verified:true});
  await call('join',200,extra[0].token,invitation);
  await call('join',409,extra[2].token,invitation);
  assert.equal((await call('dashboard',200,client)).trips[0].manifest.count,3);
  await call('verification',200,admin,{account:extra[1].id,verified:true});
  await call('join',200,extra[1].token,invitation);
  assert.equal((await call('dashboard',200,extra[2].token)).trips.length,0);
  await call(shared+'advance',409,secondDriver,{expected:'requested'});
  await call(shared+'offer',409,secondDriver,{fare:10001,capacity:3});
  await call(shared+'offer',200,secondDriver,{fare:10001,capacity:4});
  const proposal=(await call('dashboard',200,client)).trips.find(item=>item.trip.id===group.id).offers[0];
  await call(shared+'choose',200,client,{driver:proposal.driver,fare:proposal.fare,terms:JSON.stringify(proposal.terms),capacity:4});
  const roster=[{id:clientId,token:client},{id:strangerId,token:stranger},...extra.slice(0,2)];
  const memberIds=roster.map(passenger=>passenger.id);
  await call(shared+'lock',409,secondDriver,{count:4,members:memberIds.slice(0,3)});
  await call(shared+'lock',200,secondDriver,{count:4,members:memberIds});
  await call('join',404,extra[2].token,invitation);
  await call(shared+'advance',409,secondDriver,{expected:'accepted'});
  const item=(await call('dashboard',200,secondDriver)).trips.find(item=>item.trip.id===group.id);
  assert.equal(item.manifest.problem,true);
  assert.deepEqual(item.manifest.seats.map(seat=>seat.share),[2501,2500,2500,2500]);
  await call(shared+'resolve-roster',200,admin,{reason:'У списку лише чотири верифіковані пасажири.'});
  await call('verification',200,admin,{account:extra[1].id,verified:false});
  await call(shared+'agree-share',409,extra[1].token,{share:2500});
  await call('verification',200,admin,{account:extra[1].id,verified:true});
  await call(shared+'resolve-roster',200,admin,{reason:'Повторна перевірка завершена.'});
  for (const [index,passenger] of roster.entries()) {
    await call(shared+'agree-share',200,passenger.token,{share:index===0?2501:2500});
  }
  await call(shared+'advance',200,secondDriver,{expected:'accepted'});
  await call(shared+'advance',409,client,{expected:'arrived'});
  await call(shared+'board-seat',409,secondDriver,{passenger:extra[2].id,code:'12345678'});
  for (const [index,passenger] of roster.entries()) {
    const {code:boardingCode}=await call(shared+'seat-code',200,passenger.token,{});
    if (!index) await call(shared+'board-seat',409,secondDriver,{passenger:passenger.id,code:boardingCode==='12345678'?'87654321':'12345678'});
    await call(shared+'board-seat',200,secondDriver,{passenger:passenger.id,code:boardingCode});
    await call(shared+'board-seat',409,secondDriver,{passenger:passenger.id,code:boardingCode});
  }
  await call(shared+'advance',200,client,{expected:'arrived'});
  await call(shared+'advance',200,client,{expected:'boarding'});
  await call(shared+'seat-payment',200,client,{status:'confirmed'});
  await call(shared+'seat-payment',200,secondDriver,{status:'confirmed',passenger:clientId});
  const groupTotals=(await call('history',200,secondDriver)).totals.find(row=>row.country==='UA');
  assert.equal(groupTotals.confirmed,2501 + (secondDriver===winner ? 25000 : 0));
  assert.equal(groupTotals.unconfirmed,7500);
  assert.equal((await call('history',200,stranger)).totals[0].unconfirmed,2500);
  assert.equal((await call('history?kind=incidents',200,admin)).trips.some(item=>item.trip.id===group.id),true);

  await call('revoke', 200, owner.token, {id:adminId});
  await call('dashboard', 401, admin);
});


test('history freshness gate ignores responses from older filter requests', async () => {
  const gate = latestRequestGate();
  const first = gate.begin();
  const second = gate.begin();
  const displayed = [];
  const accept = (id, value) => { if (gate.isCurrent(id)) displayed.push(value); };
  accept(second, 'incidents');
  accept(first, 'all');
  assert.deepEqual(displayed, ['incidents']);
  const refreshed = gate.begin();
  assert.equal(gate.isCurrent(second), false);
  assert.equal(gate.isCurrent(refreshed), true);
});
