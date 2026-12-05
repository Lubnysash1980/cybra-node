export const music = {any:'Без переваг', silent:'Без музики', rock:'Рок', pop:'Поп', other:'Інша музика'};
export const conversation = {any:'Без переваг', quiet:'Тиха поїздка', chat:'Можна поспілкуватися'};
export const conditions = {pets:'Тварини', luggage:'Великий багаж', childSeat:'Дитяче крісло', nonSmoking:'Салон без куріння'};
export const answers = {ask:'Уточнити', yes:'Так', no:'Ні'};
export const outcomes = {good:'Все добре', concern:'Була проблема', conflict:'Був конфлікт'};
export const reasons = {route:'Маршрут або посадка', payment:'Розрахунок', comfort:'Умови в салоні', behavior:'Поведінка', other:'Інше'};

export function profile(data = {}) {
  const selectedMusic = data.music ?? 'any';
  const selectedConversation = data.conversation ?? 'any';
  if (!Object.hasOwn(music, selectedMusic) || !Object.hasOwn(conversation, selectedConversation)) {
    throw new Error('Виберіть умови поїздки зі списку.');
  }
  const needs = Object.fromEntries(Object.keys(conditions).map(key => {
    const value = data[key] ?? 'ask';
    if (!Object.hasOwn(answers, value)) throw new Error('Перевірте умови поїздки.');
    return [key, value];
  }));
  return {music:selectedMusic, conversation:selectedConversation, ...needs};
}

export function checkFit(trip, client, driver) {
  const warnings = [];
  if (client.music !== 'any' && driver.music !== 'any' && client.music !== driver.music) warnings.push('Музика');
  const desired = trip.options.wishes.find(wish => wish === 'quiet' || wish === 'chat') ?? client.conversation;
  if (desired !== 'any' && driver.conversation !== 'any' && desired !== driver.conversation) warnings.push('Розмова');
  for (const [key, label] of Object.entries(conditions)) {
    if ((client[key] === 'yes' || trip.options.wishes.includes(key)) && driver[key] !== 'yes') warnings.push(label);
  }
  return warnings;
}

export function paymentState(value = {}) {
  if (value.client === 'confirmed' && value.driver === 'confirmed') return 'confirmed';
  if (value.client === 'denied' || value.driver === 'denied') return 'denied';
  return 'pending';
}

export function readIban(value) {
  const iban = typeof value === 'string' ? value.replace(/\s/g, '').toUpperCase() : '';
  if (!/^[A-Z]{2}\d{2}[A-Z0-9]{11,30}$/.test(iban)) throw new Error('Вкажіть IBAN рахунку водія.');
  const raw = iban.slice(4) + iban.slice(0, 4);
  const numeric = raw.replace(/[A-Z]/g, char => String(char.charCodeAt(0) - 55));
  if (BigInt(numeric) % 97n !== 1n) throw new Error('Перевірте контрольні цифри IBAN.');
  return iban;
}

// Pure request-order guard shared by browser UI and Node regression tests.
export function latestRequestGate() {
  let version = 0;
  return {
    begin: () => ++version,
    isCurrent: requestVersion => requestVersion === version
  };
}
