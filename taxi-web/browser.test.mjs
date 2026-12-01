import assert from 'node:assert/strict';
import { execFileSync, spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import { chromium } from 'playwright';
import jsQR from 'jsqr';

test('mobile browser: onboarding, settlement, incident review and shared booking', {timeout:60000}, async t => {
  const dir = mkdtempSync(join(tmpdir(),'cybra-booking-ui-'));
  const entry = fileURLToPath(new URL('./server.mjs',import.meta.url));
  const env = {...process.env, HOST:'127.0.0.1', PORT:'0', CYBRA_TAXI_DB:join(dir,'test.sqlite')};
  const owner = JSON.parse(execFileSync(process.execPath,[entry,'owner'],{env,encoding:'utf8'}));
  const node = spawn(process.execPath,[entry],{env,stdio:['ignore','pipe','inherit']});
  let browser;
  t.after(async () => {
    await browser?.close();
    if (node.exitCode === null && node.signalCode === null) {
      const closed = once(node,'close');
      node.kill();
      await closed;
    }
    rmSync(dir,{recursive:true,force:true});
  });
  const [line] = await once(node.stdout,'data');
  const address = line.toString().match(/http:\/\/\S+/)[0];
  browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
  const page = await browser.newPage({viewport:{width:390,height:844}});
  page.setDefaultTimeout(10000);
  const errors = [];
  page.on('pageerror',error => errors.push(error.message));

  const button = name => page.getByRole('button',{name,exact:true});
  const label = name => page.getByLabel(name,{exact:true});
  const summary = text => page.locator('summary').filter({hasText:text}).first();
  async function clickAndWait(name, path, status = 200) {
    const response = page.waitForResponse(res => new URL(res.url()).pathname === '/api/' + path &&
      res.request().method() === 'POST');
    await button(name).click();
    const result = await response;
    assert.equal(result.status(),status,await result.text());
    await page.locator('body[aria-busy=true]').waitFor({state:'hidden'});
    return result.json();
  }
  async function login(role,key) {
    await button(role).click();
    await label('Ключ доступу').fill(key);
    await clickAndWait('Увійти','session');
  }
  async function logout() {
    await clickAndWait('Вийти','session');
    await button('Вийти').waitFor({state:'hidden'});
  }
  async function preferences(value) {
    await summary('Мої переваги').click();
    await label('Музика').selectOption(value);
    await clickAndWait('Зберегти переваги','profile');
    await page.getByText('Переваги збережено.',{exact:false}).waitFor();
    await summary('Мої переваги').click();
  }

  await page.goto(address);
  await login('Суперадмін',owner.token);
  const keys = {};
  for (const role of ['client','driver','admin']) {
    await label('Ім’я').fill('Тестер ' + role);
    await page.locator('#issue select').selectOption(role);
    const result = await clickAndWait('Створити ключ','accounts',201);
    keys[role] = result.token;
    await page.waitForFunction(token => document.querySelector('#issued input').value === token,result.token);
  }
  await logout();
  await login('Адмін',keys.admin);
  page.once('dialog',dialog=>dialog.accept());
  await clickAndWait('Підтвердити верифікацію','verification');
  await logout();
  await login('Клієнт',keys.client);
  await preferences('pop');
  await label('Звідки').fill('Вокзал');
  await label('Куди').fill('Центр');
  await label('Погоджена ціна').fill('250.00');
  const {trip} = await clickAndWait('Створити замовлення','trips',201);
  const tripPath = 'trips/' + trip.id + '/';
  await page.getByRole('heading',{name:'Вокзал → Центр'}).waitFor();
  await logout();

  await login('Водій',keys.driver);
  await preferences('rock');
  await summary('Умови поїздки й торги').click();
  await page.getByText('Узгодьте перед поїздкою · Музика').waitFor();
  await label('Запропонована ціна (UAH)').fill('300.00');
  await label('Я прочитав умови клієнта та готовий обговорити розбіжності.').check();
  await clickAndWait('Надіслати пропозицію',tripPath+'offer');
  await page.getByText('Пропозицію надіслано клієнту.').waitFor();
  await logout();

  await login('Клієнт',keys.client);
  await summary('Умови та пропозиції (1)').click();
  await page.getByText('Узгодьте · Музика',{exact:true}).waitFor();
  page.once('dialog',dialog => dialog.accept());
  await clickAndWait('Погодити ціну та умови',tripPath+'choose');
  await page.getByText('Водій прийняв',{exact:true}).waitFor();
  await logout();

  await login('Водій',keys.driver);
  await summary('Розрахунок').click();
  const iban = 'UA213223130000026007233566001';
  await label('IBAN для QR (можна залишити порожнім)').fill(iban);
  await clickAndWait('Зберегти реквізити',tripPath+'requisites');
  await clickAndWait('Повідомити про прибуття',tripPath+'advance');
  await page.getByText('Водій на місці',{exact:true}).waitFor();
  await logout();

  await login('Клієнт',keys.client);
  await summary('Розрахунок').click();
  const image = await page.locator('canvas').evaluate(canvas => {
    const {width,height} = canvas;
    return {width,height,data:[...canvas.getContext('2d').getImageData(0,0,width,height).data]};
  });
  const decoded = jsQR(Uint8ClampedArray.from(image.data),image.width,image.height);
  assert.equal(decoded?.data,`IBAN: ${iban}\nСума: 300.00 UAH\nПоїздка: ${trip.id}`);
  await summary('Пасажири (1)').click();
  const {code}=await clickAndWait('Показати мій код посадки',tripPath+'seat-code');
  await logout();
  await login('Водій',keys.driver);
  await summary('Пасажири (1)').click();
  await label('Код посадки · Тестер client').fill(code);
  await clickAndWait('Підтвердити посадку · Тестер client',tripPath+'board-seat');
  await logout();
  await login('Клієнт',keys.client);
  await clickAndWait('Підтвердити посадку',tripPath+'advance');
  await clickAndWait('Завершити поїздку',tripPath+'advance');
  await button('Історія').click();
  await summary('Розрахунок · Очікує підтвердження').click();
  await label('Моє підтвердження').selectOption('confirmed');
  await clickAndWait('Зберегти статус',tripPath+'payment');
  await summary('Якість поїздки').click();
  await label('Як пройшла поїздка?').selectOption('conflict');
  await label('Причина проблеми або конфлікту').selectOption('comfort');
  await label('Опис для адміністратора').fill('Гучна музика');
  await clickAndWait('Зберегти відгук',tripPath+'feedback');
  await page.locator('article details[open]').waitFor({state:'hidden'});
  await logout();

  await login('Водій',keys.driver);
  await button('Історія').click();
  await page.getByText(/Підтверджений заробіток · 0\.00 UAH/).waitFor();
  await summary('Розрахунок · Очікує підтвердження').click();
  await label('Моє підтвердження').selectOption('confirmed');
  await clickAndWait('Зберегти статус',tripPath+'payment');
  await page.getByText(/Підтверджений заробіток · 300\.00 UAH/).waitFor();
  await logout();

  await login('Адмін',keys.admin);
  await button('Історія').click();
  await label('Фільтр історії').selectOption('incidents');
  await summary('Якість поїздки').click();
  await page.getByText('Гучна музика',{exact:true}).waitFor();

  await logout();
  await login('Суперадмін',owner.token);
  await label('Ім’я').fill('Пасажир два');
  const guest=await clickAndWait('Створити ключ','accounts',201);
  await logout();
  await login('Адмін',keys.admin);
  page.once('dialog',dialog=>dialog.accept());
  await clickAndWait('Підтвердити верифікацію','verification');
  await logout();
  await login('Клієнт',keys.client);
  await label('Звідки').fill('Вокзал');
  await label('Куди').fill('Парк');
  await label('Кількість місць').selectOption('2');
  await label('Погоджена ціна').fill('301.01');
  const {trip:group}=await clickAndWait('Створити замовлення','trips',201);
  const groupPath='trips/'+group.id+'/';
  await summary('Пасажири (1)').click();
  const invite=await clickAndWait('Створити запрошення',groupPath+'invite');
  await logout();
  await login('Клієнт',guest.token);
  await summary('Приєднатися за запрошенням').click();
  await label('Код запрошення').fill(invite.code);
  await clickAndWait('Приєднатися','join');
  await page.getByRole('heading',{name:'Вокзал → Парк'}).waitFor();
  await logout();
  await login('Водій',keys.driver);
  await summary('Умови поїздки й торги').click();
  await label('Кількість місць у пропозиції').selectOption('2');
  await label('Я прочитав умови клієнта та готовий обговорити розбіжності.').check();
  await clickAndWait('Надіслати пропозицію',groupPath+'offer');
  await logout();
  await login('Клієнт',keys.client);
  await summary('Умови та пропозиції (1)').click();
  page.once('dialog',dialog=>dialog.accept());
  await clickAndWait('Погодити ціну та умови',groupPath+'choose');
  await logout();
  await login('Водій',keys.driver);
  await summary('Пасажири (2)').click();
  page.once('dialog',dialog=>dialog.accept());
  await clickAndWait('Погодити список і поділити ціну',groupPath+'lock');
  await summary('Пасажири (2)').click();
  await page.getByText(/150\.51 UAH/).waitFor();
  await page.getByText(/150\.50 UAH/).waitFor();
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth),false);
  assert.deepEqual(errors,[]);
});
