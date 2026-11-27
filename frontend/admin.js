'use strict';


let adminKey = '';
let events = [];
const $ = (id) => document.getElementById(id);

function show(el, visible) { el.classList.toggle('hidden', !visible); }
function message(text, isError = false, target = $('dashboard-message')) {
  target.textContent = text;
  target.classList.toggle('error', isError);
  show(target, Boolean(text));
}
function formatDate(value) { return new Date(value).toLocaleString('ru-RU', { dateStyle: 'medium', timeStyle: 'short' }); }
function toLocalInput(iso) {
  const date = new Date(iso);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}
function readLocalDate(id) {
  const value = $(id).value;
  const date = new Date(value);
  if (!value || Number.isNaN(date.getTime())) throw new Error('Укажите корректные дату и время');
  return date.toISOString();
}
function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = String(text);
  if (className) node.className = className;
  return node;
}
function action(text, className, callback) {
  const button = element('button', text, 'button ' + className);
  button.type = 'button';
  button.addEventListener('click', callback);
  return button;
}
async function request(path, options = {}) {
  if (!adminKey) throw new Error('Сначала введите административный ключ');
  const headers = { 'X-Admin-Key': adminKey };
  if (options.body !== undefined) headers['Content-Type'] = 'application/json';
  const response = await fetch(path, { ...options, headers: { ...headers, ...(options.headers || {}) }, cache: 'no-store' });
  let body;
  try { body = await response.json(); } catch { body = {}; }
  if (!response.ok) {
    const detail = body.detail;
    const detailText = Array.isArray(detail)
      ? detail.map(item => item.msg || 'Некорректное поле').join('; ')
      : (typeof detail === 'string' ? detail : 'Ошибка HTTP ' + response.status);
    throw new Error(detailText);
  }
  return body;
}
function logout() {
  adminKey = '';
  events = [];
  $('access-key').value = '';
  show($('login-view'), true);
  show($('dashboard'), false);
  show($('logout'), false);
  message('', false, $('login-error'));
}
function drawEvents() {
  const box = $('events-box');
  box.replaceChildren();
  $('stat-events').textContent = events.length;
  $('stat-open').textContent = events.filter(e => e.is_open && new Date(e.starts_at) > new Date()).length;
  $('stat-registrations').textContent = events.reduce((sum, e) => sum + e.registered, 0);
  if (!events.length) {
    box.append(element('p', 'Мероприятий пока нет. Создайте первое в форме слева.', 'empty'));
    return;
  }
  for (const e of events) {
    const card = element('article', undefined, 'event');
    const top = element('div', undefined, 'event-top');
    top.append(element('h3', e.title));
    const upcoming = new Date(e.starts_at) > new Date();
    top.append(element('span', e.is_open && upcoming ? 'Открыта запись' : 'Запись закрыта', 'badge ' + (e.is_open && upcoming ? 'open' : 'closed')));
    card.append(top);
    card.append(element('p', formatDate(e.starts_at) + ' · Участников: ' + e.registered + ' / ' + e.capacity, 'event-meta'));
    if (e.description) card.append(element('p', e.description, 'event-description'));
    const buttons = element('div', undefined, 'event-actions');
    buttons.append(action('Участники', 'outline', () => showAttendees(e)));
    buttons.append(action('Редактировать', 'outline', () => showEdit(e)));
    if (e.is_open) {
      buttons.append(action('Закрыть запись', 'danger', () => changeRegistration(e, false)));
    } else if (upcoming) {
      buttons.append(action('Открыть запись', 'outline', () => changeRegistration(e, true)));
    }
    card.append(buttons);
    box.append(card);
  }
}
async function refresh() {
  events = await request('/api/admin/events');
  drawEvents();
}
function showEdit(event) {
  $('edit-id').value = event.id;
  $('edit-name').value = event.title;
  $('edit-description').value = event.description;
  $('edit-starts').value = toLocalInput(event.starts_at);
  $('edit-capacity').value = event.capacity;
  $('edit-dialog').showModal();
}
async function changeRegistration(event, open) {
  const ask = open
    ? 'Открыть регистрацию на «' + event.title + '»?'
    : 'Закрыть регистрацию на «' + event.title + '»? Уже зарегистрированные участники сохранятся.';
  if (!window.confirm(ask)) return;
  try {
    await request('/api/admin/events/' + event.id, { method: 'PATCH', body: JSON.stringify({ is_open: open }) });
    await refresh();
    message(open ? 'Регистрация открыта.' : 'Регистрация закрыта.');
  } catch (error) { message(error.message, true); }
}
async function showAttendees(event) {
  $('attendees-title').textContent = 'Участники: ' + event.title;
  $('attendees-info').textContent = 'Всего регистраций: ' + event.registered;
  $('attendees-list').textContent = 'Загрузка…';
  $('attendees-dialog').showModal();
  try {
    const users = await request('/api/admin/events/' + event.id + '/registrations');
    const list = $('attendees-list');
    list.replaceChildren();
    if (!users.length) {
      list.append(element('p', 'Пока никто не зарегистрировался.', 'empty'));
      return;
    }
    const table = element('table', undefined, 'attendee-table');
    const thead = element('thead');
    const head = element('tr');
    for (const heading of ['ФИО', 'Email', 'Дата записи']) head.append(element('th', heading));
    thead.append(head);
    table.append(thead);
    const tbody = element('tbody');
    for (const user of users) {
      const tr = element('tr');
      tr.append(element('td', user.full_name), element('td', user.email), element('td', formatDate(user.created_at)));
      tbody.append(tr);
    }
    table.append(tbody);
    list.append(table);
  } catch (error) { $('attendees-list').textContent = 'Не удалось получить участников: ' + error.message; }
}

$('login-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const key = $('access-key').value.trim();
  if (!key) return;
  adminKey = key;
  $('login-submit').disabled = true;
  message('', false, $('login-error'));
  try {
    await refresh();
    $('access-key').value = '';
    show($('login-view'), false);
    show($('dashboard'), true);
    show($('logout'), true);
  } catch (error) {
    adminKey = '';
    message(error.message, true, $('login-error'));
  } finally { $('login-submit').disabled = false; }
});
$('show-key').addEventListener('click', () => {
  const input = $('access-key');
  input.type = input.type === 'password' ? 'text' : 'password';
  $('show-key').textContent = input.type === 'password' ? 'Показать' : 'Скрыть';
});
$('logout').addEventListener('click', logout);
$('refresh-events').addEventListener('click', async () => {
  try { await refresh(); message('Список обновлён.'); }
  catch (error) { message(error.message, true); }
});
$('create-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const button = $('create-submit');
  try {
    const payload = {
      title: $('create-title-input').value.trim(),
      description: $('create-description').value.trim(),
      starts_at: readLocalDate('create-starts'),
      capacity: Number($('create-capacity').value),
    };
    if (new Date(payload.starts_at) <= new Date()) throw new Error('Дата мероприятия должна быть в будущем');
    button.disabled = true;
    await request('/api/admin/events', { method: 'POST', body: JSON.stringify(payload) });
    $('create-form').reset();
    await refresh();
    message('Мероприятие успешно создано.');
  } catch (error) { message(error.message, true); }
  finally { button.disabled = false; }
});
$('edit-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  try {
    const payload = {
      title: $('edit-name').value.trim(),
      description: $('edit-description').value.trim(),
      starts_at: readLocalDate('edit-starts'),
      capacity: Number($('edit-capacity').value),
    };
    await request('/api/admin/events/' + $('edit-id').value, { method: 'PATCH', body: JSON.stringify(payload) });
    $('edit-dialog').close();
    await refresh();
    message('Изменения сохранены.');
  } catch (error) {
    window.alert('Не удалось сохранить: ' + error.message);
  }
});
for (const closeButton of document.querySelectorAll('[data-close]')) {
  closeButton.addEventListener('click', () => $(closeButton.dataset.close).close());
}
for (const modal of document.querySelectorAll('dialog')) {
  modal.addEventListener('click', (event) => { if (event.target === modal) modal.close(); });
}
