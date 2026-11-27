import logging
import os
import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from uuid import UUID, uuid4

import psycopg
import redis
from fastapi import FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from .db import connect, init_schema, read_secret

log = logging.getLogger('event-platform')


@asynccontextmanager
async def lifespan(app: FastAPI):
    for attempt in range(30):
        try:
            init_schema()
            break
        except psycopg.OperationalError:
            if attempt == 29:
                raise
            time.sleep(2)
    yield


app = FastAPI(title='Event Platform', version='1.0.0', lifespan=lifespan)


class EventIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(default='', max_length=5000)
    starts_at: datetime
    capacity: int = Field(ge=1, le=100000)


class EventPatch(BaseModel):
    """Only supplied fields are updated; null is not a valid new value."""
    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    starts_at: datetime | None = None
    capacity: int | None = Field(default=None, ge=1, le=100000)
    is_open: bool | None = None


class RegistrationIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    consent: bool


def admin_required(candidate: str | None):
    expected = read_secret('ADMIN_API_KEY', 'ADMIN_API_KEY_FILE')
    if not expected or not candidate or not secrets.compare_digest(expected, candidate):
        raise HTTPException(403, 'Недостаточно прав')


def rate_limit(client_address: str):
    try:
        client = redis.Redis.from_url(os.getenv('REDIS_URL', 'redis://redis:6379/0'), socket_timeout=0.5)
        key = 'reg-rate:' + client_address
        count = client.incr(key)
        if count == 1:
            client.expire(key, 60)
        if count > 20:
            raise HTTPException(429, 'Слишком много запросов; повторите позже')
    except redis.RedisError as error:
        log.warning('Redis недоступен, ограничение частоты временно отключено: %s', error)


@app.get('/api/health')
def health():
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute('SELECT 1')
    return {'status': 'ok'}


@app.get('/api/events')
def list_events():
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute('''SELECT e.id, e.title, e.description, e.starts_at, e.capacity,
                     e.is_open, count(r.id)::integer AS registered
                     FROM events e LEFT JOIN registrations r ON r.event_id=e.id
                     GROUP BY e.id ORDER BY e.starts_at''')
            return cur.fetchall()


@app.post('/api/admin/events', status_code=201)
def create_event(payload: EventIn, x_admin_key: str | None = Header(None)):
    admin_required(x_admin_key)
    if payload.starts_at.tzinfo is None or payload.starts_at <= datetime.now(timezone.utc):
        raise HTTPException(422, 'Дата события должна быть в будущем с часовым поясом')
    if len(payload.title.strip()) < 3:
        raise HTTPException(422, 'Название должно содержать не менее 3 символов')
    uid = uuid4()
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute('''INSERT INTO events(id,title,description,starts_at,capacity)
                 VALUES (%s,%s,%s,%s,%s)''',
                 (uid, payload.title.strip(), payload.description.strip(), payload.starts_at, payload.capacity))
    return {'id': uid, 'status': 'created'}


@app.post('/api/events/{event_id}/registrations', status_code=201)
def register(event_id: UUID, payload: RegistrationIn, request: Request):
    if not payload.consent:
        raise HTTPException(422, 'Для регистрации необходимо согласие на обработку данных')
    addr = request.client.host if request.client else 'unknown'
    addr = request.headers.get('x-real-ip', addr)
    rate_limit(addr)
    email = str(payload.email).strip().lower()
    uid = uuid4()
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute('SELECT capacity,is_open,starts_at FROM events WHERE id=%s FOR UPDATE', (event_id,))
            event = cur.fetchone()
            if event is None:
                raise HTTPException(404, 'Мероприятие не найдено')
            if not event['is_open'] or event['starts_at'] <= datetime.now(timezone.utc):
                raise HTTPException(409, 'Регистрация закрыта')
            cur.execute('SELECT count(*)::integer AS n FROM registrations WHERE event_id=%s', (event_id,))
            if cur.fetchone()['n'] >= event['capacity']:
                raise HTTPException(409, 'Свободных мест нет')
            try:
                cur.execute('''INSERT INTO registrations(id,event_id,full_name,email,consent)
                               VALUES (%s,%s,%s,%s,TRUE)''',
                            (uid, event_id, payload.full_name.strip(), email))
                cur.execute('INSERT INTO notification_outbox(registration_id) VALUES (%s)', (uid,))
            except psycopg.errors.UniqueViolation as error:
                raise HTTPException(409, 'Этот адрес уже зарегистрирован') from error
    return {'id': uid, 'event_id': event_id, 'status': 'confirmed'}


@app.get('/api/admin/events/{event_id}/registrations')
def list_registrations(event_id: UUID, x_admin_key: str | None = Header(None)):
    admin_required(x_admin_key)
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute('SELECT id,full_name,email,created_at FROM registrations WHERE event_id=%s ORDER BY created_at', (event_id,))
            return cur.fetchall()


@app.post('/api/admin/events/{event_id}/close')
def close_event(event_id: UUID, x_admin_key: str | None = Header(None)):
    admin_required(x_admin_key)
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute('UPDATE events SET is_open=FALSE WHERE id=%s RETURNING id', (event_id,))
            if cur.fetchone() is None:
                raise HTTPException(404, 'Мероприятие не найдено')
    return {'status': 'closed'}


@app.get('/api/admin/events')
def admin_list_events(x_admin_key: str | None = Header(None)):
    """Protected listing also serves as the dashboard's credential check."""
    admin_required(x_admin_key)
    return list_events()


@app.patch('/api/admin/events/{event_id}')
def update_event(event_id: UUID, payload: EventPatch, x_admin_key: str | None = Header(None)):
    """Update event details or registration status without discarding attendees."""
    admin_required(x_admin_key)
    supplied = payload.model_fields_set
    if not supplied:
        raise HTTPException(422, 'Укажите хотя бы одно изменяемое поле')
    if any(getattr(payload, name) is None for name in supplied):
        raise HTTPException(422, 'Значение поля не может быть null')

    changes = {name: getattr(payload, name) for name in supplied}
    if 'title' in changes:
        changes['title'] = changes['title'].strip()
        if len(changes['title']) < 3:
            raise HTTPException(422, 'Название должно содержать не менее 3 символов')
    if 'description' in changes:
        changes['description'] = changes['description'].strip()
    if 'starts_at' in changes and changes['starts_at'].tzinfo is None:
        raise HTTPException(422, 'Укажите дату с часовым поясом')

    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute('SELECT starts_at,capacity,is_open FROM events WHERE id=%s FOR UPDATE', (event_id,))
            previous = cur.fetchone()
            if previous is None:
                raise HTTPException(404, 'Мероприятие не найдено')
            cur.execute('SELECT count(*)::integer AS n FROM registrations WHERE event_id=%s', (event_id,))
            registered = cur.fetchone()['n']
            capacity = changes.get('capacity', previous['capacity'])
            starts_at = changes.get('starts_at', previous['starts_at'])
            is_open = changes.get('is_open', previous['is_open'])
            if capacity < registered:
                raise HTTPException(409, f'Нельзя установить лимит ниже числа регистраций: {registered}')
            if ('is_open' in changes and is_open) and starts_at <= datetime.now(timezone.utc):
                raise HTTPException(422, 'Для открытия регистрации требуется будущая дата мероприятия')
            if 'starts_at' in changes and starts_at <= datetime.now(timezone.utc):
                raise HTTPException(422, 'Новая дата мероприятия должна быть в будущем')
            names = sorted(changes)
            query = 'UPDATE events SET ' + ', '.join(f'{name}=%s' for name in names) + ' WHERE id=%s'
            cur.execute(query, tuple(changes[name] for name in names) + (event_id,))
    return {'id': event_id, 'status': 'updated'}
