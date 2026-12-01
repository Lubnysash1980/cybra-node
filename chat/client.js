'use strict';

const messages = document.querySelector('#messages');
const status = document.querySelector('#status');
const sendStatus = document.querySelector('#send-status');
const form = document.querySelector('#form');
const input = document.querySelector('#message');
const button = form.querySelector('button');

let last = '';
let refreshing;

function refresh() {
  refreshing ??= loadMessages().finally(() => {
    refreshing = undefined;
  });
  return refreshing;
}

async function loadMessages() {
  try {
    const response = await fetch('/api/messages', {
      cache: 'no-store',
      signal: AbortSignal.timeout(5000),
    });
    if (!response.ok) throw new Error('History request failed');
    const data = await response.json();
    const key = JSON.stringify(data.messages.map(message => message.id));
    if (last !== key) {
      messages.replaceChildren(...data.messages.map(message => {
        const item = document.createElement('li');
        const time = document.createElement('small');
        time.textContent = new Date(message.createdAt).toLocaleString('uk-UA');
        item.append(time, document.createTextNode(message.text));
        return item;
      }));
      last = key;
    }
    status.textContent = 'Онлайн · локальний режим';
  } catch {
    status.textContent = 'Немає зв’язку із сервером';
  }
}

form.addEventListener('submit', async event => {
  event.preventDefault();
  if (button.disabled) return;
  const draft = input.value;
  if (!draft.trim()) {
    sendStatus.textContent = 'Введіть повідомлення.';
    input.focus();
    return;
  }

  button.disabled = true;
  sendStatus.textContent = 'Надсилання…';
  try {
    const response = await fetch('/api/messages', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({text: draft}),
      signal: AbortSignal.timeout(10000),
    });
    if (!response.ok) throw new Error('Send request failed');
    if (input.value === draft) input.value = '';
    sendStatus.textContent = 'Повідомлення збережено.';
    await refreshing;
    await refresh();
  } catch {
    sendStatus.textContent = 'Не вдалося підтвердити надсилання. Перевірте історію перед повтором.';
  } finally {
    button.disabled = false;
  }
});

refresh();
setInterval(refresh, 3000);
