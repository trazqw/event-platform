from datetime import datetime, timezone, timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from app import main as backend


class FakeCursor:
    def __init__(self, *, capacity=20, registered=3, is_open=True, starts_at=None):
        self.capacity = capacity
        self.registered = registered
        self.is_open = is_open
        self.starts_at = starts_at or datetime.now(timezone.utc) + timedelta(days=4)
        self.commands = []
        self.rows = [
            {'starts_at': self.starts_at, 'capacity': capacity, 'is_open': is_open},
            {'n': registered},
        ]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, query, params=()):
        self.commands.append((query, params))

    def fetchone(self):
        return self.rows.pop(0)


class FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def cursor(self):
        return self._cursor


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setattr(backend, 'read_secret', lambda *args: 'test-secret')
    return 'test-secret'


def test_protected_event_listing_rejects_wrong_key(key):
    with pytest.raises(HTTPException) as error:
        backend.admin_list_events(x_admin_key='wrong')
    assert error.value.status_code == 403


def test_protected_event_listing_accepts_correct_key(key, monkeypatch):
    monkeypatch.setattr(backend, 'list_events', lambda: [{'title': 'Тест'}])
    assert backend.admin_list_events(x_admin_key=key) == [{'title': 'Тест'}]


def test_event_patch_validation():
    with pytest.raises(ValidationError):
        backend.EventPatch(capacity=0)
    with pytest.raises(ValidationError):
        backend.EventPatch(title='A')
    assert backend.EventPatch(description='Обновлено').model_fields_set == {'description'}


def test_patch_rejects_empty_and_null(key):
    event_id = uuid4()
    for payload in (backend.EventPatch(), backend.EventPatch(title=None)):
        with pytest.raises(HTTPException) as error:
            backend.update_event(event_id, payload, x_admin_key=key)
        assert error.value.status_code == 422


def test_patch_rejects_smaller_capacity(key, monkeypatch):
    cursor = FakeCursor(capacity=20, registered=8)
    monkeypatch.setattr(backend, 'connect', lambda: FakeConnection(cursor))
    with pytest.raises(HTTPException) as error:
        backend.update_event(uuid4(), backend.EventPatch(capacity=5), x_admin_key=key)
    assert error.value.status_code == 409
    assert len(cursor.commands) == 2


def test_patch_saves_changes(key, monkeypatch):
    cursor = FakeCursor(capacity=20, registered=3)
    monkeypatch.setattr(backend, 'connect', lambda: FakeConnection(cursor))
    event_id = uuid4()
    result = backend.update_event(event_id, backend.EventPatch(title='Новая лекция', capacity=30), x_admin_key=key)
    assert result == {'id': event_id, 'status': 'updated'}
    query, params = cursor.commands[-1]
    assert query == 'UPDATE events SET capacity=%s, title=%s WHERE id=%s'
    assert params == (30, 'Новая лекция', event_id)


def test_reopen_past_event_is_rejected(key, monkeypatch):
    cursor = FakeCursor(is_open=False, starts_at=datetime.now(timezone.utc) - timedelta(days=2))
    monkeypatch.setattr(backend, 'connect', lambda: FakeConnection(cursor))
    with pytest.raises(HTTPException) as error:
        backend.update_event(uuid4(), backend.EventPatch(is_open=True), x_admin_key=key)
    assert error.value.status_code == 422


def test_closed_event_can_be_edited_without_reopening(key, monkeypatch):
    cursor = FakeCursor(is_open=False, starts_at=datetime.now(timezone.utc) - timedelta(days=2))
    monkeypatch.setattr(backend, 'connect', lambda: FakeConnection(cursor))
    assert backend.update_event(uuid4(), backend.EventPatch(title='Архивное событие'), x_admin_key=key)['status'] == 'updated'
