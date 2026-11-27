import logging
import os
import smtplib
import time
from email.message import EmailMessage

import psycopg
from .db import connect

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
log = logging.getLogger('event-platform.worker')


def process_batch():
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute('''SELECT o.id, r.email, r.full_name, e.title
                FROM notification_outbox o
                JOIN registrations r ON r.id=o.registration_id
                JOIN events e ON e.id=r.event_id
                WHERE o.handled_at IS NULL
                ORDER BY o.id LIMIT 10 FOR UPDATE OF o SKIP LOCKED''')
            pending = cur.fetchall()
            for item in pending:
                try:
                    smtp_host = os.getenv('SMTP_HOST')
                    if smtp_host:
                        msg = EmailMessage()
                        msg['Subject'] = 'Регистрация подтверждена'
                        msg['From'] = os.getenv('SMTP_FROM', 'noreply@example.org')
                        msg['To'] = item['email']
                        msg.set_content(f"{item['full_name']}, регистрация на «{item['title']}» подтверждена.")
                        with smtplib.SMTP(smtp_host, int(os.getenv('SMTP_PORT','25')), timeout=10) as smtp:
                            smtp.send_message(msg)
                        mode = 'smtp'
                    else:
                        log.info('ДЕМО-РЕЖИМ: уведомление о событии %r для %s (письмо не отправлено)',
                                 item['title'], item['email'])
                        mode = 'demo-log'
                    cur.execute('''UPDATE notification_outbox SET handled_at=now(),
                                delivery_mode=%s, attempts=attempts+1 WHERE id=%s''',
                                (mode, item['id']))
                except Exception:
                    log.exception('Не удалось обработать уведомление %s', item['id'])
                    cur.execute('UPDATE notification_outbox SET attempts=attempts+1 WHERE id=%s', (item['id'],))
    return len(pending)


if __name__ == '__main__':
    while True:
        try:
            n = process_batch()
            time.sleep(3 if n else 10)
        except psycopg.OperationalError as exc:
            log.warning('БД временно недоступна: %s', exc)
            time.sleep(5)
