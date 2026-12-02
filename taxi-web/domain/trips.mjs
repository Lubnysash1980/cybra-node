import { readOptions } from './services.mjs';
export const assets = ['BTC · Bitcoin', 'SOL · Solana', 'USDT · Ethereum', 'USDT · Solana'];
export const free = Object.freeze({ amount: '0', asset: null });
export const markerLabels = { pickup: 'Посадка', approach: 'Під’їзд', parking: 'Парковка' };

export function parseMarkers(form) {
  return Object.fromEntries(Object.keys(markerLabels).flatMap(kind => {
    const input = form[kind]?.trim();
    if (!input) return [];
    const parts = input.split(/[,;]/).map(value => value.trim());
    if (parts.length !== 2 || parts.some(value => !/^-?\d+(?:\.\d{1,6})?$/.test(value))) {
      throw new Error('Введіть широту й довготу через кому, наприклад 49.6401, 32.5564.');
    }
    return [[kind, coordinates(parts.map(Number))]];
  }));
}

function coordinates(value) {
  if (!Array.isArray(value) || value.length !== 2 || !value.every(Number.isFinite) ||
      Math.abs(value[0]) > 90 || Math.abs(value[1]) > 180) {
    throw new Error('Координати мітки поза допустимим діапазоном.');
  }
  return value;
}

function readMarkers(markers) {
  if (!markers || typeof markers !== 'object' || Array.isArray(markers) ||
      Object.keys(markers).some(kind => !Object.hasOwn(markerLabels, kind))) {
    throw new Error('Некоректні мітки поїздки.');
  }
  return Object.fromEntries(Object.keys(markerLabels).filter(kind => Object.hasOwn(markers, kind))
    .map(kind => [kind, coordinates(markers[kind])]));
}

export const statuses = ['requested', 'accepted', 'arrived', 'boarding', 'completed', 'missed'];
const uuid = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i;

export function fee(amount, asset) {
  if (amount === '0') return free;
  if (typeof amount !== 'string' || !/^[1-9][0-9]{0,17}$/.test(amount) || !assets.includes(asset)) {
    throw new Error('Перевірте актив і суму комісії в найменших одиницях.');
  }
  return { amount, asset };
}

function place(value) {
  if (typeof value !== 'string' || !value.trim() || value.trim().length > 160) {
    throw new Error('Додайте місце посадки й пункт призначення.');
  }
  return value.trim();
}

export function readTrip(value) {
  if (!value || typeof value.id !== 'string' || !uuid.test(value.id) || !statuses.includes(value.status) ||
      !Number.isSafeInteger(value.fare) || value.fare < 1 || value.fare > 10000000) {
    throw new Error('Некоректне замовлення або ціна.');
  }
  const arrivedAt = value.arrivedAt ?? null;
  if ((arrivedAt !== null && (!Number.isSafeInteger(arrivedAt) || arrivedAt < 1)) ||
      (['arrived','boarding','missed'].includes(value.status) && arrivedAt === null) ||
      (['requested','accepted'].includes(value.status) && arrivedAt !== null)) {
    throw new Error('Некоректний час прибуття.');
  }
  return { arrivedAt, id: value.id, pickup: place(value.pickup), destination: place(value.destination),
    fare: value.fare, options:readOptions(value.options), markers: readMarkers(value.markers ?? {}), fee: fee(value.fee?.amount, value.fee?.asset), status: value.status };
}

const nextStatus = {
  requested: {driver:'accepted'}, accepted: {driver:'arrived'},
  arrived: {client:'boarding',driver:'missed'}, boarding: {client:'completed'},
};
export const boardingWindowMs=60_000;
export const sharedBoardingWindowMs=300_000;

export function advance(trip, role, now=Date.now(), windowMs=boardingWindowMs) {
  const status=nextStatus[trip.status]?.[role];
  if (!status) throw new Error('Ця дія недоступна для поточного статусу.');
  if (trip.status==='arrived') {
    const expired=now-trip.arrivedAt>=windowMs;
    if (status==='missed' && !expired) throw new Error('Хвилина на посадку ще не минула.');
    if (status==='boarding' && expired) throw new Error('Час на посадку минув.');
  }
  return {...trip,status,arrivedAt:status==='arrived' ? now : trip.arrivedAt};
}

export function merge(previous, incoming, role) {
  const next = readTrip(incoming);
  if (!previous) {
    if ((role === 'driver' && next.status === 'requested') || role === 'admin') return next;
    throw new Error('Спершу створіть або отримайте початкове замовлення.');
  }
  const old=readTrip(previous);
  const details = ({status, arrivedAt, ...terms}) => terms;
  if (JSON.stringify(details(old)) !== JSON.stringify(details(next)) ||
      (old.arrivedAt !== null && next.arrivedAt !== null && old.arrivedAt !== next.arrivedAt)) {
    throw new Error('Умови замовлення змінилися. Створіть нове замовлення.');
  }
  if (old.status===next.status) return previous;
  const terminal=['completed','missed'];
  if (terminal.includes(old.status)) {
    if (terminal.includes(next.status)) throw new Error('Статуси завершення суперечать один одному.');
    return previous;
  }
  if (statuses.indexOf(next.status)<statuses.indexOf(old.status)) return previous;
  const allowed = (role==='client' &&
      ((old.status==='requested' && next.status==='accepted') ||
       (old.status==='accepted' && next.status==='arrived') ||
       (old.status==='arrived' && next.status==='missed'))) ||
    (role==='driver' && ((old.status==='arrived' && next.status==='boarding') ||
      (['arrived','boarding'].includes(old.status) && next.status==='completed')));
  if (role==='admin' || allowed) return next;
  throw new Error('Цей статус не можна імпортувати на цьому етапі.');
}
