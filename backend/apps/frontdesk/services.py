"""
Putting guests into rooms and letting them leave: the one place for it.

Every path (web, mobile, the two check-in endpoints, both room-move endpoints, the
three check-out endpoints) goes through these functions, so the same rules hold
everywhere. Rows are always locked in the same order - reservation, rooms (by id),
folio - so two desks working at the same moment wait for each other.
"""
import uuid
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import F, Q

from apps.billing.models import Folio
from apps.core.business_date import property_now, property_today
from apps.rates.services import PricingError, PricingService
from apps.reservations.models import Reservation, ReservationLog, ReservationRoom
from apps.reservations.pricing import book_room, night_rate, put_in_room, reprice_nights
from apps.reservations.services import AvailabilityService
from apps.rooms.models import Room, RoomBlock, RoomType

from .models import CheckIn, CheckOut, RoomMove


class FrontDeskError(Exception):
    """Not possible. ``code`` is for programs, the text for people."""

    def __init__(self, message, code='REFUSED', status=400, **extra):
        super().__init__(message)
        self.code = code
        self.status = status
        self.extra = extra

    def body(self):
        return {'error': str(self), 'code': self.code, **self.extra}


# Housekeeping codes that keep a guest out. VD (vacant dirty) is allowed: the desk
# may put a guest in a room that is being cleaned (the apps warn about it).
UNAVAILABLE_ROOM_STATUSES = {
    'OC': 'Room is currently occupied.',
    'OD': 'Room is currently occupied.',
    'OOO': 'Room is out of order.',
    'OOS': 'Room is out of service.',
}
CLEAN = ('VC',)


def _lock(model, **match):
    """The row, locked until the end of the transaction (None if there is none)."""
    return model.objects.select_for_update(no_key=True).filter(**match).first()


def _stay_in(room, reservation):
    """The other in-house stay that has this room, or None."""
    stays = CheckIn.objects.filter(
        room=room, reservation__status=Reservation.Status.CHECKED_IN, check_out__isnull=True,
    ).select_related('reservation', 'guest')
    if reservation is not None:
        stays = stays.exclude(reservation_id=reservation.pk)
    return stays.first()


def _other_room_of_a_group(room, reservation):
    """
    Only the first room of a booking with several rooms has a check-in record; the
    others are only named on the booking. An in-house booking that names this room has
    it, unless its guest was moved out of it.
    """
    lines = ReservationRoom.objects.filter(
        room=room, reservation__status=Reservation.Status.CHECKED_IN,
    ).exclude(reservation__check_in__room_moves__from_room=room).select_related('reservation')
    if reservation is not None:
        lines = lines.exclude(reservation_id=reservation.pk)
    return lines.first()


def room_blocker(room, reservation=None, until=None):
    """
    Why ``room`` cannot take the guest of ``reservation`` now, or None if it can.
    ``until``: the day the guest leaves (default: the reservation's check-out date).
    """
    if not room.is_active:
        return 'Room is not active.'
    if room.status in UNAVAILABLE_ROOM_STATUSES:
        return UNAVAILABLE_ROOM_STATUSES[room.status]
    if room.fo_status == 'OCCUPIED' or _stay_in(room, reservation) or _other_room_of_a_group(room, reservation):
        return 'Room is currently occupied.'
    if room.fo_status == 'BLOCKED':
        return 'Room is blocked.'

    today = property_today(room.hotel)
    until = until or (reservation.check_out_date if reservation is not None else None)
    after = max(until, today) if until else today   # an overstay still needs the room tonight
    block = RoomBlock.objects.filter(room=room, end_date__gte=today, start_date__lt=after).order_by(
        'start_date').first() or RoomBlock.objects.filter(room=room, start_date__lte=today, end_date__gte=today).first()
    if block:
        return f'Room is blocked from {block.start_date} to {block.end_date} ({block.get_reason_display()}).'

    booked = ReservationRoom.objects.filter(
        room=room, reservation__status__in=[Reservation.Status.PENDING, Reservation.Status.CONFIRMED],
        reservation__check_out_date__gt=today, reservation__check_in_date__lt=after,
    ).select_related('reservation').order_by('reservation__check_in_date')
    if reservation is not None:
        booked = booked.exclude(reservation_id=reservation.pk)
    line = booked.first()
    if line:
        return (f'Room is reserved for booking {line.reservation.confirmation_number} '
                f'from {line.reservation.check_in_date}.')
    return None


def free_rooms(hotel, until, reservation=None):
    """
    The rooms a guest can be put in now, until the day ``until``: the same rules as
    room_blocker, asked for all rooms at once (clean ones first).
    """
    today = property_today(hotel)
    after = max(until, today)
    blocked = RoomBlock.objects.filter(room__hotel=hotel, end_date__gte=today).filter(
        Q(start_date__lt=after) | Q(start_date__lte=today))
    stays = CheckIn.objects.filter(reservation__hotel=hotel, check_out__isnull=True,
                                   reservation__status=Reservation.Status.CHECKED_IN)
    lines = ReservationRoom.objects.filter(reservation__hotel=hotel, room__isnull=False)
    others = lines.filter(reservation__status=Reservation.Status.CHECKED_IN).exclude(
        reservation__check_in__room_moves__from_room=F('room'))
    booked = lines.filter(reservation__status__in=[Reservation.Status.PENDING, Reservation.Status.CONFIRMED],
                          reservation__check_out_date__gt=today, reservation__check_in_date__lt=after)
    if reservation is not None:   # his own other rooms are not free either
        booked = booked.exclude(reservation=reservation)
    taken = set()
    for rows in (blocked, stays, others, booked):
        taken.update(rows.values_list('room_id', flat=True))
    rooms = Room.objects.filter(hotel=hotel, is_active=True).exclude(pk__in=taken).exclude(
        status__in=UNAVAILABLE_ROOM_STATUSES).exclude(fo_status__in=('OCCUPIED', 'BLOCKED')).select_related('room_type')
    return sorted(rooms, key=lambda room: (room.status not in CLEAN, room.room_number))


def _open_folio(reservation):
    """The guest's folio, made when missing; None when the hotel has no billing module."""
    from api.perms import module_on
    if not module_on(reservation.hotel, 'billing'):
        return None
    folio = Folio.objects.filter(reservation=reservation).first()
    if folio is None:
        folio = Folio.objects.create(
            folio_number=f'F-{uuid.uuid4().hex[:8].upper()}', folio_type=Folio.FolioType.GUEST,
            reservation=reservation, guest=reservation.guest)
    return folio


def _name_room_on_booking(reservation, room):
    """The booking's line must name the room the guest is really in."""
    lines = list(reservation.rooms.order_by('id'))
    if any(line.room_id == room.pk for line in lines):
        return
    line = next((x for x in lines if x.room_id is None), None)
    if line is None and len(lines) == 1:
        line = lines[0]   # another room was planned for this guest
    if line is not None:
        put_in_room(line, room)
    elif not lines:
        agreed = reservation.total_amount
        if agreed:   # the booking has a total but no room line: share it over the nights
            nights = (reservation.check_out_date - reservation.check_in_date).days or 1
            book_room(reservation, room.room_type, rate=(agreed / nights).quantize(Decimal('0.01')), room=room)
            return
        try:
            nightly, _plan = PricingService.price_stay(
                room.room_type, reservation.check_in_date, reservation.check_out_date, reservation.adults,
                reservation.children, reservation.rate_plan, ignore_closed=True)
        except PricingError:
            nightly = None
        book_room(reservation, room.room_type, nightly=nightly, rate=None if nightly else Decimal('0'), room=room)


def _occupy(room):
    room.status = 'OC'
    room.fo_status = 'OCCUPIED'
    room.save()


def _vacate(room):
    room.status = 'VD'
    room.fo_status = 'VACANT'
    room.save()


@transaction.atomic
def check_in_guest(reservation_id, room_id, user, **details):
    """
    Check the guest of a reservation into a room. Returns (CheckIn, Folio or None).
    ``details``: other CheckIn fields (ID, key card ...). The caller has checked that
    both belong to the user's hotel.
    """
    reservation = _lock(Reservation, pk=reservation_id)
    room = _lock(Room, pk=room_id)
    if reservation is None or room is None:
        raise FrontDeskError('Reservation or room not found.', 'NOT_FOUND', 404)
    if reservation.hotel_id != room.hotel_id:
        raise FrontDeskError('Room and reservation belong to different properties')
    if CheckIn.objects.filter(reservation=reservation).exists():
        raise FrontDeskError('Reservation has already been checked in', 'ALREADY_CHECKED_IN')
    if reservation.status not in (Reservation.Status.CONFIRMED, Reservation.Status.PENDING):
        raise FrontDeskError(f'Cannot check in a reservation with status {reservation.status}', 'WRONG_STATUS')
    if reservation.check_in_date > property_today(reservation.hotel):
        # the nights before the booking would have no price, and nobody checked that a room is free for them
        raise FrontDeskError(f'This booking starts on {reservation.check_in_date.isoformat()}. If the guest is here already, '
                             'first change the arrival date to today: then the extra nights get their price.', 'TOO_EARLY')
    reason = room_blocker(room, reservation)
    if reason:
        raise FrontDeskError(reason, 'ROOM_NOT_AVAILABLE', room=room.room_number)

    details.setdefault('guest', reservation.guest)
    details.setdefault('expected_check_out', reservation.check_out_date)
    check_in = CheckIn.objects.create(
        reservation=reservation, room=room, checked_in_by=user,
        registration_number=f'REG-{uuid.uuid4().hex[:10].upper()}', **details)
    reservation.status = Reservation.Status.CHECKED_IN
    reservation.save()
    _occupy(room)
    _name_room_on_booking(reservation, room)

    # The first night is charged at once, one line per booked room (the night audit
    # sees it and does not charge it again).
    folio = _open_folio(reservation)
    if folio is not None and folio.status == Folio.Status.OPEN:
        from apps.billing.services import get_room_charge_code, post_room_night
        night = property_now(reservation.hotel, check_in.check_in_time).date()
        code = get_room_charge_code()
        for line in reservation.rooms.all():
            post_room_night(folio, line, night, posted_by=user, charge_code=code)
        folio.refresh_from_db()
    return check_in, folio


# ── moving to another room ───────────────────────────────────────────────────

def _line_of(reservation, room):
    """The line of the booking the guest of ``room`` sleeps on."""
    lines = list(reservation.rooms.select_related('room_type', 'priced_as').order_by('id'))
    return next((x for x in lines if x.room_id == room.pk), lines[0] if len(lines) == 1 else None)


def _nights_to_come(reservation, line):
    """
    {night: price now} from tonight up to the check-out day, without the nights that are
    on the bill already (tonight is, as soon as the guest is checked in).
    """
    from apps.billing.services import room_night_posted
    folio = Folio.objects.filter(reservation=reservation).first()
    night, nights = property_today(reservation.hotel), {}
    while night < reservation.check_out_date:
        if folio is None or not room_night_posted(folio, line, night):
            nights[night] = night_rate(line, night)
        night += timedelta(days=1)
    return nights


def _price_in(room_type, reservation, line, nights):
    """The hotel's price of the same nights in a room of another type. Raises PricingError."""
    if not nights:
        return {}
    priced, _plan = PricingService.price_stay(
        room_type, min(nights), reservation.check_out_date, line.adults, line.children, reservation.rate_plan,
        ignore_closed=True)
    return {night['date']: night['rate'] for night in priced if night['date'] in nights}


def _type_sold_out(reservation, room_type):
    """The rooms of this type are all sold for some night of the rest of the stay."""
    today = property_today(reservation.hotel)
    until = max(reservation.check_out_date, today + timedelta(days=1))
    return AvailabilityService.room_type_free_count(
        reservation.hotel_id, room_type.pk, today, until, exclude_reservation_id=reservation.pk) < 1


def move_choices(reservation):
    """
    What the desk needs to move the guest: the free rooms, and for every room type what
    keeping the price and taking the price of the new room would mean. Changes nothing.
    """
    from apps.billing.taxes import guests_of
    from apps.core.money import property_currency

    check_in = _in_house(reservation)
    hotel = reservation.hotel
    line = _line_of(reservation, check_in.room)
    nights = _nights_to_come(reservation, line) if line else {}

    def total(prices):
        rates = list(prices.values())
        return {'total': _amount(sum(rates, ZERO)), 'total_with_tax': _amount(
            sum(rates, ZERO) + PricingService.room_tax(hotel, rates, [guests_of(line)] * len(rates)))}

    paid_for = (line.priced_as_id or line.room_type_id) if line else None
    rooms = [r for r in free_rooms(hotel, reservation.check_out_date, reservation) if r.pk != check_in.room_id]
    types = {}
    for room_type in {r.room_type_id: r.room_type for r in rooms}.values():
        offer = {'id': room_type.pk, 'name': room_type.name, 'max_occupancy': room_type.max_occupancy,
                 'sold_out': room_type.pk != check_in.room.room_type_id and _type_sold_out(reservation, room_type),
                 'new_price': None, 'no_price': ''}
        if room_type.pk != paid_for and nights:
            try:
                offer['new_price'] = total(_price_in(room_type, reservation, line, nights))
            except PricingError as e:
                offer['no_price'] = str(e)
        types[room_type.pk] = offer
    return {
        'check_in_id': check_in.pk, 'reservation_id': reservation.pk, 'guest_name': check_in.guest.full_name,
        'confirmation_number': reservation.confirmation_number, 'check_out_date': reservation.check_out_date,
        'room': {'id': check_in.room_id, 'room_number': check_in.room.room_number,
                 'room_type': check_in.room.room_type_id, 'room_type_name': check_in.room.room_type.name},
        'currency': property_currency(hotel),
        'guests': sum(guests_of(line)) if line else reservation.adults + reservation.children,
        'nights': [{'date': day, 'rate': _amount(rate)} for day, rate in nights.items()],
        'price_now': total(nights) if line else None,
        'types': list(types.values()),
        'rooms': [{'id': r.pk, 'room_number': r.room_number, 'room_type': r.room_type_id,
                   'room_type_name': r.room_type.name, 'clean': r.status in CLEAN} for r in rooms],
    }


@transaction.atomic
def move_guest(check_in_id, new_room_id, reason, user, notes='', new_price=False, expected_total=None,
               sold_out_ok=True):
    """
    Move an in-house guest to another room. Returns the RoomMove.

    The price agreed stays, unless ``new_price``: then the nights that are not on the bill
    yet get the hotel's price of the new room type. ``expected_total`` is the sum of those
    nights the person was shown (before tax); with another sum now the move is refused.
    ``sold_out_ok`` False: refuse a room whose type is sold out for the rest of the stay.
    """
    found = CheckIn.objects.filter(pk=check_in_id).values('reservation_id', 'room_id').first()
    if found is None:
        raise FrontDeskError('Check-in not found', 'NOT_FOUND', 404)
    reservation = _lock(Reservation, pk=found['reservation_id'])
    check_in = CheckIn.objects.select_related('guest').get(pk=check_in_id)   # read again behind the lock
    # the room type before the rooms, as a new booking does
    new_type = RoomType.objects.select_for_update(no_key=True).filter(rooms__pk=new_room_id).first()
    rooms = {r.pk: r for r in Room.objects.select_for_update(no_key=True).filter(
        pk__in={check_in.room_id, new_room_id}).order_by('pk')}
    old_room, new_room = rooms.get(check_in.room_id), rooms.get(new_room_id)
    if new_room is None:
        raise FrontDeskError('Room not found', 'NOT_FOUND', 404)
    if reservation.status != Reservation.Status.CHECKED_IN or CheckOut.objects.filter(check_in=check_in).exists():
        raise FrontDeskError('Guest has already checked out', 'WRONG_STATUS')
    if new_room.pk == old_room.pk:
        raise FrontDeskError('Cannot move to the same room')
    if new_room.hotel_id != old_room.hotel_id:
        raise FrontDeskError('Target room belongs to a different property')
    why = room_blocker(new_room, reservation)
    if why is None and ReservationRoom.objects.filter(reservation=reservation, room=new_room).exists():
        why = 'Room is already used by this booking.'
    if why:
        raise FrontDeskError(f'Target room: {why}', 'ROOM_NOT_AVAILABLE', room=new_room.room_number)
    other_type = new_room.room_type_id != old_room.room_type_id
    if not sold_out_ok and other_type and _type_sold_out(reservation, new_type):
        raise FrontDeskError(f'All rooms of the type {new_type.name} are sold for some of the coming nights.',
                             'TYPE_SOLD_OUT', 409)

    # the booking's line follows the guest
    line = _line_of(reservation, old_room)
    price = {}
    if line is not None and (new_price or new_room.room_type_id != (line.priced_as_id or line.room_type_id)):
        nights = _nights_to_come(reservation, line)
        if nights:
            before, after = sum(nights.values(), ZERO), None
            if new_price:
                try:
                    rates = _price_in(new_type, reservation, line, nights)
                except PricingError as e:
                    raise FrontDeskError(f'{e}. Set a price for this room type first, or keep the price.', 'NO_PRICE')
                after = sum(rates.values(), ZERO)
                if expected_total is not None and after != expected_total:
                    raise FrontDeskError('The price has changed. Check the new price and save again.',
                                         'PRICE_CHANGED', 409, total=_amount(after))
            price = {'new_price': new_price, 'price_before': before, 'price_after': before if after is None else after}
    if line is not None:
        put_in_room(line, new_room)
        if price.get('new_price'):
            reprice_nights(line, rates)

    move = RoomMove.objects.create(check_in=check_in, from_room=old_room, to_room=new_room, reason=reason,
                                   notes=notes or '', moved_by=user, **price)
    _vacate(old_room)
    _occupy(new_room)
    check_in.room = new_room
    check_in.save(update_fields=['room'])
    _orders_follow(check_in, old_room, new_room)
    _ask_for_cleaning(old_room, f'Guest moved to room {new_room.room_number}')
    return move


def _orders_follow(check_in, old_room, new_room):
    """Open restaurant orders that only know the old room number belong to the guest who was in it."""
    from apps.pos.models import POSOrder
    POSOrder.objects.filter(
        Q(check_in=check_in) | Q(check_in__isnull=True, created_at__gte=check_in.check_in_time),
        outlet__property_id=old_room.hotel_id, status=POSOrder.Status.OPEN, is_posted_to_room=False,
        room_number=old_room.room_number,
    ).update(check_in=check_in, room_number=new_room.room_number)


# ── check-out ────────────────────────────────────────────────────────────────

ZERO = Decimal('0')


def _nights_stayed(reservation, check_in):
    """The nights the guest has slept here (from the arrival day up to yesterday)."""
    night = property_now(reservation.hotel, check_in.check_in_time).date()
    today = property_today(reservation.hotel)
    while night < today:
        yield night
        night += timedelta(days=1)


def _missing_nights(reservation, check_in, folio):
    """[(booked room, night)] not charged yet: the night audit did not run, or the folio was closed."""
    from apps.billing.services import room_night_posted
    lines = list(reservation.rooms.select_related('room', 'room_type'))
    return [(line, night) for night in _nights_stayed(reservation, check_in) for line in lines
            if folio is None or not room_night_posted(folio, line, night)]


def post_missing_nights(reservation, check_in, user=None):
    """Charge the nights slept but not posted yet. Returns the guest's folio (None: billing is off)."""
    from apps.billing.payments import lock_folio, settle_state
    from apps.billing.services import get_room_charge_code, post_room_night

    folio = _open_folio(reservation)
    if folio is None:
        return None
    lock_folio(folio)
    missing = _missing_nights(reservation, check_in, folio)
    code = get_room_charge_code() if missing else None
    for line, night in missing:
        post_room_night(folio, line, night, posted_by=user, charge_code=code)
    folio.refresh_from_db()
    if missing:
        settle_state(folio)   # a bill closed too early is open again
    return folio


def _stay_folios(reservation, check_in, folio):
    """
    The bills of this stay: the booking's folio and the guest's own folios without a
    booking opened during the stay.
    """
    arrival = property_now(reservation.hotel, check_in.check_in_time).date()
    others = Folio.objects.filter(
        reservation__isnull=True, guest=reservation.guest, guest__home_property=reservation.hotel,
        folio_type=Folio.FolioType.GUEST, open_date__gte=arrival)
    return ([folio] if folio else []) + list(others.order_by('pk'))


def _open_orders(reservation, check_in):
    """Restaurant orders of the stay that are neither paid nor on the bill."""
    from api.perms import module_on
    if not module_on(reservation.hotel, 'pos'):
        return []
    from apps.pos.models import POSOrder
    return list(POSOrder.objects.filter(
        Q(check_in=check_in) | Q(check_in__isnull=True, room_number=check_in.room.room_number,
                                 created_at__gte=check_in.check_in_time),
        outlet__property=reservation.hotel, status=POSOrder.Status.OPEN, is_posted_to_room=False, total__gt=0,
    ).select_related('outlet').order_by('pk'))


def _amount(value):
    return f'{value:.2f}'


def _bill(reservation, check_in, folio, nights=()):
    """What is open on both sides. ``nights``: [(line, night, rate, tax)] not posted yet."""
    from apps.billing.exchange import amount_due, second_currency
    from apps.core.money import property_currency
    folios = _stay_folios(reservation, check_in, folio)
    unposted = sum((rate + tax for _line, _night, rate, tax in nights), ZERO)
    currency = property_currency(reservation.hotel)
    # A leftover smaller than the currency can pay (TZS 0.44) is neither debt nor credit.
    balances = [(f, amount_due(f.balance + (unposted if f is folio else ZERO), currency)) for f in folios]
    if folio is None:   # not made yet: the nights will be its first charges
        balances.insert(0, (None, amount_due(unposted, currency)))
    due = sum((b for _f, b in balances if b > 0), ZERO)
    credit = -sum((b for _f, b in balances if b < 0), ZERO)
    orders = _open_orders(reservation, check_in)
    orders_total = sum((o.total for o in orders), ZERO)
    owing = [f for f, b in balances if b > 0 and f is not None]
    main = owing[0] if owing else folio
    return {
        'folios': folios, 'due': due, 'credit': credit, 'orders': orders, 'orders_total': orders_total,
        'body': {
            'amount': _amount(due),
            'currency': currency,
            'second_currency': second_currency(reservation.hotel, balance=due),
            'credit': _amount(credit),
            'folio_id': main.pk if main else None,
            'folio_number': main.folio_number if main else None,
            'folios': [{'id': f.pk, 'folio_number': f.folio_number, 'balance': _amount(b)}
                       for f, b in balances if f is not None],
            'unposted_nights': [{'date': night.isoformat(), 'room': line.room.room_number if line.room_id else '',
                                 'amount': _amount(rate + tax)} for line, night, rate, tax in nights],
            'open_orders': [{'id': o.pk, 'order_number': o.order_number, 'outlet': o.outlet.name,
                             'total': _amount(o.total)} for o in orders],
            'open_orders_total': _amount(orders_total),
        },
    }


def _in_house(reservation):
    check_in = CheckIn.objects.select_related('room', 'guest').filter(reservation=reservation).first()
    if check_in is None:
        raise FrontDeskError('No check-in record found for this reservation', 'NOT_CHECKED_IN')
    if CheckOut.objects.filter(check_in=check_in).exists():
        raise FrontDeskError('Guest has already checked out', 'ALREADY_CHECKED_OUT')
    if reservation.status != Reservation.Status.CHECKED_IN:
        raise FrontDeskError(f'Cannot check out a reservation with status {reservation.status}. '
                             'Only CHECKED_IN reservations can be checked out', 'WRONG_STATUS')
    return check_in


def check_out_bill(reservation):
    """What the guest owes if he left now. Changes nothing (nights not posted yet are counted in)."""
    from api.perms import module_on
    from apps.billing.taxes import guests_of
    check_in = _in_house(reservation)
    if not module_on(reservation.hotel, 'billing'):
        return {'billing': False, 'amount': '0.00', 'credit': '0.00', 'currency': '',
                'second_currency': None, 'folio_id': None, 'folio_number': None,
                'folios': [], 'unposted_nights': [], 'open_orders': [], 'open_orders_total': '0.00'}
    folio = Folio.objects.filter(reservation=reservation).first()
    nights = []
    for line, night in _missing_nights(reservation, check_in, folio):
        rate = night_rate(line, night)
        nights.append((line, night, rate, PricingService.room_tax(reservation.hotel, [rate], [guests_of(line)])))
    return {'billing': True, **_bill(reservation, check_in, folio, nights)['body']}


@transaction.atomic
def prepare_check_out(reservation_id, user):
    """Charge the missing nights, so the bill is complete and can be paid. Returns check_out_bill."""
    reservation = _lock(Reservation, pk=reservation_id)
    post_missing_nights(reservation, _in_house(reservation), user)
    return check_out_bill(reservation)


def check_out_guest(reservation_id, user, *, unpaid_reason=None, **details):
    """
    Check the guest of a reservation out. Returns (CheckOut, bill): bill['credit'] is
    money the hotel still owes the guest (the folio stays open for the refund).

    A guest who owes money, or has restaurant orders that are not on the bill, is not
    checked out (409 UNPAID_BALANCE / OPEN_ORDERS) unless ``unpaid_reason`` is given:
    the caller has checked that the user may allow it. The debt then stays on the open
    folio, and the check-out keeps who allowed it, why and how much.
    ``details``: other CheckOut fields (keys, rating ...).
    """
    # On its own, so that the nights are on the bill also when the guest has to pay first.
    prepare_check_out(reservation_id, user)
    with transaction.atomic():
        reservation = _lock(Reservation, pk=reservation_id)
        check_in = _in_house(reservation)
        _lock(Room, pk=check_in.room_id)
        folio = post_missing_nights(reservation, check_in, user)
        bill = _settle_bill(reservation, check_in, folio, unpaid_reason) if folio is not None else None
        owed = bill is not None and (bill['due'] > 0 or bool(bill['orders']))
        folios = bill['folios'] if bill else []

        check_out = CheckOut.objects.create(
            check_in=check_in, checked_out_by=user,
            total_charges=sum((f.total_charges + f.total_taxes for f in folios), ZERO),
            total_payments=sum((f.total_payments for f in folios), ZERO),
            balance=sum((f.balance for f in folios), ZERO),
            unpaid_amount=bill['due'] + bill['orders_total'] if owed else ZERO,
            unpaid_reason=unpaid_reason if owed else '',
            unpaid_allowed_by=user if owed else None, **details)
        reservation.status = Reservation.Status.CHECKED_OUT
        reservation.modified_by = user
        reservation.save()
        leave_room(check_in)
        if owed:
            ReservationLog.objects.create(
                reservation=reservation, action='CHECKED_OUT_UNPAID', user=user, notes=unpaid_reason,
                new_value=_amount(check_out.unpaid_amount))
        if bill is not None:
            _finish_bill(bill, check_in, user)
            from apps.billing.loyalty import earn_at_check_out
            bill['body']['points_earned'] = earn_at_check_out(reservation, folios, user)
        _ask_for_cleaning(check_in.room, f'Post-checkout cleaning — {check_in.guest.first_name} '
                          f'{check_in.guest.last_name} checked out')
        from apps.poslink.services import stay_ended
        stay_ended(check_in)
    return check_out, (bill['body'] if bill else None)


def _settle_bill(reservation, check_in, folio, unpaid_reason):
    from apps.billing.payments import lock_folio
    from apps.core.money import money
    for extra in _stay_folios(reservation, check_in, folio):
        lock_folio(extra)
    bill = _bill(reservation, check_in, folio)
    if unpaid_reason or not (bill['due'] > 0 or bill['orders']):
        return bill
    if bill['due'] > 0:
        number = bill['body']['folio_number']
        raise FrontDeskError(f"The guest still owes {money(bill['due'], reservation.hotel)} (folio {number}). Take the payment before "
                             'checking out.', 'UNPAID_BALANCE', 409, **bill['body'])
    raise FrontDeskError(
        f"Restaurant orders of {money(bill['orders_total'], reservation.hotel)} are not on the bill yet. Post them to the room or have "
        'them paid before checking out.', 'OPEN_ORDERS', 409, **bill['body'])


def _finish_bill(bill, check_in, user):
    """Close what is settled; a debt, a credit or a restaurant order keeps the folio open."""
    from apps.billing.exchange import folio_due
    from apps.billing.models import Invoice
    from apps.billing.payments import mark_closed, sync_invoices
    from apps.billing.services import next_invoice_number

    for folio in bill['folios']:
        folio.refresh_from_db()
        if folio_due(folio) == 0 and folio.status == Folio.Status.OPEN and not bill['orders']:
            mark_closed(folio, user)
        if folio.reservation_id != check_in.reservation_id:
            continue
        totals = {'subtotal': folio.total_charges, 'tax_amount': folio.total_taxes,
                  'total': folio.total_charges + folio.total_taxes}
        invoices = list(folio.invoices.exclude(status=Invoice.Status.CANCELLED))
        if not folio.invoices.exists():
            Invoice.objects.create(invoice_number=next_invoice_number(folio.hotel), folio=folio,
                                   status=Invoice.Status.DRAFT, bill_to_name=check_in.guest.full_name, **totals)
        elif len(invoices) == 1 and invoices[0].status == Invoice.Status.DRAFT:
            Invoice.objects.filter(pk=invoices[0].pk).update(**totals)   # nights were added since
        sync_invoices(folio)


def _ask_for_cleaning(room, notes):
    from api.perms import module_on
    from apps.housekeeping.models import HousekeepingTask
    if not module_on(room.hotel, 'housekeeping'):
        return
    HousekeepingTask.objects.create(
        room=room, task_type=HousekeepingTask.TaskType.CLEANING,
        priority=HousekeepingTask.Priority.HIGH, status=HousekeepingTask.Status.PENDING,
        notes=notes)


def leave_room(check_in):
    """The guest's room becomes free and dirty (the room row is locked)."""
    room = _lock(Room, pk=check_in.room_id)
    _vacate(room)
    check_in.room = room
