"""Small, framework-free helpers for cleaning and checking form input."""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

MAX_PESO = Decimal("1000000")


def clean(value):
    """Trim text and collapse repeated spaces."""
    return " ".join((value or "").split())


def to_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_date(value):
    """Return a date for YYYY-MM-DD text, or None when it is not a real date."""
    try:
        return datetime.strptime((value or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def age_on(birth, on_date):
    """Whole years between birth and on_date."""
    before_birthday = (on_date.month, on_date.day) < (birth.month, birth.day)
    return on_date.year - birth.year - int(before_birthday)


def parse_centavos(value):
    """Convert peso text such as '3,000.50' to integer centavos, or None if invalid."""
    try:
        amount = Decimal((value or "").replace(",", "").strip())
    except InvalidOperation:
        return None
    if not amount.is_finite() or amount <= 0 or amount > MAX_PESO:
        return None
    if amount.as_tuple().exponent < -2:      # more than two decimal places
        return None
    return int(amount * 100)


def today():
    return date.today()
