"""
The rules of "charge to room": who may be charged, posting and taking back a charge, the
connection itself, and what the hotel's staff see.

Rows are locked in the order used everywhere: reservation, then folio (no_key: rows that point
to them may still be added). A charge and its
reversal only change while the folio is locked, and (link, key) is unique in the database,
so the same charge sent twice at the same moment is posted once.
"""
import base64
import json
import logging
import re
import secrets
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import IntegrityError, close_old_connections, connection, transaction
from django.db.models import Sum
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.billing.exchange import convert, current_rate
from apps.billing.models import RESTAURANT_CATEGORY, ChargeCode, Folio, FolioCharge, Invoice
from apps.billing.payments import _after_change, lock_folio
from apps.billing.reporting import day_bounds
from apps.billing.services import MAX_BILL
from apps.core.background import after_commit, run_later
from apps.core.business_date import property_today, property_tz
from apps.core.money import property_currency
from apps.frontdesk.models import CheckIn
from apps.properties.models import Property
from apps.reservations.models import Reservation, ReservationRoom

from . import client
from .models import LinkedStay, LinkSettings, PosLink, RoomCharge, StaySettings, new_key

logger = logging.getLogger(__name__)

ZERO = Decimal('0')
CODE_PREFIX = 'EFPMS1.'
CODE_HOURS = 24
OLD_KEY_HOURS = 24
DISCONNECTED_DAYS = 90
CHARGE_CODE = 'POS-REST'
TAX_NOTE = 'Tax included, charged by the restaurant.'
PAGE_SIZE = 500
KEY_PATTERN = re.compile(r'^[A-Za-z0-9_-]{8,64}$')
NO_ANSWER = 'Could not check the restaurant. Ask them before the guest leaves.'


class LinkRefused(Exception):
    """``code`` is for programs, the text for the person at the till or the desk."""

    def __init__(self, message, code, status=409, **extra):
        super().__init__(message)
        self.code = code
        self.status = status
        self.extra = extra

    def body(self):
        return {'error': str(self), 'code': self.code, **self.extra}


def amount_text(value):
    return None if value is None else f'{value:.2f}'


def short_name(guest):
    """'Asha M.': enough to recognise the guest at the table, no more."""
    last = (guest.last_name or '').strip()
    return ' '.join(x for x in ((guest.first_name or '').strip(), f'{last[0].upper()}.' if last else '') if x)


# ── is it on ─────────────────────────────────────────────────────────────────

def settings_of(prop):
    """The hotel's settings (not saved when it has none: everything off)."""
    return LinkSettings.objects.filter(property=prop).first() or LinkSettings(property=prop)


def feature_on(prop):
    """The hotel has the plan and has had a restaurant connected: staff see its pages."""
    return (prop is not None and prop.plan == Property.Plan.ALL_IN_ONE
            and PosLink.objects.filter(property=prop, connected_at__isnull=False).exists())


def why_off(link):
    """Why no new charges are accepted from this POS, in one word ('' = they are). The POS shows its own text."""
    from api.perms import module_on
    prop = link.property
    if not link.is_connected:
        return 'disconnected'
    if not prop.is_active:
        return 'inactive'
    if prop.plan != Property.Plan.ALL_IN_ONE:
        return 'plan'
    if not module_on(prop, 'billing'):
        return 'billing'
    return '' if settings_of(prop).enabled else 'switch'


def hotel_off(prop):
    """Why the hotel takes no charges although its own switch is on; '' = nothing in the way."""
    from api.perms import module_on
    return 'inactive' if not prop.is_active else '' if module_on(prop, 'billing') else 'billing'


def _require_on(link):
    why = why_off(link)
    if why:
        raise LinkRefused('The hotel does not accept charges to rooms now. Ask the hotel reception.', 'LINK_OFF', why=why)


# ── the stay ─────────────────────────────────────────────────────────────────

def stay_rooms(check_in):
    """
    Every room of the stay now: the check-in's own room first. A booking with several rooms
    has one check-in and one bill; its other rooms are named on the booking.
    """
    left = set(check_in.room_moves.values_list('from_room_id', flat=True))
    others = ReservationRoom.objects.filter(
        reservation_id=check_in.reservation_id, room__isnull=False,
    ).exclude(room_id__in=left | {check_in.room_id}).select_related('room').order_by('id')
    return [check_in.room] + [line.room for line in others]


def _same_room(a, b):
    return str(a).strip().casefold() == str(b).strip().casefold()


def _in_house(prop):
    return CheckIn.objects.filter(
        reservation__hotel=prop, reservation__status=Reservation.Status.CHECKED_IN, check_out__isnull=True,
    ).select_related('room', 'guest', 'reservation')


def charged(check_in):
    """
    What the restaurants have on the bill of this stay, without what was taken back. In the
    hotel's currency of now, like the limit it is compared with.
    """
    return RoomCharge.objects.filter(
        check_in=check_in, state=RoomCharge.State.POSTED,
        currency_posted=property_currency(check_in.reservation.hotel)).aggregate(
        total=Sum('amount_posted'))['total'] or ZERO


def limit_of(check_in, own=None, hotel=None):
    own = own or StaySettings.objects.filter(check_in=check_in).first()
    if own and own.limit is not None:
        return own.limit
    return (hotel or settings_of(check_in.reservation.hotel)).stay_limit


def limit_left(check_in):
    """None: no limit."""
    limit = limit_of(check_in)
    return None if limit is None else max(limit - charged(check_in), ZERO)


def _why_not(check_in, folio):
    """(text, code) why this guest cannot be charged at all, or None."""
    own = StaySettings.objects.filter(check_in=check_in).first()
    if own and own.no_charges:
        return 'Nothing may be charged to this room. Ask the hotel reception.', 'NOT_ALLOWED'
    if folio is not None and folio.status != Folio.Status.OPEN:
        return "The guest's hotel bill is closed. Ask the hotel reception.", 'FOLIO_CLOSED'
    return None


def find_rooms(link, q):
    """The answer to rooms/: only the room with exactly this number."""
    _require_on(link)
    number = (q or '').replace('\x00', '').strip()
    if not number or len(number) > 20:
        return {'stays': [], 'reason': 'Enter the room number.'}
    prop = link.property
    found = _in_house(prop).filter(room__room_number__iexact=number).first()
    if found is None:
        for line in ReservationRoom.objects.filter(
                reservation__hotel=prop, reservation__status=Reservation.Status.CHECKED_IN,
                room__room_number__iexact=number).order_by('id'):
            check_in = _in_house(prop).filter(reservation_id=line.reservation_id).first()
            if check_in and any(room.pk == line.room_id for room in stay_rooms(check_in)):
                found = check_in
                break
    if found is None:
        return {'stays': [], 'reason': f'No guest is checked in to room {number}.'}
    room = next(r.room_number for r in stay_rooms(found) if _same_room(r.room_number, number))
    stay, _made = LinkedStay.objects.get_or_create(link=link, check_in=found)
    why = _why_not(found, Folio.objects.filter(reservation_id=found.reservation_id).first())
    left = limit_left(found)
    if why is None and left is not None and left <= 0:
        why = ('The guest has reached the limit for charges to the room.', 'OVER_LIMIT')
    return {'stays': [{
        'stay': stay.token, 'room': room, 'guest': short_name(found.guest),
        'check_out': found.reservation.check_out_date.isoformat(),
        'allowed': why is None, 'reason': why[0] if why else None,
        'limit_left': amount_text(left), 'currency': property_currency(prop),
    }]}


# ── a charge ─────────────────────────────────────────────────────────────────

def _bad(message, field):
    return LinkRefused(message, 'INVALID', 400, field=field)


def _money(data, name, *, positive=False, required=True):
    raw = data.get(name)
    if raw is None and not required:
        return ZERO
    try:
        if not isinstance(raw, str):
            raise ValueError
        value = Decimal(raw)
        if not value.is_finite() or value != value.quantize(Decimal('0.01')) or abs(value) >= Decimal('1e10'):
            raise ValueError
    except (ValueError, InvalidOperation):
        raise _bad(f'"{name}" must be an amount with two decimals, as text.', name) from None
    if value < 0 or (positive and value == 0):
        raise _bad(f'"{name}" must be more than zero.', name)
    return value


def _text(data, name, length, required=False):
    raw = data.get(name)
    if raw is None:
        raw = ''
    if isinstance(raw, int) and not isinstance(raw, bool):
        raw = str(raw)
    if not isinstance(raw, str) or '\x00' in raw or (required and not raw.strip()):
        raise _bad(f'"{name}" is missing or is not text.', name)
    return ' '.join(raw.split())[:length]


_NOT_STORED = ('stay', 'room', 'expect_posted', 'expect_currency')


def read_charge(data):
    """The body of charges/, checked."""
    if not isinstance(data, dict):
        raise _bad('The charge must be a JSON object.', 'body')
    lines = data.get('lines') or []
    if not isinstance(lines, list) or len(lines) > 100 or not all(isinstance(x, dict) for x in lines):
        raise _bad('"lines" must be a list of at most 100 items.', 'lines')
    sold_at = None
    if data.get('at'):
        try:
            sold_at = parse_datetime(data['at']) if isinstance(data['at'], str) else None
        except ValueError:
            sold_at = None
        if sold_at is None or timezone.is_naive(sold_at):
            raise _bad('"at" must be a time with its offset.', 'at')
    return {
        'key': _text(data, 'key', 64, required=True),
        'stay': _text(data, 'stay', 60, required=True), 'room': _text(data, 'room', 20, required=True),
        'amount': _money(data, 'amount', positive=True), 'net': _money(data, 'net', required=False),
        'tax': _money(data, 'tax', required=False),
        'currency': _text(data, 'currency', 3, required=True).upper(),
        'order_number': _text(data, 'order_number', 60, required=True), 'order_ref': _text(data, 'order_ref', 100),
        'description': _text(data, 'description', 200), 'outlet': _text(data, 'outlet', 100),
        'cashier': _text(data, 'cashier', 100), 'sold_at': sold_at,
        'lines': [{k: str(x.get(k, ''))[:120] for k in ('name', 'qty', 'amount')} for x in lines],
        # what the cashier was shown: the amount on the hotel's bill (missing from an older POS)
        'expect_posted': None if data.get('expect_posted') is None else _money(data, 'expect_posted'),
        'expect_currency': _text(data, 'expect_currency', 3).upper(),
    }


def _compared(data):
    """What makes it the same charge when its key comes again (the room may have changed)."""
    return {**{k: data[k] for k in ('stay', 'currency', 'order_number', 'order_ref')},
            **{k: amount_text(data[k]) for k in ('amount', 'net', 'tax')}}


def answer_of(charge):
    if charge.state == RoomCharge.State.REVERSED:
        return {**charge.answer, 'reversed': True}
    return charge.answer


def _known(link, key, data=None):
    """The charge with this key, or None. Refuses a burned key and a key used for another charge."""
    found = RoomCharge.objects.filter(link=link, key=key).first()
    if found is None:
        return None
    if found.state == RoomCharge.State.BURNED:
        raise LinkRefused('This charge was cancelled before it reached the hotel. Start a new one.', 'REVERSED')
    if data is not None and found.sent != _compared(data):
        raise LinkRefused('This key was already used for another charge.', 'KEY_REUSED')
    return found


def _charge_code():
    """Inactive, so that nobody can pick it, and left out of the lists (it is nobody's revenue)."""
    return ChargeCode.objects.get_or_create(code=CHARGE_CODE, defaults={
        'name': 'Restaurant', 'category': RESTAURANT_CATEGORY, 'is_taxable': False, 'is_active': False})[0]


def _in_hotel_currency(link, amount, currency, order_ref=''):
    """
    (amount on the bill, ExchangeRate or None). Parts of one order at one rate are rounded
    together: what they add up to is the whole order converted once, however it is split.
    """
    prop = link.property
    own = property_currency(prop)
    if currency == own:
        return amount, None
    rate = current_rate(prop)
    if rate is None or rate.second_currency != currency:
        raise LinkRefused(f'The hotel does not take {currency}. Its currency is {own}.', 'CURRENCY')
    before = RoomCharge.objects.filter(
        link=link, order_ref=order_ref, state=RoomCharge.State.POSTED, currency=currency, currency_posted=own,
        rate_text=str(rate)).aggregate(sent=Sum('amount'), posted=Sum('amount_posted')) if order_ref else {}
    whole = convert(amount + (before.get('sent') or ZERO), rate.rate, rate.unit_currency, own)
    return max(whole - (before.get('posted') or ZERO), ZERO), rate


def quote(link, currency, amounts, order_ref=''):
    """
    What ``amounts`` of the restaurant would be on a bill now, for the people who have to say
    yes to it: the owner when connecting, the cashier before a charge in another currency.
    """
    if not 1 <= len(amounts) <= 10:
        raise _bad('"amount" must be given 1 to 10 times.', 'amount')
    amounts = [_money({'amount': a}, 'amount', positive=True) for a in amounts]
    currency = _text({'currency': currency}, 'currency', 3, required=True).upper()
    order_ref = _text({'order_ref': order_ref}, 'order_ref', 100)
    rows = [(a, *_in_hotel_currency(link, a, currency, order_ref)) for a in amounts]
    rate, own = rows[0][2], property_currency(link.property)
    return {
        'currency': currency, 'currency_posted': own,
        'quotes': [{'amount': amount_text(a), 'amount_posted': amount_text(posted)} for a, posted, _rate in rows],
        'rate': _plain(rate.rate) if rate else None, 'rate_text': str(rate) if rate else None,
        'rate_at': timezone.localtime(rate.created_at, property_tz(link.property)).isoformat() if rate else None,
    }


def _as_shown(data, amount, own, rate):
    """Refuse to put another amount on the bill than the one the cashier and the guest saw."""
    if data['expect_posted'] is None:
        if rate is not None:   # an older restaurant system: nobody there has seen the hotel's amount
            raise LinkRefused(
                f"The restaurant system must be updated before it can charge {data['currency']} to a hotel that "
                f'uses {own}.', 'CURRENCY')
        return
    if (data['expect_posted'], data['expect_currency']) != (amount, own):
        raise LinkRefused(
            'The amount on the hotel bill has changed. Check the new amount and charge again.', 'AMOUNT_CHANGED',
            amount_posted=amount_text(amount), currency_posted=own, rate_text=str(rate) if rate else None)


def post_charge(link, key, data):
    """
    Put a charge of the restaurant on the guest's bill. Returns (RoomCharge, created).
    The key is looked up before anything else: a charge that is on the bill gets the same
    answer, whatever happened to the guest, the limit or the connection since.
    """
    if not KEY_PATTERN.match(key or ''):
        raise _bad('The Idempotency-Key header is missing or not usable.', 'Idempotency-Key')
    if data.pop('key') != key:   # only the body is signed: without this a copied call could be posted again
        raise _bad('"key" in the body must be the same as the Idempotency-Key header.', 'key')
    found = _known(link, key, data)
    if found:
        return found, False
    try:
        with transaction.atomic():
            return _post_charge(link, key, data)
    except IntegrityError:   # the same key at the same moment: that one is stored now
        found = _known(link, key, data)
        if found is None:
            raise
        return found, False


def _post_charge(link, key, data):
    from apps.frontdesk.services import _open_folio

    _require_on(link)
    stay = LinkedStay.objects.filter(link=link, token=data['stay']).select_related('check_in').first()
    reservation = stay and Reservation.objects.select_for_update(no_key=True).filter(pk=stay.check_in.reservation_id).first()
    if not reservation:
        raise LinkRefused('This guest is not staying in the hotel.', 'NOT_IN_HOUSE')
    # Behind the lock: the same charge may have arrived while we waited.
    found = _known(link, key, data)
    if found:
        return found, False
    check_in = _in_house(link.property).filter(pk=stay.check_in_id).first()
    if check_in is None:
        raise LinkRefused('The guest has left the hotel.', 'NOT_IN_HOUSE')
    rooms = [r.room_number for r in stay_rooms(check_in)]
    room = next((r for r in rooms if _same_room(r, data['room'])), None)
    if room is None:
        raise LinkRefused(f'The guest has moved to room {rooms[0]}.', 'ROOM_CHANGED', room_now=rooms[0])

    folio = _open_folio(reservation)
    if folio is None:
        raise LinkRefused('The hotel does not accept charges to rooms now. Ask the hotel reception.', 'LINK_OFF')
    lock_folio(folio)
    why = _why_not(check_in, folio)
    if why:
        raise LinkRefused(*why)
    own = property_currency(link.property)
    amount, rate = _in_hotel_currency(link, data['amount'], data['currency'], data['order_ref'])
    if amount <= 0:
        raise LinkRefused("This amount is too small for the hotel's currency.", 'CURRENCY', too_small=True)
    if amount >= Decimal('1e8') or folio.total_charges + folio.total_taxes + amount > MAX_BILL:
        raise _bad('This amount is too large.', 'amount')
    _as_shown(data, amount, own, rate)
    left = limit_left(check_in)
    if left is not None and amount > left:
        raise LinkRefused('This is more than the guest may still charge to the room.', 'OVER_LIMIT',
                          limit_left=amount_text(left))

    outlet = data['outlet'] or link.name
    charge = RoomCharge.objects.create(   # first, so that a second one with this key stops here
        link=link, key=key, sent=_compared(data), check_in=check_in, folio=folio, room=room,
        guest=short_name(check_in.guest), amount_posted=amount, currency_posted=own,
        rate=rate.rate if rate else None, rate_text=str(rate) if rate else '',
        **{**{k: v for k, v in data.items() if k not in _NOT_STORED}, 'outlet': outlet})
    place = f' ({outlet})' if outlet else ''
    line = FolioCharge(
        folio=folio, charge_code=_charge_code(), description=f"Restaurant{place}, order {data['order_number']}"[:200],
        quantity=1, unit_price=amount, tax_amount=ZERO, reference=data['order_number'],
        charge_date=property_today(link.property))
    line.save(keep_tax_amount=True)
    charge.folio_charge = line
    charge.answer = {
        'charge': str(line.pk), 'folio': folio.folio_number, 'room': room, 'guest': charge.guest,
        'amount_posted': amount_text(amount), 'currency_posted': charge.currency_posted,
        'rate': _plain(rate.rate) if rate else None,
        **({'rate_text': str(rate)} if rate else {}),
    }
    charge.save(update_fields=['folio_charge', 'answer'])
    folio.refresh_from_db()
    _after_change(folio, None)
    if link.currency != data['currency']:
        PosLink.objects.filter(pk=link.pk).update(currency=data['currency'])
    return charge, True


def _plain(value):
    text = f'{value:f}'
    return text.rstrip('0').rstrip('.') if '.' in text else text


def get_charge(link, key):
    found = RoomCharge.objects.filter(link=link, key=key).exclude(
        state=RoomCharge.State.BURNED).first() if KEY_PATTERN.match(key or '') else None
    if found is None:
        raise _not_received()
    return found


def _not_received():
    return LinkRefused('The hotel never received this charge.', 'NOT_RECEIVED', 404)


def reverse_charge(link, key, *, reason='', by=''):
    """
    Take a charge back: a second line with the opposite amount, the first one stays. Once;
    again gives the same answer. A key that never arrived is used up, so that a late copy of
    the charge is refused.
    """
    if not KEY_PATTERN.match(key or ''):
        raise _bad('This key is not usable.', 'key')
    found = RoomCharge.objects.filter(link=link, key=key).first()
    if found is None:
        try:
            with transaction.atomic():   # waits for a charge with this key that is being posted
                RoomCharge.objects.create(link=link, key=key, state=RoomCharge.State.BURNED,
                                          reversed_at=timezone.now(), reversed_by=by, reverse_reason=reason)
        except IntegrityError:
            found = RoomCharge.objects.get(link=link, key=key)
    if found is None or found.state == RoomCharge.State.BURNED:
        raise _not_received()
    with transaction.atomic():
        folio = found.folio and lock_folio(found.folio)
        found = RoomCharge.objects.select_for_update(of=('self',), no_key=True).select_related('folio_charge').get(pk=found.pk)
        if found.state == RoomCharge.State.REVERSED:
            return found
        line = found.folio_charge
        if folio is None or line is None or folio.status != Folio.Status.OPEN:
            raise LinkRefused("The guest's hotel bill is closed. Refund at the hotel reception.", 'FOLIO_CLOSED')
        whole = folio.total_charges + folio.total_taxes
        back = FolioCharge(
            folio=folio, charge_code=line.charge_code, description=f'Taken back: {line.description}'[:200],
            quantity=1, unit_price=-line.amount, tax_amount=ZERO, reference=line.reference,
            charge_date=property_today(link.property))
        back.save(keep_tax_amount=True)
        _follow_invoice(folio, line, whole)
        found.state = RoomCharge.State.REVERSED
        found.reversal = back
        found.reversed_at = timezone.now()
        found.reversed_by = by
        found.reverse_reason = reason
        found.save(update_fields=['state', 'reversal', 'reversed_at', 'reversed_by', 'reverse_reason'])
        folio.refresh_from_db()
        _after_change(folio, None)
    return found


def _follow_invoice(folio, line, whole):
    """The latest invoice goes down too when this line is in its total."""
    invoice = Invoice.objects.filter(folio=folio).exclude(status=Invoice.Status.CANCELLED).order_by(
        '-created_at', '-id').first()
    if invoice and (invoice.total == whole or invoice.created_at >= line.posted_at):
        invoice.subtotal = max(invoice.subtotal - line.amount, ZERO)
        invoice.total = invoice.subtotal + invoice.tax_amount
        invoice.save(update_fields=['subtotal', 'total'])


def charges_between(prop, start, end):
    """What was put on bills between two days of the hotel (both included)."""
    first, after = day_bounds(prop, start, end)
    return RoomCharge.objects.filter(
        link__property=prop, created_at__gte=first, created_at__lt=after,
    ).exclude(state=RoomCharge.State.BURNED)


def charge_row(charge, tz):
    return {
        'key': charge.key, 'charge': charge.answer.get('charge', ''), 'order_number': charge.order_number,
        'room': charge.room, 'guest': charge.guest, 'amount': amount_text(charge.amount), 'currency': charge.currency,
        'amount_posted': amount_text(charge.amount_posted), 'currency_posted': charge.currency_posted,
        'rate': _plain(charge.rate) if charge.rate else None, 'rate_text': charge.rate_text,
        'reversed': charge.state == RoomCharge.State.REVERSED,
        'reversed_at': timezone.localtime(charge.reversed_at, tz).isoformat() if charge.reversed_at else None,
        'at': timezone.localtime(charge.created_at, tz).isoformat(),
    }


def charges_page(link, start, end, page):
    rows = list(charges_between(link.property, start, end).filter(link=link).order_by(
        'created_at', 'id')[(page - 1) * PAGE_SIZE:page * PAGE_SIZE + 1])
    tz = property_tz(link.property)
    return {'charges': [charge_row(c, tz) for c in rows[:PAGE_SIZE]],
            'next_page': page + 1 if len(rows) > PAGE_SIZE else None}


# ── connecting ───────────────────────────────────────────────────────────────

def public_base():
    """Where restaurants call this server, or LinkRefused when the server does not know."""
    address = (getattr(settings, 'EASYFIX_LINK_PUBLIC_URL', '') or '').strip().rstrip('/')
    try:
        return client.clean_base_url(f'{address}/api/v1/pos-link/')
    except ValueError:
        raise LinkRefused("This server's own https address is not set (EASYFIX_LINK_PUBLIC_URL).",
                          'NO_PUBLIC_URL') from None


def make_code(prop, user, link=None):
    """
    The one-time code a restaurant pastes to connect, for a new connection or a new key for
    ``link``. The old key stays in use until the code is used.
    """
    address = public_base()
    if prop.plan != Property.Plan.ALL_IN_ONE:
        raise LinkRefused('Choose the plan "All in one" first.', 'PLAN')
    link = link or PosLink(property=prop, created_by=user)
    link.pending_key = new_key()
    link.pending_until = timezone.now() + timedelta(hours=CODE_HOURS)
    link.save()
    inside = json.dumps({'u': address, 'l': link.link_id, 'k': link.pending_key}, separators=(',', ':'))
    return link, CODE_PREFIX + base64.urlsafe_b64encode(inside.encode()).decode()


def connect(link_pk, key, data):
    """
    The POS used the code ``key`` came from. The same POS may repeat it while the code is
    valid (the answer may have been lost). None: not with this key (any more).
    """
    if not isinstance(data, dict):
        raise _bad('The body must be a JSON object.', 'body')
    try:
        base_url = client.clean_base_url(data.get('base_url'))
    except ValueError as exc:
        raise _bad(str(exc), 'base_url') from None
    name = _text(data, 'name', 120, required=True)
    currency = _text(data, 'currency', 3, required=True).upper()
    with transaction.atomic():
        link = PosLink.objects.select_for_update(of=('self',), no_key=True).select_related('property').get(pk=link_pk)
        now = timezone.now()
        fresh = bool(link.pending_key) and secrets.compare_digest(link.pending_key, key) and link.pending_until > now
        if not fresh:
            repeat = (link.is_connected and secrets.compare_digest(link.key, key) and link.repeat_until
                      and link.repeat_until > now and link.base_url == base_url)
            if not repeat:
                return None, False
        prop = link.property
        if prop.plan != Property.Plan.ALL_IN_ONE or not prop.is_active:
            raise LinkRefused('The hotel cannot be connected to a restaurant now.', 'LINK_OFF')
        own, rate = property_currency(prop), current_rate(prop)
        second = rate.second_currency if rate else None
        if currency not in (own, second):
            raise LinkRefused(
                f'The restaurant uses {currency}, the hotel {own}. Both must use the same currency, or the hotel must '
                f'have an exchange rate for {currency}.', 'CURRENCY', 422, currency=own, second_currency=second)
        if fresh:
            if link.key:
                link.old_key, link.old_key_until = link.key, now + timedelta(hours=OLD_KEY_HOURS)
            link.key, link.repeat_until = link.pending_key, link.pending_until
            link.pending_key, link.pending_until = '', None
            link.connected_at, link.disconnected_at = now, None
            # the POS asks by itself right after connecting; the timer only when it did not
            link.told_state, link.tell_at, link.tell_tries = '', now + timedelta(minutes=2), 0
        link.base_url, link.name, link.currency = base_url, name, currency
        link.timezone = _text(data, 'timezone', 50)
        link.last_call_at = now
        link.save()
    return {'ok': True, 'property_name': prop.name, 'currency': own, 'second_currency': second}, fresh


def _side(link):
    """(our side as the POS is told it, the same in one short text to compare with what it knows)."""
    rate, why = current_rate(link.property), why_off(link)
    own, second = property_currency(link.property), rate.second_currency if rate else None
    side = {'enabled': not why, **({'why': why} if why else {}), 'currency': own, 'second_currency': second}
    return side, why if why == 'disconnected' else f"{why or 'on'} {own}/{second or ''}"


def ping_answer(link):
    side, state = _side(link)
    PosLink.objects.filter(pk=link.pk).update(told_state=state, tell_at=None, tell_tries=0)
    return {'ok': True, 'name': link.property.name, **side}


# ── telling the POS that our side was switched on or off, or has another currency ──

def tell_changes(prop):
    """
    Something about the hotel was saved: the restaurants that know another state are told as soon
    as it is stored. Without it the tills go on offering (or hiding) the room for minutes.
    """
    for link in PosLink.objects.filter(property=prop, connected_at__isnull=False).only('pk'):
        after_commit(lambda pk=link.pk: _tell_soon(pk))


def _tell_soon(pk):
    link = PosLink.objects.select_related('property').get(pk=pk)
    if link.told_state == _side(link)[1] or (link.disconnected_at and not link.told_state):
        return
    PosLink.objects.filter(pk=pk).update(tell_at=timezone.now() + timedelta(minutes=2), tell_tries=0)   # the timer's turn
    if not run_later('apps.poslink.tasks.tell_state', pk):
        threading.Thread(target=_tell_in_thread, args=(pk,), daemon=True).start()   # no worker on this server


def _tell_in_thread(pk):
    close_old_connections()
    try:
        tell_state(pk)
    except Exception:
        logger.exception('Restaurant %s was not told about the change', pk)
    finally:
        connection.close()


def tell_state(pk):
    """Tell one POS how our side is now. True: it knows."""
    for _again in range(3):   # switched again while the call was on its way
        link = PosLink.objects.select_related('property').filter(pk=pk, connected_at__isnull=False).first()
        if link is None or not link.key:
            return False
        side, state = _side(link)
        if link.told_state == state:
            PosLink.objects.filter(pk=pk).update(tell_at=None, tell_tries=0)
            return True
        try:
            client.call(link, 'POST', 'changed/', body={'why': '', **side})
        except client.LinkError as exc:
            tries = min(link.tell_tries + 1, 100)
            wait = min(5 * 2 ** min(tries - 1, 4), 60)   # 5, 10, 20 ... 60 minutes
            PosLink.objects.filter(pk=pk).update(tell_tries=tries, tell_at=timezone.now() + timedelta(minutes=wait))
            logger.warning('Restaurant %s was not told that our side is %s: %s', pk, state, exc)
            return False
        PosLink.objects.filter(pk=pk).update(told_state=state, tell_at=None, tell_tries=0)
    return True


def tell_waiting_states():
    """The timer: every POS that knows another state than ours, whatever changed it."""
    now, told = timezone.now(), 0
    links = PosLink.objects.filter(connected_at__isnull=False).exclude(tell_at__gt=now).exclude(
        disconnected_at__lt=now - timedelta(days=DISCONNECTED_DAYS)).select_related('property').order_by('pk')
    for link in links:
        if link.told_state != _side(link)[1]:
            told += tell_state(link.pk)
    return told


def trouble(link, exc):
    """Why the restaurant system gave no usable answer, with the true cause of a refused signature."""
    if exc.wrong_clock:
        return _clock_text(link, exc.clock_off)
    if exc.status == 401:
        return 'The restaurant system does not accept our key. Make a new code and connect again.'
    return str(exc)


def test_link(link):
    """Ask the POS whether it hears us: {'ok', 'message', 'enabled'}."""
    try:
        answer = client.call(link, 'GET', 'ping/')
    except client.LinkError as exc:
        return {'ok': False, 'enabled': False, 'message': trouble(link, exc)}
    if answer.get('ok') is not True:
        return {'ok': False, 'enabled': False, 'message': 'The restaurant system sent an answer that cannot be read.'}
    if _code(answer) and _code(answer) != link.currency:   # the restaurant has another currency since it connected
        PosLink.objects.filter(pk=link.pk).update(currency=_code(answer))
    enabled = answer.get('enabled') is True
    why = answer.get('why')
    return {'ok': why != 'disconnected' or enabled, 'enabled': enabled, 'message': 'The connection works.' if enabled else
            WHY_RESTAURANT.get(why if isinstance(why, str) else '', WHY_RESTAURANT['switch'])}


# Why the restaurant's side is off, as its ping/ says ('switch' also for an older POS that does not say why)
WHY_RESTAURANT = {
    'switch': 'The connection works, but charging to rooms is switched off in the restaurant system.',
    'plan': 'The connection works, but the restaurant does not have the plan "All in one".',
    'inactive': 'The connection works, but the restaurant is switched off in the restaurant system.',
    'subscription': "The connection works, but the restaurant's Easyfix subscription is not active.",
    'currency': 'The connection works, but the currency was not confirmed in the restaurant system. The administrator there '
                'has to check the prices and confirm it.',
    'disconnected': 'The restaurant has ended this connection. Disconnect here too, or connect again with a new code.',
}


def _clock_text(link, off):
    """Both times, so that anybody can see which clock is wrong."""
    now = timezone.localtime(timezone.now(), property_tz(link.property))
    here, there = (t.strftime('%Y-%m-%d %H:%M') for t in (now, now + timedelta(seconds=off)))
    return (f'The clocks of the two systems do not agree: here it is {here}, at the restaurant system {there}. '
            'Set the wrong one right. A new code does not help.')


def _pages(link, start, end):
    """Every charge the POS has between two days, by its own list."""
    rows, page = [], 1
    while page is not None:
        answer = client.call(link, 'GET', 'charges/', query={
            'from': start.isoformat(), 'to': end.isoformat(), 'page': page})
        part = answer.get('charges')
        following = answer.get('next_page')
        if not isinstance(part, list) or not (following is None or following == page + 1) or page > 100:
            raise client.LinkError('The restaurant system sent an answer that cannot be read.')
        rows += [r for r in part if isinstance(r, dict) and isinstance(r.get('key'), str)]
        page = following
    return rows


def waiting_charges(link):
    """(charges the restaurant has no final answer for, was it asked)."""
    today = property_today(link.property)
    start = max(link.connected_at.date() if link.connected_at else today, today - timedelta(days=DISCONNECTED_DAYS))
    try:
        rows = _pages(link, start - timedelta(days=1), today + timedelta(days=1))
    except client.LinkError:
        return [], False
    return [{'key': r['key'][:64], 'order_number': str(r.get('order_number') or '')[:60],
             'amount': str(r.get('amount') or '')[:20], 'currency': str(r.get('currency') or '')[:3]}
            for r in rows if r.get('state') == 'pending'], True


def disconnect(link):
    """New charges stop. The key still settles open ones for DISCONNECTED_DAYS."""
    with transaction.atomic():
        link = PosLink.objects.select_for_update(no_key=True).get(pk=link.pk)
        if link.is_connected:
            link.disconnected_at = timezone.now()
        link.pending_key, link.pending_until = '', None
        link.save()
    after_commit(lambda: _tell_soon(link.pk))
    return link


# ── check-out ────────────────────────────────────────────────────────────────

def _code(answer):
    """The currency the POS names (an older one does not), '' when it is none."""
    code = answer.get('currency')
    return code if isinstance(code, str) and re.fullmatch(r'[A-Z]{3}', code) else ''


def _open_bills(link, token):
    try:
        answer = client.call(link, 'GET', 'open-bills/', query={'stay': token}, timeout=5)
        orders, pending = answer.get('orders') or [], answer.get('pending') or []
        return {
            'restaurant': link.name, 'asked': True,
            'orders': [{'number': str(o['number'])[:60], 'total': amount_text(Decimal(str(o['total']))),
                        'status': str(o.get('status') or '')[:40]} for o in orders],
            'pending': [{'amount': amount_text(Decimal(str(p['amount']))), 'currency': _code(p) or _code(answer) or
                         link.currency} for p in pending],
            'currency': _code(answer) or link.currency,
        }
    except (client.LinkError, KeyError, TypeError, AttributeError, InvalidOperation, ValueError):
        return {'restaurant': link.name, 'asked': False, 'orders': [], 'pending': [], 'currency': link.currency}


def open_at_restaurants(reservation):
    """
    What the connected restaurants still have open for this stay: a list with one entry per
    restaurant that has something open or could not be asked, [] when there is nothing to
    say. Only restaurants that looked this guest up are asked. Never raises, 5 seconds.
    """
    prop = reservation.hotel
    if prop.plan != Property.Plan.ALL_IN_ONE:
        return []
    stays = [s for s in LinkedStay.objects.filter(check_in__reservation=reservation).select_related(
        'link__property').order_by('link_id') if s.link.is_connected]
    if not stays:
        return []
    pool = ThreadPoolExecutor(max_workers=min(len(stays), 8))
    jobs = [(s.link, pool.submit(_open_bills, s.link, s.token)) for s in stays]
    found, until = [], timezone.now() + timedelta(seconds=5)
    for link, job in jobs:
        try:
            found.append(job.result(timeout=max((until - timezone.now()).total_seconds(), 0.01)))
        except Exception:
            found.append({'restaurant': link.name, 'asked': False, 'orders': [], 'pending': [],
                          'currency': link.currency})
    pool.shutdown(wait=False)
    return [f for f in found if f['orders'] or f['pending'] or not f['asked']]


def stay_ended(check_in):
    """The guest has checked out: tell every restaurant that knows him, after the check-out is stored."""
    now = timezone.now()
    for pk in list(LinkedStay.objects.filter(check_in=check_in, ended_at__isnull=True).values_list('pk', flat=True)):
        # a little later: the worker's turn comes first, the timer only picks up what it left
        LinkedStay.objects.filter(pk=pk).update(ended_at=now, next_try_at=now + timedelta(minutes=2))
        after_commit(lambda pk=pk: run_later('apps.poslink.tasks.tell_stay_closed', pk))


def tell_stay_closed(pk):
    stay = LinkedStay.objects.select_related('link').filter(
        pk=pk, ended_at__isnull=False, told_at__isnull=True).first()
    if stay is None:
        return False
    link = stay.link
    if not link.is_connected:
        LinkedStay.objects.filter(pk=pk).update(next_try_at=None)
        return False
    try:
        client.call(link, 'POST', 'stay-closed/', body={'stay': stay.token})
    except client.LinkError as exc:
        tries = stay.tries + 1
        wait = min(5 * 2 ** (tries - 1), 240)   # 5, 10, 20 ... minutes; given up after about a day
        LinkedStay.objects.filter(pk=pk).update(
            tries=tries, next_try_at=None if tries >= 10 else timezone.now() + timedelta(minutes=wait))
        logger.warning('Restaurant %s was not told that stay %s ended: %s', link.pk, stay.check_in_id, exc)
        return False
    LinkedStay.objects.filter(pk=pk).update(told_at=timezone.now(), next_try_at=None)
    return True


def tell_waiting():
    tell_waiting_states()
    due = LinkedStay.objects.filter(told_at__isnull=True, next_try_at__lte=timezone.now())
    return sum(tell_stay_closed(pk) for pk in list(due.order_by('next_try_at').values_list('pk', flat=True)[:50]))


# ── the line on the bill ─────────────────────────────────────────────────────

_LINE = re.compile(r'(Taken back: )?Restaurant(?: \((.+)\))?, order (.+)', re.S)


def line_words(description):
    """
    The description of a restaurant line as {'text', 'values'}, for a bill in the guest's
    language; None when it is not one of ours.
    """
    found = _LINE.fullmatch(description)
    if not found:
        return None
    back, name, number = found.groups()
    return {'text': f"{back or ''}Restaurant{' ({name})' if name else ''}, order {{number}}",
            'values': {**({'name': name} if name else {}), 'number': number}}


def order_behind(line):
    """Which charge (and order) a restaurant line of a bill comes from, its taking back included."""
    charge = getattr(line, 'pos_charge', None) or getattr(line, 'pos_reversal', None)
    return {'restaurant_charge': charge.pk, 'order_number': charge.order_number} if charge else {}


# ── reports ──────────────────────────────────────────────────────────────────

def report_line(prop, start, end=None):
    """
    The same as a part of a report's answer: {} without such charges. Next to the money
    received: ``received_with_restaurant`` when a payment of these days is on a bill with
    restaurant charges (they may be of earlier days), so it is more than the hotel's own sale.
    """
    out = {}
    total = restaurant_charged(prop, start, end)
    if total is not None:
        out['restaurant_charged'] = float(total)
    if _received_with_restaurant(prop, start, end or start):
        out['received_with_restaurant'] = True
    return out


def _received_with_restaurant(prop, start, end):
    from apps.billing.reporting import money_payments
    if prop is not None and not prop.plan:
        return False
    return FolioCharge.objects.filter(
        charge_code__category=RESTAURANT_CATEGORY, folio__in=money_payments(prop, start, end).values('folio'),
    ).order_by().values('folio').annotate(total=Sum('amount')).filter(total__gt=0).exists()


def restaurant_charged(prop, start, end=None):
    """
    What restaurants charged to rooms between two days, less what was taken back on those
    days; None when there was nothing (the report then has no such line). Not revenue.
    """
    from apps.billing.reporting import _of_property
    if prop is not None and not prop.plan:
        return None
    rows = FolioCharge.objects.filter(
        _of_property(prop), charge_code__category=RESTAURANT_CATEGORY, charge_date__gte=start,
        charge_date__lte=end or start)
    return rows.aggregate(total=Sum('amount'))['total']


# ── statement and differences ────────────────────────────────────────────────

def statement(prop, start, end, link=None):
    tz = property_tz(prop)
    charges = charges_between(prop, start, end).select_related('link', 'folio').order_by('created_at', 'id')
    if link is not None:
        charges = charges.filter(link=link)
    own, rows = property_currency(prop), []
    sums = {own: [ZERO, ZERO]}   # by currency: an earlier currency of the hotel is never added to this one
    for c in charges:
        of = sums.setdefault(c.currency_posted or own, [ZERO, ZERO])
        of[0] += c.amount_posted
        if c.state == RoomCharge.State.REVERSED:
            of[1] += c.amount_posted
        rows.append({
            **charge_row(c, tz), 'id': c.pk, 'restaurant': c.link.name, 'outlet': c.outlet, 'cashier': c.cashier,
            'folio_id': c.folio_id, 'folio_number': c.folio.folio_number if c.folio else '',
            'net': amount_text(c.net), 'tax': amount_text(c.tax),
            'reversed_by': c.reversed_by, 'reverse_reason': c.reverse_reason,
        })
    totals = [{'currency': currency, 'total': amount_text(total), 'taken_back': amount_text(back),
               'net_total': amount_text(total - back)} for currency, (total, back) in sums.items()]
    return {'charges': rows, **totals[0], 'other_totals': totals[1:]}


def _day(text, tz):
    """The hotel's day of a time the POS sent, or None."""
    try:
        at = parse_datetime(text)
        return timezone.localtime(at, tz).date() if at and timezone.is_aware(at) else None
    except (TypeError, ValueError, OverflowError):
        return None


def differences(link, start, end):
    """
    The charges of both systems side by side, by key: only what does not match. Raises
    client.LinkError when the restaurant system cannot be asked.
    """
    prop, tz = link.property, property_tz(link.property)
    ours = {c.key: c for c in charges_between(prop, start, end).filter(link=link)}
    # A charge that waited for an answer is older at the till than here.
    first = min([start] + [timezone.localtime(c.sold_at, tz).date() for c in ours.values() if c.sold_at])
    first = max(first, start - timedelta(days=DISCONNECTED_DAYS))
    theirs = {r['key']: r for r in _pages(link, first - timedelta(days=1), end + timedelta(days=1))}
    extra = [k for k in theirs if k not in ours]
    known = {c.key: c for i in range(0, len(extra), 500)
             for c in RoomCharge.objects.filter(link=link, key__in=extra[i:i + 500])}
    rows = []

    def inside(row):
        return start <= (_day(row.get('at'), tz) or start) <= end

    def add(kind, text, ours=None, theirs=None):
        rows.append({
            'kind': kind, 'text': text, 'key': ours.key if ours else theirs['key'][:64],
            'order_number': ours.order_number if ours else str(theirs.get('order_number') or '')[:60],
            'room': ours.room if ours else '', 'guest': ours.guest if ours else '',
            'at': timezone.localtime(ours.created_at, tz).isoformat() if ours else str(theirs.get('at') or '')[:40],
            'hotel_amount': amount_text(ours.amount) if ours else None,
            'restaurant_amount': str(theirs.get('amount') or '')[:20] if theirs else None,
            'currency': ours.currency if ours else str((theirs or {}).get('currency') or '')[:3]})

    matched = 0
    for key, mine in {**known, **ours}.items():
        other = theirs.get(key)
        burned = mine.state == RoomCharge.State.BURNED
        reversed_here = mine.state == RoomCharge.State.REVERSED
        if key not in ours and not inside(other):
            continue   # matched with another day's charge: not asked for
        if other is None:
            if not reversed_here:
                add('missing_restaurant', 'On the guest\'s bill, but the restaurant does not have it.', mine)
            else:
                matched += 1
            continue
        state = other.get('state')
        if burned:
            if state == 'posted':
                add('missing_hotel', 'The restaurant has it as charged, but it is not on a guest\'s bill.', None, other)
            continue
        if state == 'pending':
            add('waiting', 'The restaurant is still waiting for the answer of the hotel.', mine, other)
        elif reversed_here and state == 'posted':
            add('state', 'Taken back at the hotel, but still charged in the restaurant.', mine, other)
        elif not reversed_here and state == 'reversed':
            add('state', 'Taken back in the restaurant, but still on the guest\'s bill.', mine, other)
        elif not _same_money(mine, other):
            add('amount', 'The amounts are not the same.', mine, other)
        else:
            matched += 1
    for key in extra:
        other = theirs[key]
        if key in known or not inside(other):
            continue
        if other.get('state') == 'pending':
            add('waiting', 'The restaurant is still waiting; the hotel has not received it.', None, other)
        elif other.get('state') == 'posted':
            add('missing_hotel', 'The restaurant has it as charged, but it is not on a guest\'s bill.', None, other)
    rows.sort(key=lambda r: r['at'])
    return {'differences': rows, 'matched': matched}


def _same_money(mine, other):
    try:
        return (Decimal(str(other.get('amount'))) == mine.amount
                and str(other.get('currency') or mine.currency).upper() == mine.currency)
    except InvalidOperation:
        return False


# ── the plan ─────────────────────────────────────────────────────────────────

def small_pos(prop):
    """What the hotel did with the small restaurant module of the PMS itself."""
    from api.perms import module_on
    from apps.pos.models import POSOrder
    orders = POSOrder.objects.filter(outlet__property=prop)
    still_open = orders.filter(status=POSOrder.Status.OPEN, is_posted_to_room=False, total__gt=0).order_by('pk')
    return {'on': module_on(prop, 'pos'), 'orders': orders.count(), 'open_orders': [
        {'id': o.pk, 'order_number': o.order_number, 'total': amount_text(o.total), 'room': o.room_number or ''}
        for o in still_open[:50]], 'open_count': still_open.count()}


def set_plan(prop, plan, *, confirm=False):
    """
    Give the hotel a plan. Either plan hides the small restaurant module of the PMS; its
    data stays. Returns the plan before.
    """
    if plan not in Property.Plan.values:
        raise LinkRefused('Choose one of the plans.', 'INVALID', 400, field='plan')
    with transaction.atomic():
        prop = Property.objects.select_for_update(no_key=True).get(pk=prop.pk)
        before = prop.plan
        if before == plan:
            return before
        pos = small_pos(prop)
        if pos['on'] and pos['open_count']:
            raise LinkRefused(
                f"The hotel's own restaurant module has {pos['open_count']} open order(s). Have them paid or put on "
                'the bill first.', 'OPEN_ORDERS', small_pos=pos)
        connected = [x for x in prop.pos_links.all() if x.is_connected]
        why = []
        if pos['on'] and pos['orders']:
            why.append(f"The hotel has used its own restaurant module ({pos['orders']} orders). It will be hidden; "
                       'nothing is deleted.')
        if plan != Property.Plan.ALL_IN_ONE and connected:
            why.append('A restaurant is connected. It can no longer charge to rooms; charges on bills stay.')
        if why and not confirm:
            raise LinkRefused(' '.join(why), 'CONFIRM', reasons=why)
        prop.plan = plan
        prop.disabled_modules = sorted({*(prop.disabled_modules or []), 'pos'})
        prop.save(update_fields=['plan', 'disabled_modules', 'updated_at'])
    return before


def parse_days(params, today, longest=366):
    """(from, to) of a query, default this month; LinkRefused when they are not dates."""
    try:
        end = date.fromisoformat(params.get('to') or today.isoformat())
        start = date.fromisoformat(params.get('from') or end.replace(day=1).isoformat())
        datetime(end.year + 1, 1, 1), datetime(start.year - 1, 1, 1)
    except ValueError:
        raise _bad('"from" and "to" must be dates (YYYY-MM-DD).', 'from') from None
    if start > end:
        raise _bad('The first day is after the last day.', 'from')
    if (end - start).days > longest:
        raise _bad(f'Choose at most {longest} days.', 'from')
    return start, end
