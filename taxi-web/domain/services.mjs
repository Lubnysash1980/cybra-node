export const services = {
  standard:'Стандарт', comfort:'Комфорт', accessible:'Доступне авто',
  shared:'Спільна поїздка', parcel:'Доставка посилки', cargo:'Доставка вантажу',
};
export const preferences = {
  quiet:'Тиха поїздка', chat:'Можна поспілкуватися', pets:'З тваринами',
  childSeat:'Дитяче крісло', luggage:'Великий багаж', nonSmoking:'Салон без куріння',
};
export const currencies = {UA:'UAH', PL:'PLN', DE:'EUR'};
const idPattern = /^[a-zA-Z0-9_-]{1,32}$/;

export function readOptions(value = {}) {
  const {service='standard', wishes=[], country='UA'} = value ?? {};
  if (!Object.hasOwn(services,service) || !Object.hasOwn(currencies,country) ||
      !Array.isArray(wishes) || wishes.some(wish=>!Object.hasOwn(preferences,wish)) ||
      (wishes.includes('quiet') && wishes.includes('chat'))) {
    throw new Error('Перевірте категорію, країну й побажання.');
  }
  return {service, wishes:[...new Set(wishes)].sort(), country};
}

export function quoteSegments(events, rate, registered) {
  if (!Array.isArray(events) || events.length < 2 || events.length > 100 ||
      !Number.isSafeInteger(rate) || rate < 1 || rate > 1000000) {
    throw new Error('Вкажіть ставку та відрізки маршруту.');
  }
  const active = new Set();
  const totals = new Map();
  let previous = 0;
  let billed = 0;
  for (const [index,event] of events.entries()) {
    const {meter, joins=[], leaves=[], consent=[]} = event;
    if (!Number.isSafeInteger(meter) || meter < previous || meter > 10000000 ||
        (index === 0 && meter !== 0) || ![joins,leaves,consent].every(Array.isArray)) {
      throw new Error('Перевірте порядок і кілометраж зупинок.');
    }
    if (active.size && meter !== previous) {
      const amount = Math.round(meter * rate / 1000) - Math.round(previous * rate / 1000);
      billed += amount;
      const riders = [...active].sort();
      const share = Math.floor(amount / riders.length);
      for (const [i,id] of riders.entries()) {
        totals.set(id, totals.get(id) + share + (i < amount % riders.length ? 1 : 0));
      }
    }
    for (const id of leaves) {
      if (!active.delete(id)) throw new Error('Пасажир ще не сідав або вже вийшов.');
    }
    if (joins.length && [...active].some(id=>!consent.includes(id))) {
      throw new Error('Перед підсадкою потрібна згода всіх пасажирів, які залишаються в авто.');
    }
    for (const id of joins) {
      if (!idPattern.test(id) || !registered.has(id) || active.has(id)) {
        throw new Error('Посадка можлива лише для пасажирів зі списку.');
      }
      active.add(id);
      if (!totals.has(id)) totals.set(id,0);
    }
    if (active.size > 4) throw new Error('У тестовій поїздці доступно до чотирьох місць.');
    previous = meter;
  }
  if (active.size || !totals.size) throw new Error('Завершіть поїздку висадкою всіх пасажирів.');
  return {billed, passengers:[...totals].map(([id,amount])=>({id,amount}))};
}
