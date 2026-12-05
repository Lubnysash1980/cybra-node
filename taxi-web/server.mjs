import { createHash, randomBytes, randomUUID } from 'node:crypto';
import { chmodSync, readFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { createServer as createTlsServer } from 'node:https';
import { DatabaseSync } from 'node:sqlite';
import { advance, fee, free, merge, parseMarkers, readTrip, sharedBoardingWindowMs } from './domain/trips.mjs';
import { createPassengers } from './passengers.mjs';
import { createRideRecords } from './ride-records.mjs';
import { checkFit, profile } from './domain/ride-extras.mjs';
import { checkPickup, readRoads } from './domain/pickup.mjs';

process.umask(0o077);
const dbPath = process.env.CYBRA_TAXI_DB || 'taxi-web.sqlite';
const db = new DatabaseSync(dbPath);
if (dbPath !== ':memory:') chmodSync(dbPath, 0o600);
db.exec(`
  PRAGMA journal_mode = WAL;
  PRAGMA busy_timeout = 5000;
  PRAGMA foreign_keys = ON;
  CREATE TABLE IF NOT EXISTS accounts (id TEXT PRIMARY KEY, digest TEXT UNIQUE, role TEXT NOT NULL, name TEXT NOT NULL);
  CREATE TABLE IF NOT EXISTS trips (id TEXT PRIMARY KEY, payload TEXT NOT NULL, client TEXT NOT NULL REFERENCES accounts(id),
    driver TEXT REFERENCES accounts(id), reviewed INTEGER NOT NULL DEFAULT 0);
  CREATE TABLE IF NOT EXISTS reports (id TEXT PRIMARY KEY, trip TEXT NOT NULL REFERENCES trips(id), body TEXT NOT NULL,
    closed INTEGER NOT NULL DEFAULT 0);
  CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, payload TEXT NOT NULL);
  CREATE INDEX IF NOT EXISTS trips_client ON trips(client);
  CREATE INDEX IF NOT EXISTS trips_driver ON trips(driver);
`);

const keyPattern = /^[a-f0-9]{64}$/;
const uuidPattern = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i;
const digest = token => createHash('sha256').update(token).digest('hex');
function issue(role, name) {
  const token = randomBytes(32).toString('hex');
  const id = randomUUID();
  db.prepare('INSERT INTO accounts VALUES (?,?,?,?)').run(id, digest(token), role, name);
  return { id, role, name, token };
}
function identify(token) {
  if (typeof token !== 'string' || !keyPattern.test(token)) return null;
  return db.prepare('SELECT id, role, name FROM accounts WHERE digest=?').get(digest(token));
}
function text(value, max) {
  if (typeof value !== 'string' || !value.trim() || value.trim().length > max) {
    throw new HttpError(400, 'Перевірте заповнення полів.');
  }
  return value.trim();
}
class HttpError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}
function requireRole(account, ...roles) {
  if (!account) throw new HttpError(401, 'Увійдіть, щоб продовжити.');
  if (!roles.includes(account.role)) throw new HttpError(403, 'Дія недоступна для цієї ролі.');
}
function rules(fn) {
  try { return fn(); } catch (error) { throw new HttpError(422, error.message); }
}
function transaction(fn) {
  db.exec('BEGIN IMMEDIATE');
  try {
    const result = fn();
    db.exec('COMMIT');
    return result;
  } catch (error) {
    db.exec('ROLLBACK');
    throw error;
  }
}
function setting(key, fallback) {
  const row = db.prepare('SELECT payload FROM settings WHERE key=?').get(key);
  return row ? JSON.parse(row.payload) : fallback;
}
function store(key, value) {
  db.prepare('INSERT INTO settings VALUES (?,?) ON CONFLICT(key) DO UPDATE SET payload=excluded.payload')
    .run(key, JSON.stringify(value));
}
function findTrip(id) {
  const row = db.prepare('SELECT * FROM trips WHERE id=?').get(id);
  if (!row) throw new HttpError(404, 'Поїздку не знайдено.');
  return row;
}
function response(res, status, value) {
  res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
  res.end(JSON.stringify(value));
}
async function readBody(req) {
  if (req.headers['content-type'] !== 'application/json' || req.headers['sec-fetch-site'] === 'cross-site') {
    throw new HttpError(415, 'Очікується JSON із цього сайту.');
  }
  const chunks = [];
  let size = 0;
  for await (const chunk of req) {
    size += chunk.length;
    if (size > 70000) throw new HttpError(413, 'Запис завеликий.');
    chunks.push(chunk);
  }
  try {
    const value = JSON.parse(Buffer.concat(chunks).toString());
    if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error();
    return value;
  } catch {
    throw new HttpError(400, 'Перевірте формат JSON.');
  }
}
const passengers = createPassengers(db, {requireRole, HttpError, transaction, findTrip});
const rides = createRideRecords(db, {requireRole, HttpError, rules, transaction, findTrip, text, passengers});
function listTrips(account) {
  const active = "json_extract(payload,'$.status') NOT IN ('completed','missed')";
  const queries = {
    client: [`SELECT * FROM trips WHERE (client=? OR EXISTS(SELECT 1 FROM ride_seats rs WHERE rs.trip=trips.id AND rs.account=?)) AND ${active} ORDER BY rowid DESC LIMIT 200`, [account.id,account.id]],
    driver: [`SELECT * FROM trips WHERE (driver=? OR driver IS NULL) AND ${active}
       ORDER BY rowid DESC LIMIT 200`, [account.id]],
    admin: [`SELECT * FROM trips WHERE ${active} ORDER BY rowid DESC LIMIT 200`, []]
  };
  const [query,args] = queries[account.role];
  return db.prepare(query).all(...args).map(row => rides.decorate(row, account));
}
function createTrip(account, data) {
  requireRole(account, 'client');
  return transaction(() => {
    passengers.checkClient(account.id);
    const trip = rules(() => {
      const policy = setting('fee', free);
      const candidate = data.mobile ? readTrip(data.mobile) : readTrip({
        ...data, id: data.id || randomUUID(), status: 'requested', arrivedAt: null,
        fee: policy, markers: parseMarkers(data.markers ?? {})
      });
      if (candidate.status !== 'requested') throw new Error('Імпортуйте початкове замовлення.');
      if (JSON.stringify(candidate.fee) !== JSON.stringify(policy)) throw new Error('Комісія не відповідає налаштуванням вузла.');
      const { reason } = checkPickup(candidate, setting('roads', []));
      if (reason) throw new Error(reason);
      return candidate;
    });
    const payload = JSON.stringify(trip);
    const prior = db.prepare('SELECT client,payload FROM trips WHERE id=?').get(trip.id);
    if (prior) {
      if (prior.client !== account.id) throw new HttpError(409, 'Цей номер уже використано.');
      const current = JSON.parse(prior.payload);
      const originalFare = rides.getDetails(trip.id).original_fare ?? current.fare;
      rules(() => merge({...current,fare:originalFare}, trip, 'client'));
      return JSON.parse(prior.payload);
    }
    db.prepare('INSERT INTO trips(id,payload,client) VALUES (?,?,?)').run(trip.id, payload, account.id);
    rides.saveCreated(trip.id, account.id, trip.fare);
    passengers.create(trip.id,account.id,data.seats ?? 1);
    return trip;
  });
}
function updateTrip(account, id, data) {
  requireRole(account, 'client', 'driver');
  return transaction(() => {
    const row = findTrip(id);
    const current = JSON.parse(row.payload);
    const ownsTrip = account.role === 'client' ? row.client === account.id :
      row.driver === account.id || (!row.driver && current.status === 'requested');
    if (!ownsTrip) throw new HttpError(404, 'Поїздку не знайдено.');
    if (data.expected !== current.status) throw new HttpError(409, 'Статус змінився. Оновіть список.');
    passengers.beforeAdvance(row,account.role);
    if (!row.driver && account.role === 'driver') {
      const driverTerms = rides.getTerms(account.id);
      const clientTerms = rides.termsFor(row);
      if (JSON.stringify(driverTerms) !== JSON.stringify(profile()) || checkFit(current,clientTerms,driverTerms).length) {
        throw new HttpError(409, 'Надішліть пропозицію з умовами, щоб клієнт міг погодити їх.');
      }
      passengers.assign(row,account.id,1,false);
      rides.assigned(row, driverTerms, clientTerms);
    }
    const next = rules(() => {
      const shared = (passengers.roster(id)?.requested ?? 1)>1;
      if (!data.mobile) return advance(current,account.role,Date.now(),shared ? sharedBoardingWindowMs : undefined);
      if (shared) throw new Error('Статуси спільних поїздок підтверджуються на вебвузлі.');
      const received = readTrip(data.mobile);
      const now = Date.now();
      if (received.status === 'arrived' && received.arrivedAt > now) throw new Error('Час прибуття ще не настав.');
      const expected = advance(current, account.role, received.status === 'arrived' ? received.arrivedAt : now);
      const canonical = merge(current, received, account.role === 'driver' ? 'client' : 'driver');
      if (JSON.stringify(expected) !== JSON.stringify(canonical)) {
        throw new Error('Імпортуйте наступний статус цієї поїздки.');
      }
      return canonical;
    });
    const driver = account.role === 'driver' ? account.id : row.driver;
    db.prepare('UPDATE trips SET payload=?,driver=? WHERE id=?').run(JSON.stringify(next), driver, id);
    if (passengers.roster(id)) passengers.event(id,account.id,'status',null,{status:next.status});
    if (['completed','missed'].includes(next.status)) rides.complete(id);
    return next;
  });
}

if (process.argv[2] === 'demo-accounts') {
  if (process.env.HOST !== '127.0.0.1' || process.env.CYBRA_TAXI_DEMO !== '1') {
    throw new Error('Тестові акаунти доступні лише в локальному режимі запуску.');
  }
  console.log(JSON.stringify(transaction(() => {
    const owner = issue('owner','Тестовий суперадмін');
    const admin = issue('admin','Тестовий адмін');
    const driver = issue('driver','Тестовий водій');
    const client = issue('client','Тестовий клієнт');
    db.prepare('INSERT INTO passenger_verification VALUES (?,?,?,?)').run(client.id,1,admin.id,Date.now());
    return {owner:owner.token,admin:admin.token,driver:driver.token,client:client.token};
  })));
  db.close();
} else if (process.argv[2] === 'owner') {
  console.log(JSON.stringify(issue('owner', text(process.argv[3] ?? 'Власник вузла', 80))));
  db.close();
} else {
  const host = process.env.HOST || '127.0.0.1';
  const tlsKey = process.env.CYBRA_TAXI_TLS_KEY;
  const tlsCert = process.env.CYBRA_TAXI_TLS_CERT;
  if (Boolean(tlsKey) !== Boolean(tlsCert) || (!tlsKey && !['127.0.0.1', '::1'].includes(host))) {
    throw new Error('Для запуску в мережі потрібні TLS-сертифікат і ключ.');
  }
  const assets = new Map([
    ['/', ['public/index.html', 'text/html']],
    ['/style.css', ['public/style.css', 'text/css']],
    ['/app.mjs', ['public/app.mjs', 'text/javascript']],
    ['/domain/ride-extras.mjs', ['domain/ride-extras.mjs', 'text/javascript']],
    ['/passenger-ui.mjs', ['public/passenger-ui.mjs', 'text/javascript']],
    ['/ride-ui.mjs', ['public/ride-ui.mjs', 'text/javascript']],
    ['/vendor/uqr.mjs', ['public/vendor/uqr.mjs', 'text/javascript']],
    ['/domain/trips.mjs', ['domain/trips.mjs', 'text/javascript']],
    ['/domain/services.mjs', ['domain/services.mjs', 'text/javascript']]
  ]);

  async function handler(req, res) {
    res.setHeader('Content-Security-Policy', "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'");
    res.setHeader('X-Content-Type-Options', 'nosniff');
    res.setHeader('Referrer-Policy', 'no-referrer');
    try {
      const {pathname:path,searchParams} = new URL(req.url, 'http://localhost');
      const asset = assets.get(path);
      if (req.method === 'GET' && asset) {
        res.writeHead(200, { 'Content-Type': asset[1] + '; charset=utf-8', 'Cache-Control': 'no-cache' });
        return res.end(readFileSync(new URL(asset[0], import.meta.url)));
      }
      const token = /(?:^|;\s*)cybra_taxi=([a-f0-9]{64})(?:;|$)/.exec(req.headers.cookie ?? '')?.[1];
      const account = identify(token);
      if (req.method === 'GET' && path === '/api/session') return response(res, 200, { account });
      if (req.method === 'GET' && path === '/api/history') return response(res, 200, rides.history(account, searchParams.get('before'), searchParams.get('kind') ?? 'all'));
      if (req.method === 'GET' && path === '/api/dashboard') {
        requireRole(account, 'client', 'driver', 'admin', 'owner');
        if (account.role === 'owner') {
          const accounts = db.prepare('SELECT id,role,name,digest IS NULL AS revoked FROM accounts ORDER BY rowid DESC').all();
          return response(res, 200, { accounts, fee: setting('fee', free), roads: setting('roads', []) });
        }
        const reports = account.role === 'admin'
          ? db.prepare('SELECT * FROM reports ORDER BY closed,rowid DESC LIMIT 200').all() : [];
        return response(res, 200, { trips: listTrips(account), reports, profile: rides.getTerms(account.id),
          clients:account.role === 'admin' ? passengers.availableClients() : [],
          verified:account.role === 'client' && passengers.verified(account.id), fee: setting('fee', free) });
      }
      if (req.method !== 'POST') throw new HttpError(404, 'Сторінку не знайдено.');
      const data = await readBody(req);
      if (path === '/api/session') {
        const next = data.token ? identify(data.token) : null;
        if (next && next.role !== data.role) throw new HttpError(403, 'Ключ виданий для іншої ролі.');
        if (data.token && !next) throw new HttpError(401, 'Ключ доступу недійсний.');
        res.setHeader('Set-Cookie', 'cybra_taxi=' + (next ? data.token : '') +
          '; Path=/api; HttpOnly; SameSite=Strict; Max-Age=' + (next ? '43200' : '0') + (tlsKey ? '; Secure' : ''));
        return response(res, 200, { account: next });
      }
      if (path === '/api/accounts') {
        requireRole(account, 'owner');
        if (!['client', 'driver', 'admin'].includes(data.role)) throw new HttpError(400, 'Виберіть роль.');
        return response(res, 201, issue(data.role, text(data.name, 80)));
      }
      if (path === '/api/revoke') {
        requireRole(account, 'owner');
        if (typeof data.id !== 'string' || !uuidPattern.test(data.id)) throw new HttpError(400, 'Некоректний акаунт.');
        transaction(() => {
          db.prepare("UPDATE accounts SET digest=NULL WHERE id=? AND role<>'owner'").run(data.id);
          passengers.flagRevoked(data.id,account.id);
      });
        return response(res, 200, { ok: true });
      }
      if (path === '/api/settings') {
        requireRole(account, 'owner');
        const policy = rules(() => fee(data.amount, data.asset));
        const roads = rules(() => readRoads(data.roads));
        transaction(() => { store('fee', policy); store('roads', roads); });
        return response(res, 200, { ok: true });
      }
      if (path === '/api/profile') {
        rides.saveProfile(account, data);
        return response(res, 200, {ok:true});
      }
      if (path === '/api/verification') {
        passengers.verify(account,data);
        return response(res,200,{ok:true});
      }
      if (path === '/api/join') {
        passengers.join(account,data.code);
        return response(res,200,{ok:true});
      }
      if (path === '/api/trips') return response(res, 201, { trip: createTrip(account, data) });
      const match = /^\/api\/(trips|reports)\/([a-f0-9-]{36})\/(advance|review|report|close|payment|requisites|feedback|offer|choose|invite|leave|lock|unlock|agree-share|seat-code|board-seat|flag-roster|resolve-roster|seat-payment|request-share|approve-share|remove-seat)$/.exec(path);
      if (!match || !uuidPattern.test(match[2])) throw new HttpError(404, 'Сторінку не знайдено.');
      const [, entity, id, action] = match;
      if (entity === 'trips' && action === 'advance') return response(res, 200, { trip: updateTrip(account, id, data) });
      if (entity === 'trips' && ['payment','requisites','feedback','offer','choose'].includes(action)) {
        rides.write(account,id,action,data);
        return response(res, 200, {ok:true});
      }
      if (entity === 'trips' && ['invite','leave','lock','unlock','agree-share','seat-code','board-seat',
        'flag-roster','resolve-roster','seat-payment','request-share','approve-share','remove-seat'].includes(action)) {
        requireRole(account,'client','driver','admin','owner');
        return response(res,200,passengers.write(account,id,action,data));
      }
      if (entity === 'trips' && action === 'report') {
        requireRole(account, 'client', 'driver');
        const row = findTrip(id);
        if (![row.client, row.driver].includes(account.id) && !passengers.seat(id,account.id)) throw new HttpError(404, 'Поїздку не знайдено.');
        db.prepare('INSERT INTO reports(id,trip,body) VALUES (?,?,?)').run(randomUUID(), id, text(data.body, 500));
      } else if (entity === 'trips' && action === 'review') {
        requireRole(account, 'admin');
        findTrip(id);
        db.prepare('UPDATE trips SET reviewed=? WHERE id=?').run(Number(data.checked === true), id);
      } else if (entity === 'reports' && action === 'close') {
        requireRole(account, 'admin');
        if (!db.prepare('UPDATE reports SET closed=? WHERE id=?').run(Number(data.checked === true), id).changes) {
          throw new HttpError(404, 'Скаргу не знайдено.');
        }
      } else {
        throw new HttpError(404, 'Сторінку не знайдено.');
      }
      return response(res, 200, { ok: true });
    } catch (error) {
      if (!(error instanceof HttpError)) console.error(error);
      if (!res.headersSent) response(res, error.status ?? 500, { error: error.status ? error.message : 'Помилка вузла.' });
    }
  }

  const server = tlsKey
    ? createTlsServer({ key: readFileSync(tlsKey), cert: readFileSync(tlsCert) }, handler) : createServer(handler);
  server.listen(Number(process.env.PORT ?? 3715), host, () => {
    const address = server.address();
    console.log(`CYBRA Taxi · ${tlsKey ? 'https' : 'http'}://${host.includes(':') ? '[' + host + ']' : host}:${address.port}`);
  });
}
