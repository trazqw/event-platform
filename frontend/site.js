'use strict';

const list = document.getElementById('list');

function formatDate(value) {
  return new Date(value).toLocaleString('ru-RU', { dateStyle: 'medium', timeStyle: 'short' });
}
function add(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function input(labelText, name, type, placeholder) {
  const label = add('label', labelText);
  const field = document.createElement('input');
  field.name = name;
  field.type = type;
  field.required = true;
  if (placeholder) field.placeholder = placeholder;
  if (name === 'full_name') { field.minLength = 2; field.maxLength = 200; }
  label.append(field);
  return label;
}
function registrationForm(event, meta) {
  const form = add('form', undefined, 'registration-form');
  form.append(add('h3', 'Регистрация'));
  const row = add('div', undefined, 'form-row');
  row.append(input('ФИО', 'full_name', 'text', 'Фамилия Имя Отчество'));
  row.append(input('Email', 'email', 'email', 'name@example.com'));
  form.append(row);
  const consent = add('label', undefined, 'consent');
  const check = document.createElement('input');
  check.type = 'checkbox'; check.name = 'consent'; check.required = true;
  consent.append(check, add('span', 'Согласен на обработку персональных данных для регистрации'));
  form.append(consent);
  const submit = add('button', 'Зарегистрироваться');
  submit.type = 'submit';
  form.append(submit);
  const message = add('p', '', 'message');
  message.setAttribute('role', 'status');
  form.append(message);
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const data = new FormData(form);
    submit.disabled = true;
    message.textContent = '';
    message.classList.remove('error');
    try {
      const response = await fetch('/api/events/' + event.id + '/registrations', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          full_name: data.get('full_name').trim(),
          email: data.get('email').trim(),
          consent: data.get('consent') === 'on'
        })
      });
      const result = await response.json();
      if (!response.ok) {
        const detail = result.detail;
        throw new Error(typeof detail === 'string' ? detail : 'Не удалось зарегистрироваться');
      }
      meta.textContent = formatDate(event.starts_at) + ' · Участников: ' + (event.registered + 1) + ' из ' + event.capacity;
      form.replaceWith(add('p', 'Вы зарегистрированы. Номер заявки: ' + result.id, 'message'));
    } catch (error) {
      message.textContent = error.message;
      message.classList.add('error');
      submit.disabled = false;
    }
  });
  return form;
}
async function load() {
  try {
    const response = await fetch('/api/events', { cache: 'no-store' });
    if (!response.ok) throw new Error('HTTP ' + response.status);
    const events = await response.json();
    list.replaceChildren();
    if (!events.length) {
      list.append(add('p', 'Пока нет доступных мероприятий.', 'muted'));
      return;
    }
    for (const event of events) {
      const card = add('article', undefined, 'card');
      card.append(add('h2', event.title));
      if (event.description) card.append(add('p', event.description, 'description'));
      const meta = add('p', formatDate(event.starts_at) + ' · Участников: ' + event.registered + ' из ' + event.capacity, 'meta');
      card.append(meta);
      if (event.is_open && new Date(event.starts_at) > new Date() && event.registered < event.capacity) {
        card.append(registrationForm(event, meta));
      } else {
        card.append(add('p', 'Регистрация закрыта', 'muted'));
      }
      list.append(card);
    }
  } catch (error) {
    list.replaceChildren(add('p', 'Не удалось загрузить список мероприятий: ' + error.message, 'message error'));
  }
}
load();
