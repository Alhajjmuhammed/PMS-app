"""Finding a guest by phone, however the number was written: 0712 345 678 = +255712345678."""
import re

from django.db.models import F, Value
from django.db.models.functions import Replace

# A Tanzanian number without its 0 or +255; the same part decides for other countries
SAME_DIGITS = 9


def digits(text):
    return re.sub(r'\D', '', text or '')


def with_phone(guests, phone):
    """Those of ``guests`` with this phone number (none for a number too short to tell)."""
    wanted = digits(phone)[-SAME_DIGITS:]
    if len(wanted) < 7:
        return guests.none()
    plain = F('phone')
    for mark in ' -()+.':
        plain = Replace(plain, Value(mark), Value(''))
    return guests.annotate(phone_digits=plain).filter(phone_digits__endswith=wanted)
