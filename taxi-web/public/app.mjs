import { assets, boardingWindowMs, fee, markerLabels, sharedBoardingWindowMs } from './domain/trips.mjs';
import { currencies, preferences, services } from './domain/services.mjs';

import { passengerUI } from './passenger-ui.mjs';
import { rideUI } from './ride-ui.mjs';

const roles = {client:'Клієнт', driver:'Водій', admin:'Адмін', owner:'Суперадмін'};
const headings = {client:'Поїздки клієнта', driver:'Робоче місце водія', admin:'Поїздки та звернення', owner:'Налаштування вузла'};
const statuses = {requested:'Шукаємо водія', accepted:'Водій прийняв', arrived:'Водій на місці',
  boarding:'Посадку підтверджено', completed:'Завершено', missed:'Посадка не відбулася'};
const actions = {
  driver:{requested:'Прийняти', accepted:'Повідомити про прибуття', arrived:'Позначити неявку'},
  client:{arrived:'Підтвердити посадку', boarding:'Завершити поїздку'}
};
const $ = selector => document.querySelector(selector);
const view = $('#view');
let account = null;
const roleFromUrl = new URLSearchParams(location.search).get('role');
const chosenRole = Object.hasOwn(roles,roleFromUrl) ? roleFromUrl : null;
let target = chosenRole ?? 'client';

function selectRole(role) {
  target = role;
  const url = new URL(location.href);
  url.searchParams.set('role',role);
  history.replaceState(null,'',url);
}
let pending = false;
let generation = 0;
let bookingId;

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function notice(message = '', error = false) {
  $('#notice').textContent = message;
  $('#notice').dataset.error = error;
}
async function api(path, body) {
  const response = await fetch('/api/' + path, body === undefined ? {cache:'no-store'} : {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)
  });
  const value = await response.json();
  if (!response.ok) throw new Error(value.error);
  return value;
}
function run(fn) {
  return async event => {
    event?.preventDefault();
    if (pending) return;
    pending = true;
    document.body.setAttribute('aria-busy','true');
    notice();
    try { await fn(event); } catch (error) { notice(error.message, true); }
    finally {
      pending = false;
      document.body.removeAttribute('aria-busy');
    }
  };
}
function button(label, fn, secondary = true) {
  const node = element('button', label, secondary ? 'secondary' : '');
  node.type = 'button';
  node.addEventListener('click', run(fn));
  return node;
}
function clone(name) {
  return $('#' + name).content.cloneNode(true);
}
function options(select, entries) {
  for (const [value, title] of Object.entries(entries)) select.add(new Option(title, value));
}
function download(value, filename) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], {type:'application/json'}));
  const link = element('a');
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function parse(value) {
  try { return JSON.parse(value); } catch { throw new Error('Вставте повний JSON-запис CYBRA.'); }
}
function login() {
  const form = clone('login').querySelector('form');
  form.addEventListener('submit', run(async () => {
    const token = new FormData(form).get('token');
    const result = await api('session', {token, role:target});
    account = result.account;
    selectRole(account.role);
    bookingId = undefined;
    await render();
  }));
  return form;
}
function updateHeader() {
  $('#roles').replaceChildren(...Object.entries(roles).map(([role, label]) => {
    const tab = button(label, async () => { selectRole(role); await render(); });
    tab.setAttribute('aria-pressed', String(role === target));
    return tab;
  }));
  $('#account').textContent = account ? account.name + ' · ' + roles[account.role] : '';
  $('#sign-out').hidden = !account;
}
function booking(dashboard) {
  const form = clone('booking').querySelector('form');
  options(form.elements.service, services);
  options(form.elements.country, {UA:'Україна (UAH)', PL:'Польща (PLN)', DE:'Німеччина (EUR)'});
  for (const [key, label] of Object.entries(preferences)) {
    const wrapper = element('label', label);
    const input = element('input');
    input.type = 'checkbox';
    input.name = 'wishes';
    input.value = key;
    wrapper.prepend(input);
    form.querySelector('.wishes').append(wrapper);
  }
  for (const [key, label] of Object.entries(markerLabels)) {
    const wrapper = element('label', label);
    const input = element('input');
    input.name = 'marker-' + key;
    input.placeholder = '49.6401, 32.5564';
    wrapper.append(input);
    form.querySelector('.markers').append(wrapper);
  }
  if (dashboard.fee.amount !== '0') {
    form.append(element('p', `Комісія · ${dashboard.fee.amount} у найменших одиницях · ${dashboard.fee.asset}`, 'muted'));
  }
  form.addEventListener('submit', run(async () => {
    const data = new FormData(form);
    const value = data.get('fare').trim();
    if (!/^\d{1,6}(?:[.,]\d{1,2})?$/.test(value)) throw new Error('Введіть погоджену ціну.');
    const [whole, cents = ''] = value.split(/[.,]/);
    bookingId ??= crypto.randomUUID();
    await api('trips', {
      id:bookingId, seats:Number(data.get('seats')), pickup:data.get('pickup'), destination:data.get('destination'),
      fare:Number(whole) * 100 + Number(cents.padEnd(2, '0')),
      options:{service:data.get('service'), country:data.get('country'), wishes:data.getAll('wishes')},
      markers:Object.fromEntries(Object.keys(markerLabels).map(key => [key, data.get('marker-' + key)]))
    });
    bookingId = undefined;
    form.reset();
    await refreshTrips();
    notice('Замовлення створено.');
  }));
  return form;
}
function jsonForm(label, submit, callback, max = 70000) {
  const form = element('form');
  const field = element('label', label);
  const input = element('textarea');
  input.required = true;
  input.maxLength = max;
  input.rows = 3;
  field.append(input);
  form.append(field, element('button', submit));
  form.addEventListener('submit', run(async () => { await callback(input.value); form.reset(); }));
  return form;
}
function disclosure(label, content) {
  const detail = element('details');
  detail.append(element('summary', label), content);
  return detail;
}
const pax = passengerUI({element,button,disclosure,run,api,notice,refresh:()=>refreshTrips()});
const extras = rideUI({element, options, button, run, disclosure, api, notice, refresh:() => refreshTrips()});
function tripCard(item, reload = refreshTrips) {
  const {trip, reviewed, assigned} = item;
  const path = 'trips/' + trip.id + '/';
  const card = element('article', null, 'card');
  const role = account.role;
  const status = element('span', statuses[trip.status], 'badge');
  card.append(status, element('h3', trip.pickup + ' → ' + trip.destination),
    element('p', `${(trip.fare / 100).toFixed(2)} ${currencies[trip.options.country]} · ${services[trip.options.service]}`));
  if (trip.options.wishes.length) card.append(element('p', trip.options.wishes.map(wish => preferences[wish]).join(' · '), 'muted'));
  for (const [kind, point] of Object.entries(trip.markers)) card.append(element('p', markerLabels[kind] + ' · ' + point.join(', '), 'muted'));
  if (item.ended || item.created) card.append(element('p', new Date(item.ended ?? item.created).toLocaleString('uk-UA'), 'muted'));
  extras.bargaining(item,role,card,path);
  pax.roster(item,role,card,path,reload);
  extras.settlement(item,role,card,path,reload);
  extras.feedback(item,role,card,path,reload);
  const row = element('div', null, 'row');
  const action = role === 'client' && !item.organizer ? null : actions[role]?.[trip.status];
  const requiresOffer = role === 'driver' && trip.status === 'requested' &&
    (item.manifest?.requested > 1 || item.warnings.length || Object.values(item.driverTerms ?? {}).some(value => !['ask','any'].includes(value)));
  if (action && !requiresOffer) {
    const advance = button(action, async () => {
      await api('trips/' + trip.id + '/advance', {expected:trip.status});
      await refreshTrips();
    }, false);
    row.append(advance);
    if (trip.status === 'arrived') {
      const timer = element('span', '', 'muted');
      row.append(timer);
      function tick() {
        if (!row.isConnected && timer.textContent) return;
        const windowMs = item.manifest?.requested > 1 ? sharedBoardingWindowMs : boardingWindowMs;
        const seconds = Math.max(0, Math.ceil((trip.arrivedAt + windowMs - Date.now()) / 1000));
        timer.textContent = seconds ? 'На посадку · ' + seconds + ' с' : 'Час на посадку минув';
        advance.disabled = role === 'client' ? seconds === 0 : seconds > 0;
        if (seconds) setTimeout(tick, 1000);
      }
      tick();
    }
    if (!(item.manifest?.requested > 1)) card.append(disclosure('Імпорт наступного статусу з мобільного CYBRA', jsonForm('JSON поїздки', 'Імпортувати статус', async value => {
      await api('trips/' + trip.id + '/advance', {expected:trip.status, mobile:parse(value)});
      await refreshTrips();
    })));
  }
  if (role === 'admin') {
    row.append(button(reviewed ? 'Повернути на розгляд' : 'Позначити розглянутою', async () => {
      await api('trips/' + trip.id + '/review', {checked:!reviewed});
      await reload();
    }));
  } else if (item.participant) {
    card.append(disclosure('Описати проблему', jsonForm('Що сталося?', 'Надіслати адміну', async body => {
      await api('trips/' + trip.id + '/report', {body});
      notice('Скаргу надіслано.');
    }, 500)));
  }
  row.append(button('Вивантажити JSON', async () => download(trip, 'cybra-trip-' + trip.id + '.json')));
  card.append(row);
  return card;
}
let refreshTrips;
let lastSnapshot;
function tripView(dashboard) {
  const bookingPanel = element('section');
  if (account.role === 'client') {
    bookingPanel.append(pax.joinForm(dashboard.verified));
    if (dashboard.verified) bookingPanel.append(booking(dashboard), disclosure('Імпорт замовлення з мобільного CYBRA',
      jsonForm('JSON поїздки', 'Імпортувати замовлення', async value => {
        const mobile = parse(value);
        await api('trips', {mobile:mobile.kind === 'pickup-offer' ? mobile.trip : mobile});
        await refreshTrips();
      })));
  }
  if (['client','driver'].includes(account.role)) view.prepend(extras.preferencesForm(account.role,dashboard.profile));
  const header = element('div', null, 'row');
  const list = element('section');
  const history = extras.historyPanel(account.role,tripCard);
  const historyTab = button('Історія',async () => {
    await history.load();
    list.hidden = true;
    bookingPanel.hidden = true;
    history.panel.hidden = false;
    historyTab.setAttribute('aria-pressed','true');
    activeTab.setAttribute('aria-pressed','false');
  });
  const activeTab = button('Активні замовлення',async () => {
    list.hidden = false;
    bookingPanel.hidden = false;
    history.panel.hidden = true;
    historyTab.setAttribute('aria-pressed','false');
    activeTab.setAttribute('aria-pressed','true');
    await refreshTrips();
  });
  activeTab.setAttribute('aria-pressed','true');
  historyTab.setAttribute('aria-pressed','false');
  history.panel.hidden = true;
  header.append(activeTab,historyTab,button('Оновити',async () => history.panel.hidden ? refreshTrips() : history.load()));
  view.prepend(header);
  view.append(bookingPanel,list,history.panel);
  function populate(data) {
    const snapshot = JSON.stringify(data);
    if (account.role === 'client' && data.verified !== dashboard.verified) {
      void render().catch(error=>notice(error.message,true));
      return;
    }
    if (lastSnapshot === snapshot && list.hasChildNodes()) return;
    lastSnapshot = snapshot;
    list.replaceChildren();
    if (!data.trips.length) list.append(element('p', 'Замовлень поки немає.', 'muted'));
    for (const item of data.trips) list.append(tripCard(item));
    if (account.role !== 'admin') return;
    const reports = element('section', null, 'card');
    list.append(pax.verification(data.clients));
    reports.append(element('h2', 'Скарги'));
    if (!data.reports.length) reports.append(element('p', 'Скарг поки немає.', 'muted'));
    for (const report of data.reports) {
      const item = element('article', null, 'item');
      item.append(element('p', report.body), element('p', 'Поїздка · ' + report.trip, 'muted'),
        button(report.closed ? 'Відкрити знову' : 'Закрити скаргу', async () => {
          await api('reports/' + report.id + '/close', {checked:!report.closed});
          await refreshTrips();
        }));
      reports.append(item);
    }
    list.append(reports);
  }
  refreshTrips = async data => populate(data ?? await api('dashboard'));
  populate(dashboard);
}
function ownerView(dashboard) {
  view.append(clone('owner'));
  const issue = $('#issue');
  const settings = $('#settings');
  options(issue.elements.role, {client:roles.client, driver:roles.driver, admin:roles.admin});
  options(settings.elements.asset, Object.fromEntries(assets.map(asset => [asset, asset])));
  settings.elements.amount.value = dashboard.fee.amount;
  settings.elements.asset.value = dashboard.fee.asset || assets[0];
  settings.elements.roads.value = JSON.stringify(dashboard.roads, null, 2);
  async function accounts() {
    const current = await api('dashboard');
    $('#accounts').replaceChildren(...current.accounts.map(item => {
      const record = element('div', null, 'item');
      record.append(element('strong', item.name + ' · ' + roles[item.role]));
      if (item.revoked) record.append(element('p', 'Ключ відкликано', 'muted'));
      else if (item.role !== 'owner') {
        const row = element('div', null, 'row');
        row.append(button('Відкликати ключ', async () => {
          if (!window.confirm('Відкликати ключ цього акаунта?')) return;
          await api('revoke', {id:item.id});
          await accounts();
        }));
        record.append(row);
      }
      return record;
    }));
  }
  issue.addEventListener('submit', run(async () => {
    const result = await api('accounts', Object.fromEntries(new FormData(issue)));
    issue.reset();
    $('#issued').hidden = false;
    $('#issued input').value = result.token;
    $('#issued input').select();
    await accounts();
  }));
  settings.addEventListener('submit', run(async () => {
    const data = Object.fromEntries(new FormData(settings));
    const roads = parse(data.roads);
    await api('settings', {...data, roads:roads.kind === 'road-marks' ? roads.roads : roads});
    notice('Налаштування збережено.');
  }));
  $('#preview').addEventListener('click', run(async () => {
    const { fee: policy } = await api('dashboard');
    download({kind:'commission-preview', policy:fee(policy.amount, policy.asset)}, 'cybra-commission.json');
  }));
  return accounts();
}
async function render() {
  const current = ++generation;
  updateHeader();
  view.replaceChildren();
  $('#heading').textContent = account?.role === target ? headings[target] : 'Вхід · ' + roles[target];
  if (account?.role !== target) {
    view.append(login());
    return;
  }
  const data = await api('dashboard');
  if (current !== generation) return;
  if (target === 'owner') await ownerView(data);
  else tripView(data);
}
setInterval(async () => {
  if (pending || document.hidden || !account || account.role !== target ||
      target === 'owner' || view.querySelector('article details[open]') || !refreshTrips) return;
  const current = generation;
  const refresh = refreshTrips;
  try {
    const data = await api('dashboard');
    if (current !== generation || pending || view.querySelector('article details[open]')) return;
    await refresh(data);
    $('#connection').textContent = 'Вузол онлайн';
  } catch {
    $('#connection').textContent = 'Зв’язок із вузлом втрачено';
  }
}, 5000);
$('#sign-out').addEventListener('click', run(async () => {
  await api('session', {token:null});
  account = null;
  bookingId = undefined;
  await render();
}));
try {
  ({account} = await api('session'));
  if (account && !chosenRole) selectRole(account.role);
  $('#connection').textContent = 'Вузол онлайн';
  await render();
} catch (error) {
  $('#connection').textContent = 'Вузол недоступний';
  notice(error.message, true);
}
