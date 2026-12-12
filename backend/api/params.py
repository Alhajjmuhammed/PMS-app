"""
Parsing request parameters (Dec 2026): bad input is a 400, never a 500.

    from api.params import parse_date, parse_id, parse_decimal

    start = parse_date(request.query_params, 'start_date')          # date | None, 400 if malformed
    pk = parse_id(request.data.get('assigned_to'), 'assigned_to')   # int | None, 400 if not an id
    amount = parse_decimal(request.data.get('amount'), 'amount')    # Decimal, 400 if not a sane amount
"""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from rest_framework.exceptions import ValidationError

# Largest value a BigAutoField primary key can hold (PostgreSQL bigint).
MAX_ID = 2 ** 63 - 1

# Money columns are DecimalField(max_digits=12, decimal_places=2) at most: refuse anything
# that cannot be stored instead of letting the database raise.
MAX_AMOUNT = Decimal('9999999999.99')


def _fail(name, message):
    raise ValidationError({name: [message]} if name else {'detail': message})


def to_id(raw):
    """int primary key or None (not an id: missing, non-numeric, <= 0, out of range)."""
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        value = raw
    elif isinstance(raw, str) and raw.strip().isdigit():
        value = int(raw.strip())
    else:
        return None
    if value <= 0 or value > MAX_ID:
        return None
    return value


def parse_id(raw, name=None, required=False):
    """
    An object id from the request. None when empty (unless required); 400 when it is
    not a positive integer that fits in the database.
    """
    if raw in (None, ''):
        if required:
            _fail(name, 'This field is required.')
        return None
    value = to_id(raw)
    if value is None:
        _fail(name, 'A valid id is required.')
    return value


def to_date(raw):
    """date or None (empty or malformed)."""
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return date.fromisoformat(raw.strip()[:10])
    except ValueError:
        return None


def parse_date(source, name, default=None, required=False):
    """
    A YYYY-MM-DD date from source (query_params / data dict, or the raw value when
    source is not a mapping). Empty: default (400 when required); malformed: 400.
    """
    raw = source.get(name) if hasattr(source, 'get') else source
    if raw in (None, ''):
        if required:
            _fail(name, 'This field is required.')
        return default
    value = to_date(raw)
    if value is None:
        _fail(name, 'Use a valid date in the format YYYY-MM-DD.')
    return value


def parse_decimal(raw, name=None, required=True, minimum=None, maximum=MAX_AMOUNT, places=None):
    """A finite Decimal with at most `places` decimals within [minimum, maximum]; else 400."""
    if raw in (None, ''):
        if required:
            _fail(name, 'This field is required.')
        return None
    if isinstance(raw, bool) or not isinstance(raw, (str, int, float, Decimal)):
        _fail(name, 'A valid number is required.')
    try:
        value = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError):
        _fail(name, 'A valid number is required.')
    if not value.is_finite():
        _fail(name, 'A valid number is required.')
    if maximum is not None and abs(value) > maximum:
        _fail(name, f'The amount is too large (at most {maximum}).')
    if minimum is not None and value < minimum:
        _fail(name, f'The amount must be at least {minimum}.')
    if places is not None and value != value.quantize(Decimal(1).scaleb(-places)):
        _fail(name, f'Use at most {places} decimal places.')
    return value
