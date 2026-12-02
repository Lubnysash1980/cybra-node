import { currencies } from './domain/services.mjs';

const labels = {shared_requested:'Збільшено кількість місць',shared_proposed:'Клієнт просить додати місця',
  shared_approved:'Водій погодив додаткові місця',shared_rejected:'Водій відхилив додаткові місця',
  removed:'Водій прибрав пасажира зі списку',created:'Створено замовлення',joined:'Додано пасажира',left:'Пасажир вийшов зі списку',
  unverified_join_blocked:'Спробу приєднання неверифікованого акаунта заблоковано',invite_issued:'Видано запрошення',
  offer:'Пропозиція водія',driver_assigned:'Водій погодив кількість місць',locked:'Список і частки зафіксовано',
  unlocked:'Список знову відкрито',share_agreed:'Пасажир погодив частку',code_issued:'Видано код посадки',
  verification_revoked:'Верифікацію учасника відкликано',boarded:'Водій підтвердив посадку',status:'Зміна статусу поїздки','flag-roster':'Проблема зі списком',
  'resolve-roster':'Адмін опрацював проблему',seat_payment:'Підтвердження розрахунку місця'};

export function passengerUI({element,button,disclosure,run,api,notice,refresh}) {
  function form(label,caption,callback,{pattern,max=300}={}) {
    const node = element('form');
    const wrap = element('label',label);
    const input = element('input');
    input.required=true;
    input.maxLength=max;
    if (pattern) input.pattern=pattern;
    wrap.append(input);
    node.append(wrap,element('button',caption));
    node.addEventListener('submit',run(async () => { await callback(input.value.trim()); input.value=''; }));
    return node;
  }
  function joinForm(verified) {
    if (!verified) return element('p','Верифікація очікує підтвердження адміна. Замовлення та приєднання стануть доступними після перевірки.','warning');
    return disclosure('Приєднатися за запрошенням',form('Код запрошення','Приєднатися',async code=>{
      await api('join',{code});
      await refresh();
      notice('Вас додано до списку поїздки.');
    },{pattern:'[a-f0-9]{32}',max:32}));
  }
  function verification(clients) {
    const box = element('section',null,'card');
    box.append(element('h2','Верифікація пасажирів'),element('p','Підтверджуйте акаунт після перевірки особи за процедурою служби.'));
    if (!clients.length) box.append(element('p','Акаунтів пасажирів поки немає.'));
    for (const client of clients) {
      const row = element('div',null,'item');
      row.append(element('h3',client.name),element('p', 'Акаунт · ' + client.id,'muted'),
        element('p',client.verified ? 'Верифіковано' : 'Очікує перевірки','muted'),
        button(client.verified ? 'Відкликати верифікацію' : 'Підтвердити верифікацію',async () => {
          if (!window.confirm(client.verified ? 'Відкликати перевірку цього акаунта?' : 'Перевірку особи завершено?')) return;
          await api('verification',{account:client.id,verified:!client.verified});
          await refresh();
        }));
      box.append(row);
    }
    return box;
  }
  function roster(item,role,card,path,reload) {
    if (!item.manifest) return;
    const m=item.manifest;
    const {trip}=item;
    const box=element('div');
    const code=element('output');
    box.append(element('p',m.count + ' у списку · ' + (m.capacity ?? m.requested) + ' місць · ' +
      (m.locked?'Список зафіксовано':'Список відкрито')),code);
    if (m.problem) box.append(element('p','Проблема з пасажирами · потрібен розгляд адміна','warning'));
    const capacity=m.capacity??m.requested;
    if (m.owner && capacity<4 && ['requested','accepted'].includes(trip.status)) {
      box.append(disclosure('Додати місця й поділити ціну',
        form('Нова загальна кількість пасажирів','Запропонувати кількість',async value=>{
          await api(path+'request-share',{capacity:Number(value)});await reload();
        },{pattern:'[2-4]',max:1})));
    }
    if (m.requestedChange) {
      box.append(element('p','Клієнт запропонував до '+m.requestedChange+' пасажирів.'));
      if (item.assigned) for (const accepted of [true,false]) {
        box.append(button(accepted?'Дозволити додаткові місця':'Залишити поточну кількість',async ()=>{
          await api(path+'approve-share',{accepted,capacity:m.requestedChange});await reload();
        }));
      }
    }
    if (m.owner && m.requested>1 && !m.locked) {
      box.append(button('Створити запрошення',async ()=>{
        const result=await api(path+'invite',{});
        code.textContent='Код запрошення · '+result.code;
      }));
    }
    if (m.member && !m.owner && !m.locked) {
      box.append(button('Вийти зі списку',async ()=>{ await api(path+'leave',{}); await reload(); }));
    }
    if (item.assigned && trip.status==='accepted' && m.requested>1) {
      if (m.locked) box.append(button('Знову відкрити список',async ()=>{await api(path+'unlock',{});await reload();}));
      else box.append(button('Погодити список і поділити ціну',async ()=>{
        if (!window.confirm('Погодити поточний список із '+m.count+' пасажирами?')) return;
        await api(path+'lock',{count:m.count,members:m.seats.map(seat=>seat.account)});
        await reload();
      }));
    }
    for (const seat of m.seats) {
      const row=element('div',null,'item');
      row.append(element('h3',seat.name),element('p',[
        seat.verified?'Верифіковано':'Верифікація недійсна',seat.boarded?'Посадку підтверджено':'Очікує посадки',
        seat.share==null?'Частку ще не визначено':(seat.share/100).toFixed(2)+' '+currencies[trip.options.country],
        seat.agreed?'Частку погоджено':'Підтвердження частки очікується'
      ].join(' · ')));
      if (role==='client' && m.locked && trip.status==='accepted' && !seat.agreed) {
        row.append(button('Погодити мою частку',async ()=>{await api(path+'agree-share',{share:seat.share});await reload();}));
      }
      if (item.assigned && trip.status==='accepted' && !m.locked && seat.account!==m.organizerId) {
        row.append(button('Прибрати зі списку · '+seat.name,async ()=>{
          if (!window.confirm('Прибрати цього пасажира зі списку?')) return;
          await api(path+'remove-seat',{passenger:seat.account});await reload();
        }));
      }
      if (trip.status==='arrived' && !seat.boarded && !m.problem) {
        if (role==='client') row.append(button('Показати мій код посадки',async ()=>{
          const result=await api(path+'seat-code',{});
          code.textContent='Покажіть код водію · '+result.code;
        }));
        if (item.assigned) row.append(form('Код посадки · '+seat.name,'Підтвердити посадку · '+seat.name,async value=>{
          await api(path+'board-seat',{passenger:seat.account,code:value});
          await reload();
        },{pattern:'[0-9]{8}',max:8}));
      }
      box.append(row);
    }
    if (item.assigned && !m.problem && ['accepted','arrived','boarding','completed'].includes(trip.status)) {
      box.append(disclosure('Сторонній або неверифікований пасажир',
        form('Що сталося?','Позначити поїздку проблемною',async reason=>{await api(path+'flag-roster',{reason});await reload();})));
    }
    if (role==='admin' && m.problem) {
      box.append(form('Рішення адміністратора','Опрацювати проблему',async reason=>{
        await api(path+'resolve-roster',{reason});await reload();
      }));
    }
    if (m.events.length) {
      const list=element('ol');
      for (const event of m.events) {
        const parts=[new Date(event.at).toLocaleString('uk-UA'),labels[event.action]??event.action];
        parts.push('Акаунт дії · '+event.actor);
        if (event.subject) parts.push(m.seats.find(seat=>seat.account===event.subject)?.name??event.subject);
        if (event.details) {
          const details=JSON.parse(event.details);
          if (details.reason) parts.push(details.reason);
          if (details.capacity) parts.push('місць '+details.capacity);
          if (details.status) parts.push(details.status);
        }
        list.append(element('li',parts.join(' · ')));
      }
      box.append(disclosure('Журнал поїздки',list));
    }
    card.append(disclosure('Пасажири ('+m.count+')'+(m.problem?' · проблема':''),box));
  }
  return {joinForm,verification,roster};
}
