import { checkFit, outcomes, paymentState, profile, readIban, reasons } from './domain/ride-extras.mjs';
import { advance, readTrip } from './domain/trips.mjs';

export function createRideRecords(db, {requireRole, HttpError, rules, transaction, findTrip, text, passengers}) {
  db.exec(`
    CREATE TABLE IF NOT EXISTS ride_profiles (account TEXT PRIMARY KEY REFERENCES accounts(id), payload TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS ride_details (trip TEXT PRIMARY KEY REFERENCES trips(id), created INTEGER, ended INTEGER, original_fare INTEGER,
      client_terms TEXT, driver_terms TEXT, iban TEXT, client_payment TEXT, driver_payment TEXT);
    CREATE TABLE IF NOT EXISTS ride_reviews (trip TEXT REFERENCES trips(id), role TEXT, outcome TEXT NOT NULL,
      reason TEXT, note TEXT NOT NULL, PRIMARY KEY(trip,role));
    CREATE TABLE IF NOT EXISTS ride_offers (trip TEXT REFERENCES trips(id), driver TEXT REFERENCES accounts(id),
      fare INTEGER NOT NULL, driver_terms TEXT NOT NULL, PRIMARY KEY(trip,driver));
  `);
  const getTerms = id => {
    const row = db.prepare('SELECT payload FROM ride_profiles WHERE account=?').get(id);
    return row ? JSON.parse(row.payload) : profile();
  };
  const getDetails = id => db.prepare('SELECT * FROM ride_details WHERE trip=?').get(id) ?? {};
  function saveCreated(id, account, fare) {
    db.prepare('INSERT INTO ride_details(trip,created,client_terms,original_fare) VALUES (?,?,?,?)')
      .run(id, Date.now(), JSON.stringify(getTerms(account)), fare);
  }
  function ensureDetails(id) {
    db.prepare('INSERT OR IGNORE INTO ride_details(trip) VALUES (?)').run(id);
  }
  function assigned(row, driverTerms, clientTerms) {
    ensureDetails(row.id);
    db.prepare('UPDATE ride_details SET driver_terms=?,client_terms=COALESCE(client_terms,?) WHERE trip=?')
      .run(JSON.stringify(driverTerms), JSON.stringify(clientTerms), row.id);
    db.prepare('DELETE FROM ride_offers WHERE trip=?').run(row.id);
  }
  function requireParticipant(account, row) {
    requireRole(account, 'client', 'driver');
    if ((account.role === 'client' ? row.client : row.driver) !== account.id) {
      throw new HttpError(404, 'Поїздку не знайдено.');
    }
  }
  function termsFor(row, details = getDetails(row.id)) {
    return details.client_terms ? JSON.parse(details.client_terms) : profile();
  }
  function complete(id) {
    ensureDetails(id);
    db.prepare('UPDATE ride_details SET ended=? WHERE trip=?').run(Date.now(), id);
  }
  function decorate(row, account) {
    const details = getDetails(row.id);
    const trip = JSON.parse(row.payload);
    const manifest = passengers.decorate(row,account);
    const participant = row.client === account.id || row.driver === account.id || Boolean(manifest?.member);
    const staff = account.role === 'admin';
    const driverTerms = details.driver_terms ? JSON.parse(details.driver_terms) :
      account.role === 'driver' && !row.driver ? getTerms(account.id) : null;
    const clientTerms = termsFor(row, details);
    const payment = {client:details.client_payment ?? null, driver:details.driver_payment ?? null};
    const offers = trip.status === 'requested' ? db.prepare(`
      SELECT driver, fare, driver_terms, name FROM ride_offers JOIN accounts ON accounts.id=driver
      WHERE trip=? AND digest IS NOT NULL AND (? OR driver=?) ORDER BY fare,driver LIMIT 100
    `).all(row.id, Number(row.client === account.id), account.id).map(offer => {
      const terms = JSON.parse(offer.driver_terms);
      return {driver:offer.driver, fare:offer.fare, capacity:passengers.offerCapacity(row.id,offer.driver), name:offer.name, terms, warnings:checkFit(trip, clientTerms, terms)};
    }) : [];
    return {
      trip, manifest, organizer:row.client === account.id, reviewed:Boolean(row.reviewed), assigned:row.driver === account.id, participant,
      clientTerms, driverTerms, warnings:driverTerms ? checkFit(trip, clientTerms, driverTerms) : [],
      offers, created:details.created ?? null, ended:details.ended ?? null,
      payment:participant || staff ? {...payment, status:paymentState(payment)} : null,
      iban:participant ? details.iban ?? null : null,
      reviews:row.client === account.id || row.driver === account.id || staff ? db.prepare(`
        SELECT role,outcome,reason,note FROM ride_reviews WHERE trip=? AND (? OR role=?)
      `).all(row.id, Number(staff), account.role) : []
    };
  }
  function history(account, cursor, kind) {
    requireRole(account, 'client', 'driver', 'admin');
    const filter = {client:'(t.client=?1 OR EXISTS(SELECT 1 FROM ride_seats s WHERE s.trip=t.id AND s.account=?1))',
      driver:'t.driver=?1',admin:'?1 IS NOT NULL'}[account.role];
    const active = "json_extract(t.payload,'$.status') IN ('completed','missed')";
    const confirmed = `CASE WHEN r.requested>1 THEN
      EXISTS(SELECT 1 FROM ride_seats s WHERE s.trip=t.id AND (?2<>'client' OR s.account=?1))
      AND NOT EXISTS(SELECT 1 FROM ride_seats s WHERE s.trip=t.id AND (?2<>'client' OR s.account=?1)
        AND (COALESCE(s.client_payment,'')<>'confirmed' OR COALESCE(s.driver_payment,'')<>'confirmed'))
      ELSE COALESCE(d.client_payment,'')='confirmed' AND COALESCE(d.driver_payment,'')='confirmed' END`;
    const historyFilters = {
      all:'1',
      confirmed,
      unconfirmed:`json_extract(t.payload,'$.status')='completed' AND NOT (${confirmed})`,
      incidents:"(r.problem=1 OR EXISTS(SELECT 1 FROM roster_events e WHERE e.trip=t.id AND e.action IN ('flag-roster','unverified_join_blocked','verification_revoked')) OR EXISTS(SELECT 1 FROM ride_reviews rv WHERE rv.trip=t.id AND rv.outcome IN ('concern','conflict'))) "
    };
    if (!Object.hasOwn(historyFilters,kind) || (kind === 'incidents' && account.role !== 'admin')) {
      throw new HttpError(400,'Некоректний фільтр історії.');
    }
    const before = cursor == null ? Number.MAX_SAFE_INTEGER : Number(cursor);
    if (!Number.isSafeInteger(before) || before < 1) throw new HttpError(400, 'Некоректна сторінка.');
    const rows = db.prepare(`
      SELECT t.rowid AS position,t.* FROM trips t LEFT JOIN ride_details d ON d.trip=t.id
      LEFT JOIN ride_rosters r ON r.trip=t.id
      WHERE ${filter} AND ?2 IS NOT NULL AND ${active} AND ${historyFilters[kind]} AND t.rowid<?3
      ORDER BY t.rowid DESC LIMIT 31
    `).all({'1':account.id,'2':account.role,'3':before});
    const next = rows.length > 30 ? rows[29].position : null;
    const totals = db.prepare(`
      WITH amounts AS (
        SELECT t.id,json_extract(t.payload,'$.options.country') AS country,
          CASE WHEN r.requested>1 THEN COALESCE(s.share,0) ELSE json_extract(t.payload,'$.fare') END AS amount,
          CASE WHEN r.requested>1 THEN s.client_payment='confirmed' AND s.driver_payment='confirmed'
            ELSE d.client_payment='confirmed' AND d.driver_payment='confirmed' END AS paid
        FROM trips t LEFT JOIN ride_details d ON d.trip=t.id
        LEFT JOIN ride_rosters r ON r.trip=t.id
        LEFT JOIN ride_seats s ON s.trip=t.id AND r.requested>1 AND (?2<>'client' OR s.account=?1)
        WHERE ${filter} AND json_extract(t.payload,'$.status')='completed'
      )
      SELECT country,count(DISTINCT id) AS count,
        sum(CASE WHEN paid THEN amount ELSE 0 END) AS confirmed,
        sum(CASE WHEN paid THEN 0 ELSE amount END) AS unconfirmed
      FROM amounts GROUP BY country ORDER BY country
    `).all({'1':account.id,'2':account.role});
    return {trips:rows.slice(0,30).map(row => decorate(row, account)), next, totals};
  }
  function write(account, id, action, data) {
    return transaction(() => {
      const row = findTrip(id);
      const trip = JSON.parse(row.payload);
      if (action === 'offer') {
        requireRole(account, 'driver');
        if (trip.status !== 'requested') throw new HttpError(409, 'Торги завершено.');
        const fare = rules(() => readTrip({...trip, fare:data.fare}).fare);
        passengers.offer(row,account.id,data.capacity);
        const terms = getTerms(account.id);
        db.prepare(`INSERT INTO ride_offers VALUES (?,?,?,?)
          ON CONFLICT(trip,driver) DO UPDATE SET fare=excluded.fare,driver_terms=excluded.driver_terms`)
          .run(id, account.id, fare, JSON.stringify(terms));
        return;
      }
      if (action === 'choose') {
        requireRole(account, 'client');
        if (row.client !== account.id) throw new HttpError(404, 'Поїздку не знайдено.');
        if (trip.status !== 'requested') throw new HttpError(409, 'Торги завершено.');
        if (typeof data.driver !== 'string' || !Number.isSafeInteger(data.fare) || typeof data.terms !== 'string') {
          throw new HttpError(400, 'Перевірте пропозицію.');
        }
        const offer = db.prepare(`SELECT o.* FROM ride_offers o JOIN accounts a ON a.id=o.driver
          WHERE o.trip=? AND o.driver=? AND a.digest IS NOT NULL`).get(id, data.driver);
        const capacity = passengers.offerCapacity(id,data.driver);
        if (!offer || offer.fare !== data.fare || offer.driver_terms !== data.terms || capacity !== (data.capacity ?? 1)) {
          throw new HttpError(409, 'Умови пропозиції змінилися. Оновіть список.');
        }
        const next = advance({...trip, fare:offer.fare}, 'driver');
        db.prepare('UPDATE trips SET driver=?,payload=? WHERE id=?').run(offer.driver, JSON.stringify(next), id);
        passengers.assign({...row,payload:JSON.stringify(next)},offer.driver,capacity,true);
        assigned(row, JSON.parse(offer.driver_terms), termsFor(row));
        return;
      }
      requireParticipant(account, row);
      const group = (passengers.roster(id)?.requested ?? 1) > 1;
      if (group && action === 'payment') throw new HttpError(409,'Підтвердьте розрахунок окремо для кожного місця.');
      ensureDetails(id);
      if (action === 'requisites') {
        requireRole(account, 'driver');
        if (!['accepted','arrived','boarding','completed'].includes(trip.status)) {
          throw new HttpError(409, 'Реквізити доступні для призначеної поїздки.');
        }
        const details = getDetails(id);
        if (details.client_payment === 'confirmed' || details.driver_payment === 'confirmed' || db.prepare(
          "SELECT 1 FROM ride_seats WHERE trip=? AND (client_payment='confirmed' OR driver_payment='confirmed')"
        ).get(id)) {
          throw new HttpError(409, 'Реквізити зафіксовано після підтвердження розрахунку.');
        }
        const iban = data.iban === '' ? null : rules(() => readIban(data.iban));
        db.prepare('UPDATE ride_details SET iban=? WHERE trip=?').run(iban, id);
      } else if (action === 'payment') {
        if (trip.status !== 'completed') throw new HttpError(409, 'Спершу завершіть поїздку.');
        if (!['confirmed','denied','pending'].includes(data.status)) throw new HttpError(400, 'Виберіть статус розрахунку.');
        const column = account.role === 'driver' ? 'driver_payment' : 'client_payment';
        db.prepare(`UPDATE ride_details SET ${column}=? WHERE trip=?`)
          .run(data.status === 'pending' ? null : data.status, id);
      } else {
        if (!['completed','missed'].includes(trip.status)) throw new HttpError(409, 'Відгук доступний після поїздки.');
        if (!Object.hasOwn(outcomes,data.outcome) ||
            (data.outcome !== 'good' && !Object.hasOwn(reasons,data.reason))) {
          throw new HttpError(400, 'Виберіть результат і причину.');
        }
        const reason = data.outcome === 'good' ? null : data.reason;
        const note = data.note ? text(data.note,500) : '';
        db.prepare(`INSERT INTO ride_reviews VALUES (?,?,?,?,?)
          ON CONFLICT(trip,role) DO UPDATE SET outcome=excluded.outcome,reason=excluded.reason,note=excluded.note`)
          .run(id,account.role,data.outcome,reason,note);
      }
    });
  }
  function saveProfile(account, data) {
    requireRole(account, 'client', 'driver');
    const terms = rules(() => profile(data));
    db.prepare('INSERT INTO ride_profiles VALUES (?,?) ON CONFLICT(account) DO UPDATE SET payload=excluded.payload')
      .run(account.id, JSON.stringify(terms));
  }
  return {getDetails, getTerms, termsFor, saveCreated, complete, assigned, decorate, history, write, saveProfile};
}
