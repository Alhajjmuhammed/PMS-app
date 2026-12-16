"""
The restaurant order behind a charge on a guest's bill, so that the reception can show it and
print it again (contract section 12).

A copy comes with the charge and is stored as the guest agreed to it. For a charge without one
(older ones, an older restaurant system) the restaurant is asked when somebody opens the order,
and the first good answer is stored.

Information only: every amount of the bill is in RoomCharge and its folio lines, never here. The
copy comes from outside: it is read field by field, cut to size, and left out when it is odd.

Currencies: everything in the copy, and RoomCharge.amount, is in the restaurant's currency; what is
on the bill (amount_posted, currency_posted) is in the hotel's, at the rate stored with the charge.
Nothing is converted here. A copy that names no currency, or another one than its charge, is left out.
"""
import logging
import unicodedata
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.core.business_date import property_tz
from apps.properties.places import NOT_FISCAL, word

from . import client
from .models import OrderCopy, RoomCharge
from .services import DISCONNECTED_DAYS, amount_text, trouble

logger = logging.getLogger(__name__)

MAX_ITEMS = 200
ASK_SECONDS = 5
CENT = Decimal('0.01')
TYPES = ('dine-in', 'delivery', 'pickup')
NOT_THERE = 'The restaurant system does not have this order any more, or is an older version.'
UNREADABLE = 'The restaurant system sent an answer that cannot be read.'
OTHER_CURRENCY = 'The restaurant uses another currency now, so its order cannot be shown with this charge.'
ENDED = 'The connection with this restaurant has ended.'


class Odd(ValueError):
    pass


def _text(value, length=120):
    """One line of plain text: no control, direction or broken characters."""
    if not isinstance(value, str):
        return ''
    kept = ''.join(' ' if c.isspace() else c for c in value[:length * 4]
                   if c.isspace() or unicodedata.category(c)[0] != 'C')
    return ' '.join(kept.split())[:length]


def _money(value):
    try:
        if not isinstance(value, str) or len(value) > 20:
            raise Odd
        amount = Decimal(value)
        if not amount.is_finite() or amount < 0 or amount >= Decimal('1e10') or amount != amount.quantize(CENT):
            raise Odd
    except InvalidOperation:
        raise Odd from None
    return amount.quantize(CENT)


def _count(value, lowest, highest):
    if not isinstance(value, int) or isinstance(value, bool) or not lowest <= value <= highest:
        raise Odd
    return value


def _time(value):
    try:
        at = parse_datetime(value) if isinstance(value, str) and len(value) < 50 else None
    except ValueError:
        at = None
    return at.isoformat() if at and timezone.is_aware(at) else ''


def clean(raw, charge):
    """The parts of the copy we know, checked against the charge and added up again; Odd when it does not fit."""
    if not isinstance(raw, dict) or not isinstance(raw.get('items'), list) or not raw['items']:
        raise Odd
    if _text(raw.get('number'), 60) != charge.order_number:
        raise Odd
    if raw.get('currency') != charge.currency:
        raise Odd
    items = []
    for row in raw['items'][:MAX_ITEMS]:
        if not isinstance(row, dict):
            raise Odd
        item = {'name': _text(row.get('name')) or '-', 'qty': _count(row.get('qty'), 1, 1_000_000),
                'price': _money(row.get('price')), 'amount': _money(row.get('amount'))}
        if abs(item['qty'] * item['price'] - item['amount']) > CENT:
            raise Odd
        items.append(item)
    more = _count(raw.get('more', 0), 0, 100_000) + max(0, len(raw['items']) - MAX_ITEMS)
    figures = {name: _money(raw.get(name, '0.00')) for name in (
        'subtotal', 'discount', 'service_charge', 'delivery_fee', 'tax', 'total')}
    part = raw.get('part') if isinstance(raw.get('part'), dict) else {}
    kind = part.get('kind')
    total, items_sum = figures['total'], sum(item['amount'] for item in items)
    if (abs(figures['subtotal'] - figures['discount'] + figures['service_charge'] + figures['delivery_fee']
            + figures['tax'] - total) > 2 * CENT
            or charge.amount > total + CENT
            or (not more and kind != 'items' and abs(items_sum - figures['subtotal']) > CENT)
            or items_sum > figures['subtotal'] + CENT):
        raise Odd
    if kind not in ('items', 'equal'):
        kind = 'whole' if charge.amount == total else 'amount'
    shown = {'kind': kind}
    if kind == 'equal':
        people = _count(part.get('people'), 2, 1000)
        shown.update(people=people, person=_count(part.get('person'), 1, people))
        if abs(charge.amount * people - total) > people * 5 * CENT:
            shown['kind'] = 'equal_rest'        # something was paid before: the shares are of what was left
    return {
        'currency': charge.currency, 'taken_at': _time(raw.get('taken_at')), 'later': raw.get('later') is True, 'changed': raw.get('changed') is True,
        'placed_at': _time(raw.get('placed_at')), 'type': raw['type'] if raw.get('type') in TYPES else '',
        'table': _text(raw.get('table'), 40), 'part': shown, 'more': more,
        'items': [{**item, 'price': amount_text(item['price']), 'amount': amount_text(item['amount'])} for item in items],
        **{name: amount_text(value) for name, value in figures.items()},
    }


def keep(charge, raw):
    """
    Store the copy that came with a charge (once; the first one stays). Called after the charge
    is on the bill; whatever is wrong with the copy, the charge and its answer stay as they are.
    """
    if raw is None:
        return None
    try:
        data = clean(raw, charge)
        with transaction.atomic():
            return OrderCopy.objects.get_or_create(charge=charge, defaults={'data': data})[0]
    except Odd:
        logger.warning('The copy of the order of room charge %s cannot be used', charge.pk)
    except Exception:
        logger.exception('The copy of the order of room charge %s was not stored', charge.pk)
    return None


def _ask(charge):
    """(copy or None, why there is none, is it worth trying again)"""
    link = charge.link
    ended = link.disconnected_at
    if not link.key or (ended and ended < timezone.now() - timedelta(days=DISCONNECTED_DAYS)):
        return None, ENDED, False
    try:
        answer = client.call(link, 'GET', f'charges/{charge.key}/order/', timeout=ASK_SECONDS)
    except client.LinkError as exc:
        return (None, NOT_THERE, False) if exc.status == 404 else (None, trouble(link, exc), True)
    raw = answer.get('order')
    if isinstance(raw, dict) and isinstance(raw.get('currency'), str) and raw['currency'] != charge.currency:
        return None, OTHER_CURRENCY, False
    copy = keep(charge, raw)
    return copy, '' if copy else UNREADABLE, False


def view(charge):
    """
    What the reception sees of the order. The amounts, the room and whether it was taken back are
    the hotel's own records; only ``copy`` (or the bare ``lines``) came from the restaurant.
    """
    copy, missing, again = OrderCopy.objects.filter(charge=charge).first(), '', False
    if copy is None:
        copy, missing, again = _ask(charge)
    tz = property_tz(charge.link.property)

    def local(at):
        return timezone.localtime(at, tz).isoformat() if at else None

    data = copy and dict(copy.data)
    if data:
        for name in ('taken_at', 'placed_at'):
            data[name] = local(parse_datetime(data[name])) if data[name] else None
        # A share by items: what the items do not explain (tax, fees, discount, rounding, earlier payments)
        data['rest'] = (amount_text(charge.amount - sum(Decimal(x['amount']) for x in data['items']))
                        if data['part']['kind'] == 'items' and not data['more'] else None)
    reversed_ = charge.state == RoomCharge.State.REVERSED
    return {
        'id': charge.pk, 'hotel': charge.link.property.name, 'restaurant': charge.outlet or charge.link.name,
        'order_number': charge.order_number, 'room': charge.room, 'guest': charge.guest, 'cashier': charge.cashier,
        'folio_id': charge.folio_id, 'folio_number': charge.folio.folio_number if charge.folio else '',
        'charged_at': local(charge.created_at),
        'amount': amount_text(charge.amount), 'currency': charge.currency, 'tax': amount_text(charge.tax),
        'amount_posted': amount_text(charge.amount_posted), 'currency_posted': charge.currency_posted,
        'rate_text': charge.rate_text,   # as stored with the charge, never today's rate
        'taken_back': {'at': local(charge.reversed_at), 'by': charge.reversed_by, 'reason': charge.reverse_reason}
        if reversed_ else None,
        'not_fiscal': word(charge.link.property.location, NOT_FISCAL),   # as on the bill: no EFD in Zanzibar
        'copy': data or None, 'missing': missing, 'again': again,
        'lines': [] if data else [
            {'name': _text(x.get('name')) or '-', 'qty': _text(x.get('qty'), 12), 'amount': _line_amount(x.get('amount'))}
            for x in charge.lines if isinstance(x, dict)],
    }


def _line_amount(value):
    try:
        return amount_text(_money(value))
    except Odd:
        return None
