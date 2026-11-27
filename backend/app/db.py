import os
from pathlib import Path
import psycopg
from psycopg.rows import dict_row


def read_secret(name: str, path_name: str, default: str = '') -> str:
    path = os.getenv(path_name)
    if path:
        return Path(path).read_text(encoding='utf-8').strip()
    return os.getenv(name, default)


def connect():
    return psycopg.connect(
        host=os.getenv('DB_HOST', 'db'),
        dbname=os.getenv('DB_NAME', 'events'),
        user=os.getenv('DB_USER', 'events'),
        password=read_secret('DB_PASSWORD', 'DB_PASSWORD_FILE'),
        connect_timeout=5,
        row_factory=dict_row,
    )


def init_schema():
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute('''
              CREATE TABLE IF NOT EXISTS events (
                id UUID PRIMARY KEY, title VARCHAR(200) NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                starts_at TIMESTAMPTZ NOT NULL,
                capacity INTEGER NOT NULL CHECK (capacity > 0),
                is_open BOOLEAN NOT NULL DEFAULT TRUE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now()
              )
            ''')
            cur.execute('''
              CREATE TABLE IF NOT EXISTS registrations (
                id UUID PRIMARY KEY,
                event_id UUID NOT NULL REFERENCES events(id) ON DELETE CASCADE,
                full_name VARCHAR(200) NOT NULL,
                email VARCHAR(320) NOT NULL,
                consent BOOLEAN NOT NULL CHECK (consent = TRUE),
                created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                UNIQUE (event_id, email)
              )
            ''')
            cur.execute('''
              CREATE TABLE IF NOT EXISTS notification_outbox (
                id BIGSERIAL PRIMARY KEY,
                registration_id UUID NOT NULL UNIQUE REFERENCES registrations(id) ON DELETE CASCADE,
                handled_at TIMESTAMPTZ,
                delivery_mode VARCHAR(20),
                attempts INTEGER NOT NULL DEFAULT 0
              )
            ''')
            cur.execute('CREATE INDEX IF NOT EXISTS ix_reg_event ON registrations(event_id)')
