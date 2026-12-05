import { encode } from './vendor/uqr.mjs';
import { answers, conditions, conversation, music, outcomes, reasons } from './domain/ride-extras.mjs';
import { currencies } from './domain/services.mjs';

const states = {pending:'Очікує підтвердження',confirmed:'Підтверджено',denied:'Не підтверджено'};
const fields = [
  ['music','Музика',music], ['conversation','Розмова',conversation],
  ...Object.entries(conditions).map(([key,label]) => [key,label,answers])
];
const money = (value, country) => (value / 100).toFixed(2) + ' ' + currencies[country];
const termsText = terms => fields.filter(([key]) => !['ask','any'].includes(terms[key]))
  .map(([key,label,choices]) => label + ' · ' + choices[terms[key]]).join(', ') || 'Без зазначених умов';

export function latestRequestGate() {
  let version = 0;
  return {
    begin: () => ++version,
    isCurrent: requestVersion => requestVersion === version
  };
}

export function rideUI({element, options, button, run, disclosure, api, notice, refresh}) {
  let fieldNumber = 0;
  function field(form, label, name, choices, value) {
    const wrapper = element('label');
    const title = element('span',label);
    title.id = 'ride-field-' + ++fieldNumber;
    const input = element(choices ? 'select' : 'input');
    input.name = name;
    input.setAttribute('aria-labelledby',title.id);
    if (choices) options(input, choices);
    input.value = value ?? '';
    wrapper.append(title,input);
    form.append(wrapper);
    return input;
  }
  function submit(form, caption, action) {
    form.append(element('button', caption));
    form.addEventListener('submit', run(() => action(Object.fromEntries(new FormData(form)))));
    return form;
  }
  function preferencesForm(role, values) {
    const form = element('form', null, 'card');
    form.append(element('p', role === 'client' ? 'Для багажу, тварин і крісла виберіть «Так», якщо це потрібно.' :
      'Для багажу, тварин і крісла виберіть «Так», якщо можете виконати умову.'));
    for (const [key,label,choices] of fields) field(form,label,key,choices,values[key]);
    submit(form,'Зберегти переваги',async data => {
      await api('profile',data);
      await refresh();
      notice('Переваги збережено. Умови вже створених замовлень залишаються в їхніх картках.');
    });
    return disclosure('Мої переваги',form);
  }
  function qrCode(iban, trip) {
    const payload = ['IBAN: ' + iban, 'Сума: ' + money(trip.fare,trip.options.country), 'Поїздка: ' + trip.id].join('\n');
    const result = encode(payload, {border:4});
    const canvas = element('canvas');
    canvas.width = canvas.height = result.size * 5;
    canvas.setAttribute('aria-label', 'QR з IBAN, сумою та номером поїздки');
    const context = canvas.getContext('2d');
    context.fillStyle = '#fff';
    context.fillRect(0,0,canvas.width,canvas.height);
    context.fillStyle = '#000';
    result.data.forEach((row,y) => row.forEach((cell,x) => { if (cell) context.fillRect(x*5,y*5,5,5); }));
    return canvas;
  }
  function bargaining(item, role, card, path) {
    const {trip, clientTerms, driverTerms, warnings, offers} = item;
    if (role !== 'driver' && role !== 'client') return;
    const summary = element('div');
    summary.append(element('p','Клієнт · ' + termsText(clientTerms)));
    if (driverTerms) summary.append(element('p','Водій · ' + termsText(driverTerms)));
    if (warnings.length) summary.append(element('p','Узгодьте перед поїздкою · ' + warnings.join(', '),'warning'));
    if (trip.status === 'requested' && role === 'driver') {
      const form = element('form');
      const amount = field(form,'Запропонована ціна (' + currencies[trip.options.country] + ')','fare',null,
        ((offers[0]?.fare ?? trip.fare)/100).toFixed(2));
      amount.required = true;
      amount.inputMode = 'decimal';
      const capacity = item.manifest?.requested ?? 1;
      if (capacity > 1) {
        const choices = Object.fromEntries(Array.from({length:capacity-item.manifest.count+1},(_,index)=>{
          const seats=index+item.manifest.count;
          return [seats,String(seats)];
        }));
        field(form,'Кількість місць у пропозиції','capacity',choices,offers[0]?.capacity ?? capacity);
      }
      const confirm = element('label','Я прочитав умови клієнта та готовий обговорити розбіжності.');
      const checkbox = element('input');
      checkbox.type = 'checkbox';
      checkbox.required = true;
      confirm.prepend(checkbox);
      form.append(confirm);
      summary.append(submit(form,'Надіслати пропозицію',async data => {
        if (!/^\d{1,6}(?:[.,]\d{1,2})?$/.test(data.fare.trim())) throw new Error('Вкажіть ціну.');
        const [whole,cents=''] = data.fare.trim().split(/[.,]/);
        await api(path + 'offer',{capacity:Number(data.capacity ?? 1),fare:Number(whole)*100+Number(cents.padEnd(2,'0'))});
        await refresh();
        notice('Пропозицію надіслано клієнту.');
      }));
    }
    if (trip.status === 'requested' && role === 'client') {
      if (!offers.length) summary.append(element('p','Пропозицій від водіїв поки немає.','muted'));
      for (const offer of offers) {
        const box = element('div',null,'item');
        box.append(element('strong',offer.name + ' · ' + money(offer.fare,trip.options.country) + ' · місць ' + offer.capacity),
          element('p',termsText(offer.terms)));
        if (offer.warnings.length) box.append(element('p','Узгодьте · ' + offer.warnings.join(', '),'warning'));
        box.append(button('Погодити ціну та умови',async () => {
          if (!window.confirm('Ви погоджуєте ціну й умови водія для цієї поїздки?')) return;
          await api(path + 'choose',{driver:offer.driver,fare:offer.fare,capacity:offer.capacity,terms:JSON.stringify(offer.terms)});
          await refresh();
        }));
        summary.append(box);
      }
    }
    card.append(disclosure(role === 'client' && trip.status === 'requested' ?
      'Умови та пропозиції (' + offers.length + ')' : 'Умови поїздки й торги',summary));
  }
  function settlement(item, role, card, path, reload) {
    const {trip,participant,payment,iban} = item;
    if (!payment || trip.status === 'missed' || trip.status === 'requested') return;
    const box = element('div');
    box.append(element('p','Клієнт і водій розраховуються напряму. Комісія CYBRA сплачується окремо.'));
    if (trip.fee.amount !== '0') {
      box.append(element('p','Окрема комісія CYBRA · ' + trip.fee.amount + ' найменших одиниць · ' + trip.fee.asset,'muted'));
    }
    const group = (item.manifest?.requested ?? 1) > 1;
    if (participant && iban) {
      if (!group) box.append(qrCode(iban,trip));
      else for (const seat of item.manifest.seats.filter(seat=>seat.agreed && seat.share!=null)) {
        box.append(element('p',seat.name+' · '+money(seat.share,trip.options.country)),qrCode(iban,{...trip,fare:seat.share}));
      }
      box.append(element('p','Відскануйте QR звичайним QR-сканером. Він містить IBAN, суму й номер поїздки.'));
      const account = field(box,'IBAN водія','iban',null,iban);
      account.readOnly = true;
      box.append(button('Скопіювати IBAN',async () => {
        try { await navigator.clipboard.writeText(iban); notice('IBAN скопійовано.'); }
        catch { account.focus(); account.select(); notice('Виділений IBAN можна скопіювати вручну.'); }
      }));
    }
    if (role === 'driver' && participant && ![payment.client,payment.driver].includes('confirmed')) {
      const form = element('form');
      field(form,'IBAN для QR (можна залишити порожнім)','iban',null,iban).maxLength = 42;
      box.append(submit(form,'Зберегти реквізити',async data => { await api(path+'requisites',data); await reload(); }));
    }
    if (trip.status === 'completed' && group) {
      for (const seat of item.manifest.seats) {
        box.append(element('p',seat.name+' · '+money(seat.share,trip.options.country)+' · '+states[seat.payment]));
        if (participant) {
          const paymentForm=element('form');
          field(paymentForm,'Підтвердження · '+seat.name,'status',
            {pending:'Очікує',confirmed:'Підтверджено',denied:'Не відбулося'},
            (role==='driver'?seat.driverPayment:seat.clientPayment)??'pending');
          box.append(submit(paymentForm,'Зберегти · '+seat.name,async data=>{
            await api(path+'seat-payment',{status:data.status,passenger:seat.account});
            await reload();
          }));
        }
      }
    } else if (trip.status === 'completed') {
      box.append(element('p','Стан розрахунку · ' + states[payment.status]),
        element('p','Клієнт · ' + states[payment.client ?? 'pending'] + ' / Водій · ' + states[payment.driver ?? 'pending'],'muted'));
      if (participant) {
        const form = element('form');
        field(form,'Моє підтвердження','status',
          {pending:'Ще не підтверджую',confirmed:role === 'driver' ? 'Гроші отримано' : 'Оплату здійснено',denied:'Розрахунок не відбувся'},
          payment[role] ?? 'pending');
        box.append(submit(form,'Зберегти статус',async data => { await api(path+'payment',data); await reload(); }));
      }
    }
    card.append(disclosure('Розрахунок' + (trip.status === 'completed' && !group ? ' · ' + states[payment.status] : ''), box));
  }
  function feedback(item, role, card, path, reload) {
    if (!['completed','missed'].includes(item.trip.status)) return;
    const box = element('div');
    if (role === 'admin') {
      for (const review of item.reviews) {
        box.append(element('p',(review.role === 'client' ? 'Клієнт' : 'Водій') + ' · ' +
          outcomes[review.outcome] + (review.reason ? ' · ' + reasons[review.reason] : '')));
        if (review.note) box.append(element('p',review.note));
      }
      if (!item.reviews.length) box.append(element('p','Відгуків поки немає.'));
    } else if (role !== 'client' || item.organizer) {
      const prior = item.reviews[0];
      const form = element('form');
      field(form,'Як пройшла поїздка?','outcome',outcomes,prior?.outcome ?? 'good');
      field(form,'Причина проблеми або конфлікту','reason',{'':'Виберіть причину',...reasons},prior?.reason);
      const label = element('label','Опис для адміністратора');
      const note = element('textarea');
      note.name = 'note';
      note.maxLength = 500;
      note.value = prior?.note ?? '';
      label.append(note);
      form.append(label);
      box.append(submit(form,'Зберегти відгук',async data => { await api(path+'feedback',data); await reload(); }));
    } else return;
    card.append(disclosure('Якість поїздки',box));
  }
  function historyPanel(role, tripCard) {
    const panel = element('section',null,'card');
    const controls = element('div',null,'row');
    const list = element('div');
    const totals = element('div');
    let cursor = null;
    const requestGate = latestRequestGate();
    const filters = {all:'Усі поїздки',confirmed:'Підтверджені розрахунки',unconfirmed:'Непідтверджені розрахунки'};
    if (role === 'admin') filters.incidents = 'Проблеми та конфлікти';
    const filter = field(controls,'Фільтр історії','filter',filters,'all');
    filter.addEventListener('change',run(async () => load()));
    const next = button('Ще поїздки',async () => load(false));
    next.hidden = true;
    async function load(reset=true) {
      const version = requestGate.begin();
      const params = new URLSearchParams({kind:filter.value});
      if (!reset && cursor) params.set('before',cursor);
      const current = await api('history?' + params);
      // A slower response must never overwrite a newer filter or refresh.
      if (!requestGate.isCurrent(version)) return;
      if (reset) {
        list.replaceChildren();
        totals.replaceChildren(element('p','Завершені поїздки · ' + current.totals.reduce((count,row)=>count+row.count,0)));
        for (const row of current.totals) {
          totals.append(element('p',(role === 'driver' ? 'Підтверджений заробіток' : 'Підтверджені розрахунки') +
            ' · ' + money(row.confirmed,row.country) + ' / Непідтверджено · ' + money(row.unconfirmed,row.country)));
        }
        if (!current.trips.length) list.append(element('p','Історія поки порожня.','muted'));
      }
      for (const item of current.trips) list.append(tripCard(item,load));
      cursor = current.next;
      next.hidden = cursor == null;
    }
    controls.append(button('Оновити історію',async () => load()));
    panel.append(element('h2','Історія поїздок'),controls,totals,list,next);
    return {panel,load};
  }
  return {preferencesForm,bargaining,settlement,feedback,historyPanel};
}
