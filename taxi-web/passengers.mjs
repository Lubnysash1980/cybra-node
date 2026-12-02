import { createHash, randomBytes, randomInt } from 'node:crypto';
import { paymentState } from './domain/ride-extras.mjs';

const hash = value => createHash('sha256').update(value).digest('hex');
const states = ['pending','confirmed','denied'];

export function createPassengers(db, {requireRole, HttpError, transaction, findTrip}) {
  db.exec(`
    CREATE TABLE IF NOT EXISTS passenger_verification (
      account TEXT PRIMARY KEY REFERENCES accounts(id), verified INTEGER NOT NULL, reviewer TEXT NOT NULL, at INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS passenger_verification_events (
      account TEXT NOT NULL, verified INTEGER NOT NULL, reviewer TEXT NOT NULL, at INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS ride_rosters (
      trip TEXT PRIMARY KEY REFERENCES trips(id), requested INTEGER NOT NULL, invite TEXT UNIQUE,
      capacity INTEGER, requested_change INTEGER, locked INTEGER NOT NULL DEFAULT 0, problem INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS ride_seats (
      trip TEXT REFERENCES trips(id), account TEXT REFERENCES accounts(id), share INTEGER, agreed INTEGER NOT NULL DEFAULT 0,
      boarded INTEGER NOT NULL DEFAULT 0, code TEXT, client_payment TEXT, driver_payment TEXT, PRIMARY KEY(trip,account));
    CREATE INDEX IF NOT EXISTS seat_account ON ride_seats(account,trip);
    CREATE TABLE IF NOT EXISTS roster_events (
      id INTEGER PRIMARY KEY, trip TEXT REFERENCES trips(id), actor TEXT NOT NULL, subject TEXT,
      action TEXT NOT NULL, at INTEGER NOT NULL, details TEXT);
    CREATE INDEX IF NOT EXISTS roster_event_trip ON roster_events(trip,id);
    CREATE TABLE IF NOT EXISTS offer_capacity (trip TEXT NOT NULL, driver TEXT NOT NULL, capacity INTEGER NOT NULL,
      PRIMARY KEY(trip,driver));
  `);
  const roster = id => db.prepare('SELECT * FROM ride_rosters WHERE trip=?').get(id);
  const seat = (id,account) => db.prepare('SELECT * FROM ride_seats WHERE trip=? AND account=?').get(id,account);
  const members = id => db.prepare(`
    SELECT s.*,a.name,COALESCE(a.digest IS NOT NULL AND v.verified=1,0) AS verified
    FROM ride_seats s JOIN accounts a ON a.id=s.account LEFT JOIN passenger_verification v ON v.account=a.id
    WHERE s.trip=? ORDER BY s.rowid
  `).all(id);
  const verified = id => Boolean(db.prepare(`
    SELECT 1 FROM accounts a JOIN passenger_verification v ON v.account=a.id
    WHERE a.id=? AND a.role='client' AND a.digest IS NOT NULL AND v.verified=1
  `).get(id));
  const event = (id,actor,action,subject=null,details=null) => db.prepare(
    'INSERT INTO roster_events(trip,actor,subject,action,at,details) VALUES (?,?,?,?,?,?)'
  ).run(id,actor,subject,action,Date.now(),details === null ? null : JSON.stringify(details));
  function demand(check,message) {
    if (!check) throw new HttpError(409,message);
  }
  function checkClient(id) {
    demand(verified(id),'Спершу адмін має підтвердити верифікацію пасажира.');
  }
  function count(value) {
    if (!Number.isSafeInteger(value) || value < 1 || value > 4) throw new HttpError(400,'Виберіть від 1 до 4 пасажирів.');
    return value;
  }
  function create(id,client,requested) {
    db.prepare('INSERT INTO ride_rosters(trip,requested) VALUES (?,?)').run(id,count(requested));
    db.prepare('INSERT INTO ride_seats(trip,account) VALUES (?,?)').run(id,client);
    event(id,client,'created',client,{requested});
  }
  function flagRevoked(id,actor) {
    const active = db.prepare(`SELECT s.trip FROM ride_seats s JOIN trips t ON t.id=s.trip
      WHERE s.account=? AND json_extract(t.payload,'$.status') IN ('requested','accepted','arrived')`).all(id);
    for (const {trip} of active) {
      db.prepare('UPDATE ride_rosters SET problem=1 WHERE trip=?').run(trip);
      event(trip,actor,'verification_revoked',id);
    }
  }
  function verify(account,data) {
    requireRole(account,'admin','owner');
    if (typeof data.account !== 'string' || typeof data.verified !== 'boolean') throw new HttpError(400,'Виберіть акаунт і статус.');
    transaction(() => {
      const client = db.prepare("SELECT id FROM accounts WHERE id=? AND role='client' AND digest IS NOT NULL").get(data.account);
      if (!client) throw new HttpError(404,'Акаунт пасажира не знайдено.');
      const at = Date.now();
      db.prepare(`INSERT INTO passenger_verification VALUES (?,?,?,?)
        ON CONFLICT(account) DO UPDATE SET verified=excluded.verified,reviewer=excluded.reviewer,at=excluded.at`)
        .run(client.id,Number(data.verified),account.id,at);
      db.prepare('INSERT INTO passenger_verification_events VALUES (?,?,?,?)').run(client.id,Number(data.verified),account.id,at);
      if (!data.verified) flagRevoked(client.id,account.id);
    });
  }
  function availableClients() {
    return db.prepare(`SELECT a.id,a.name,COALESCE(v.verified,0) AS verified,v.at
      FROM accounts a LEFT JOIN passenger_verification v ON v.account=a.id
      WHERE a.role='client' AND a.digest IS NOT NULL ORDER BY a.name,a.id`).all();
  }
  const offerCapacity = (id,driver) => db.prepare('SELECT capacity FROM offer_capacity WHERE trip=? AND driver=?').get(id,driver)?.capacity ?? 1;
  function offer(row, driver, value) {
    checkClient(row.client);
    const capacity = count(value ?? 1);
    const current = roster(row.id);
    demand(capacity >= members(row.id).length && capacity <= (current?.requested ?? 1),'Кількість місць не відповідає замовленню.');
    db.prepare(`INSERT INTO offer_capacity VALUES (?,?,?)
      ON CONFLICT(trip,driver) DO UPDATE SET capacity=excluded.capacity`).run(row.id,driver,capacity);
    event(row.id,driver,'offer',null,{capacity});
  }
  function assign(row,driver,capacity,viaOffer) {
    const current = roster(row.id);
    checkClient(row.client);
    if (!current) return;
    const list = members(row.id);
    demand(viaOffer || current.requested === 1,'Для спільної поїздки водій має надіслати пропозицію з кількістю місць.');
    demand(capacity >= list.length && capacity <= current.requested && list.every(member => member.verified),
      'Усі пасажири мають бути верифіковані, а кількість має відповідати пропозиції.');
    db.prepare('UPDATE ride_rosters SET capacity=? WHERE trip=?').run(capacity,row.id);
    event(row.id,driver,'driver_assigned',row.client,{capacity,requested:current.requested});
    if (current.requested === 1) {
      const fare = JSON.parse(row.payload).fare;
      db.prepare('UPDATE ride_rosters SET locked=1 WHERE trip=?').run(row.id);
      db.prepare('UPDATE ride_seats SET share=?,agreed=1 WHERE trip=?').run(fare,row.id);
      event(row.id,driver,'locked',null,{shares:[{account:row.client,share:fare}]});
    }
  }
  function beforeAdvance(row,role) {
    const trip = JSON.parse(row.payload);
    const current = roster(row.id);
    if (trip.status === 'accepted' || (trip.status === 'arrived' && role === 'client')) {
      checkClient(row.client);
      if (current) {
        demand(!current.requested_change,'Водій має відповісти на запит про додаткові місця.');
        const list = members(row.id);
        demand(!current.problem,'Адмін має опрацювати проблему зі списком пасажирів.');
        demand(current.locked && list.every(member => member.verified && member.agreed),
          'Водій має погодити список, а кожен верифікований пасажир — свою частку.');
        if (role === 'client') demand(list.every(member => member.boarded),'Водій має перевірити код посадки кожного пасажира.');
      }
    }
  }
  function join(account,invite) {
    requireRole(account,'client');
    if (typeof invite !== 'string' || !/^[a-f0-9]{32}$/.test(invite)) throw new HttpError(400,'Некоректний код запрошення.');
    transaction(() => {
      const current = db.prepare('SELECT * FROM ride_rosters WHERE invite=?').get(hash(invite));
      if (!current) throw new HttpError(404,'Запрошення недійсне.');
      const row = findTrip(current.trip);
      const status = JSON.parse(row.payload).status;
      demand(['requested','accepted'].includes(status) && !current.locked,'Список пасажирів закрито.');
      if (seat(row.id,account.id)) return;
      if (!verified(account.id)) {
        event(row.id,account.id,'unverified_join_blocked',account.id);
        db.prepare('UPDATE ride_rosters SET problem=1 WHERE trip=?').run(row.id);
        return;
      }
      demand(members(row.id).length < (current.capacity ?? current.requested),'Вільних місць немає.');
      db.prepare('INSERT INTO ride_seats(trip,account) VALUES (?,?)').run(row.id,account.id);
      event(row.id,account.id,'joined',account.id);
    });
    checkClient(account.id);
  }
  function write(account,id,action,data) {
    return transaction(() => {
      const row = findTrip(id);
      const trip = JSON.parse(row.payload);
      const current = roster(id);
      if (!current) throw new HttpError(404,'Список пасажирів недоступний для цієї поїздки.');
      const driver = row.driver === account?.id;
      const ownSeat = account && seat(id,account.id);
      const host = row.client === account?.id;
      const staff = ['admin','owner'].includes(account?.role);
      if (!driver && !ownSeat && !(staff && action === 'resolve-roster')) throw new HttpError(404,'Поїздку не знайдено.');
      if (action === 'invite') {
        demand(host && current.requested > 1 && !current.locked && ['requested','accepted'].includes(trip.status),
          'Запрошення доступне організатору, поки список відкритий.');
        checkClient(account.id);
        const code = randomBytes(16).toString('hex');
        db.prepare('UPDATE ride_rosters SET invite=? WHERE trip=?').run(hash(code),id);
        event(id,account.id,'invite_issued');
        return {code};
      }
      if (action === 'request-share') {
        demand(host && ['requested','accepted'].includes(trip.status),'Додати місця можна до прибуття.');
        checkClient(account.id);
        const requested = count(data.capacity);
        demand(requested > (current.capacity ?? current.requested),'Виберіть більше місць, ніж погоджено зараз.');
        if (trip.status === 'requested') {
          db.prepare('UPDATE ride_rosters SET requested=? WHERE trip=?').run(requested,id);
          db.prepare('DELETE FROM ride_offers WHERE trip=?').run(id);
          event(id,account.id,'shared_requested',null,{capacity:requested});
        } else {
          db.prepare('UPDATE ride_rosters SET requested_change=? WHERE trip=?').run(requested,id);
          event(id,account.id,'shared_proposed',null,{capacity:requested});
        }
      } else if (action === 'approve-share') {
        demand(driver && trip.status === 'accepted' && current.requested_change && current.requested_change===data.capacity,
          'Запит на додаткові місця змінився або вже закритий.');
        if (data.accepted === true) {
          db.prepare('UPDATE ride_rosters SET requested=?,capacity=?,locked=0,requested_change=NULL WHERE trip=?')
            .run(data.capacity,data.capacity,id);
          db.prepare('UPDATE ride_seats SET share=NULL,agreed=0 WHERE trip=?').run(id);
        } else {
          db.prepare('UPDATE ride_rosters SET requested_change=NULL WHERE trip=?').run(id);
        }
        event(id,account.id,data.accepted === true?'shared_approved':'shared_rejected',null,{capacity:data.capacity});
      } else if (action === 'remove-seat') {
        demand(driver && !current.locked && trip.status==='accepted' && typeof data.passenger==='string' &&
          data.passenger!==row.client && seat(id,data.passenger),'Видалення доступне водію до фіксації списку.');
        db.prepare('DELETE FROM ride_seats WHERE trip=? AND account=?').run(id,data.passenger);
        event(id,account.id,'removed',data.passenger);
      } else if (action === 'leave') {
        demand(ownSeat && !host && !current.locked && ['requested','accepted'].includes(trip.status),'Зараз вийти зі списку неможливо.');
        db.prepare('DELETE FROM ride_seats WHERE trip=? AND account=?').run(id,account.id);
        event(id,account.id,'left',account.id);
      } else if (action === 'lock') {
        demand(driver && current.requested > 1 && !current.locked && trip.status === 'accepted','Водій погоджує список після прийняття замовлення.');
        const list = members(id);
        demand(list.length === data.count && list.length <= current.capacity && list.every(member => member.verified),
          'Склад змінився або один з пасажирів не верифікований. Оновіть список.');
        demand(JSON.stringify(list.map(member => member.account)) === JSON.stringify(data.members),'Склад змінився. Оновіть список.');
        demand(trip.fare >= list.length,'Ціна має покривати щонайменше одну найменшу одиницю на пасажира.');
        const shares = list.map((member,index) => ({
          account:member.account,share:Math.floor(trip.fare/list.length) + Number(index < trip.fare%list.length)
        }));
        for (const share of shares) db.prepare('UPDATE ride_seats SET share=? WHERE trip=? AND account=?').run(share.share,id,share.account);
        db.prepare('UPDATE ride_rosters SET locked=1,invite=NULL WHERE trip=?').run(id);
        event(id,account.id,'locked',null,{shares});
      } else if (action === 'unlock') {
        demand(driver && current.requested > 1 && current.locked && trip.status === 'accepted','Список можна відкрити до прибуття.');
        db.prepare('UPDATE ride_rosters SET locked=0 WHERE trip=?').run(id);
        db.prepare('UPDATE ride_seats SET share=NULL,agreed=0 WHERE trip=?').run(id);
        event(id,account.id,'unlocked');
      } else if (action === 'agree-share') {
        demand(ownSeat && current.locked && trip.status === 'accepted' && ownSeat.share === data.share,'Частка змінилась або погодження вже закрито.');
        checkClient(account.id);
        if (!ownSeat.agreed) {
          db.prepare('UPDATE ride_seats SET agreed=1 WHERE trip=? AND account=?').run(id,account.id);
          event(id,account.id,'share_agreed',account.id,{share:ownSeat.share});
        }
      } else if (action === 'seat-code') {
        demand(ownSeat && ownSeat.agreed && !ownSeat.boarded && trip.status === 'arrived' && !current.problem,'Код доступний верифікованому пасажиру після прибуття водія.');
        checkClient(account.id);
        const code = String(randomInt(0,100000000)).padStart(8,'0');
        db.prepare('UPDATE ride_seats SET code=? WHERE trip=? AND account=?').run(hash(id+':'+account.id+':'+code),id,account.id);
        event(id,account.id,'code_issued',account.id);
        return {code};
      } else if (action === 'board-seat') {
        demand(driver && trip.status === 'arrived' && !current.problem,'Посадку зараз не можна підтвердити.');
        const passenger = typeof data.passenger === 'string' && seat(id,data.passenger);
        demand(passenger && passenger.agreed && !passenger.boarded,'Пасажир відсутній у погодженому списку.');
        checkClient(passenger.account);
        demand(typeof data.code === 'string' && /^\d{8}$/.test(data.code) &&
          passenger.code === hash(id+':'+passenger.account+':'+data.code),'Невірний код посадки.');
        db.prepare('UPDATE ride_seats SET boarded=1,code=NULL WHERE trip=? AND account=?').run(id,passenger.account);
        event(id,account.id,'boarded',passenger.account);
      } else if (action === 'flag-roster' || action === 'resolve-roster') {
        demand(action === 'flag-roster' ? driver && ['accepted','arrived','boarding','completed'].includes(trip.status) : staff,
          'Дія доступна лише відповідальній ролі.');
        const reason = typeof data.reason === 'string' ? data.reason.trim() : '';
        demand(reason.length > 0 && reason.length <= 300,'Вкажіть причину (до 300 символів).');
        db.prepare('UPDATE ride_rosters SET problem=? WHERE trip=?').run(Number(action === 'flag-roster'),id);
        event(id,account.id,action,null,{reason});
      } else if (action === 'seat-payment') {
        demand(trip.status === 'completed' && states.includes(data.status),'Підтвердження доступне після завершення поїздки.');
        const passenger = driver && typeof data.passenger === 'string' ? seat(id,data.passenger) : ownSeat;
        demand(passenger && passenger.boarded,'Пасажир відсутній у підтвердженому списку.');
        const column = driver ? 'driver_payment' : 'client_payment';
        db.prepare(`UPDATE ride_seats SET ${column}=? WHERE trip=? AND account=?`)
          .run(data.status,id,passenger.account);
        event(id,account.id,'seat_payment',passenger.account,{status:data.status});
      }
      return {ok:true};
    });
  }
  function decorate(row,account) {
    const current = roster(row.id);
    if (!current) return null;
    const own = seat(row.id,account.id);
    const staff = account.role === 'admin';
    const driver = row.driver === account.id;
    const list = members(row.id);
    const visible = staff || driver ? list : own ? [own] : [];
    const events = staff || driver ? db.prepare(`SELECT action,actor,subject,at,details
      FROM roster_events WHERE trip=? ORDER BY id DESC LIMIT 100`).all(row.id) : [];
    return {requested:current.requested,capacity:current.capacity,requestedChange:current.requested_change,locked:Boolean(current.locked),problem:Boolean(current.problem),
      count:list.length, allVerified:list.every(member=>member.verified), allBoarded:list.every(member=>member.boarded),
      owner:row.client===account.id, organizerId:driver||staff?row.client:null, member:Boolean(own),
      seats:visible.map(member=>({account:member.account,name:member.name ?? account.name,
        share:member.share,agreed:Boolean(member.agreed),boarded:Boolean(member.boarded),verified:verified(member.account),
        clientPayment:member.client_payment,driverPayment:member.driver_payment,
        payment:paymentState({client:member.client_payment,driver:member.driver_payment})})),events};
  }
  return {create,flagRevoked,verified,checkClient,verify,availableClients,roster,seat,offer,offerCapacity,assign,beforeAdvance,join,write,decorate,event};
}
