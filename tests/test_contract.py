from datetime import datetime, timezone, timedelta
from pydantic import ValidationError
from app.main import EventIn, RegistrationIn


def test_event_validation():
    valid = EventIn(title='Научный семинар', starts_at=datetime.now(timezone.utc)+timedelta(days=1), capacity=50)
    assert valid.capacity == 50
    try:
        EventIn(title='A', starts_at=datetime.now(timezone.utc), capacity=0)
    except ValidationError:
        pass
    else:
        raise AssertionError('Validation must reject title and capacity')


def test_registration_email_validation():
    item = RegistrationIn(full_name='Иван Петров', email='participant@example.org', consent=True)
    assert '@' in str(item.email)
    try:
        RegistrationIn(full_name='Иван Петров', email='broken', consent=True)
    except ValidationError:
        pass
    else:
        raise AssertionError('Must reject invalid email')
