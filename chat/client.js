'use strict';

const messages = document.querySelector('#messages');
const status = document.querySelector('#status');
const sendStatus = document.querySelector('#send-status');
const form = document.querySelector('#form');
const input = document.querySelector('#message');
const button = form.querySelector('button');
const roomForm = document.querySelector('#room-form');
const roomInput = document.querySelector('#room-key');
const createRoom = document.querySelector('#create-room');
const lobby = document.querySelector('#lobby');
const signIn = document.querySelector('#sign-in');
let activeRoom = '';
let roomRevision = 0;
const drafts = new Map();

let last = '';
let refreshing;

function refresh() {
  if (!refreshing) {
    const pending = loadMessages(roomRevision).finally(() => {
      if (refreshing === pending) refreshing = undefined;
    });
    refreshing = pending;
  }
  return refreshing;
}

async function loadMessages(revision) {
  try {
    const response = await fetch('/api/messages', {
      cache: 'no-store',
      headers: roomHeaders(),
      signal: AbortSignal.timeout(5000),
    });
    if (revision !== roomRevision) return;
    if (!response.ok) {
      if (response.status === 401) {
        messages.replaceChildren();
        last = '';
      }
      status.textContent = ({
        400: 'Створіть кімнату або введіть ключ.',
        401: 'Увійдіть через CYBRA ID.',
        404: 'Кімнату не знайдено. Перевірте ключ.',
        503: 'Сервіс CYBRA ID недоступний.',
      })[response.status] || 'Не вдалося завантажити історію.';
      return;
    }
    const data = await response.json();
    if (revision !== roomRevision) return;
    const key = JSON.stringify(data.messages.map(message => message.id));
    if (last !== key) {
      messages.replaceChildren(...data.messages.map(message => {
        const item = document.createElement('li');
        const time = document.createElement('small');
        time.textContent = [message.author, new Date(message.createdAt).toLocaleString('uk-UA')].filter(Boolean).join(' · ');
        item.append(time, document.createTextNode(message.text));
        return item;
      }));
      last = key;
    }
    status.textContent = activeRoom ? 'Онлайн · приватна кімната' : 'Онлайн · локальна кімната';
  } catch {
    if (revision === roomRevision) status.textContent = 'Немає зв’язку із сервером';
  }
}

function roomHeaders() {
  return activeRoom ? {'X-CYBRA-Room':activeRoom} : {};
}

function openRoom(key) {
  if (button.disabled || key === activeRoom) return;
  if (input.value) drafts.set(activeRoom, input.value);
  else drafts.delete(activeRoom);
  roomRevision += 1;
  activeRoom = key;
  roomInput.value = key;
  input.value = drafts.get(key) || '';
  refreshing = undefined;
  last = '';
  messages.replaceChildren();
  sendStatus.textContent = '';
  status.textContent = 'Підключення…';
  refresh();
}

roomForm.addEventListener('submit', event => {
  event.preventDefault();
  openRoom(roomInput.value.trim());
});
lobby.addEventListener('click', () => openRoom(''));
createRoom.addEventListener('click', async () => {
  if (button.disabled) return;
  const revision = roomRevision;
  createRoom.disabled = true;
  try {
    const response = await fetch('/api/rooms', {
      method:'POST',
      signal:AbortSignal.timeout(5000),
    });
    if (!response.ok) throw new Error('Room creation failed');
    const {key} = await response.json();
    if (revision === roomRevision) openRoom(key);
    if (activeRoom !== key) roomInput.value = key;
    sendStatus.textContent = 'Кімнату створено. Збережіть ключ для повторного входу.';
  } catch {
    sendStatus.textContent = 'Не вдалося створити кімнату. Перевірте підключення та вхід.';
  } finally {
    createRoom.disabled = false;
  }
});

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
      headers: {'Content-Type': 'application/json', ...roomHeaders()},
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

fetch('/api/config', {signal:AbortSignal.timeout(5000)})
  .then(response => response.ok ? response.json() : null)
  .then(config => {
    if (!config?.identityUrl) return;
    signIn.href = config.identityUrl + '/';
    signIn.hidden = false;
    lobby.hidden = true;
  })
  .catch(() => {});
refresh();
setInterval(refresh, 3000);
