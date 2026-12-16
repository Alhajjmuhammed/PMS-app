"""
Bookings of several rooms, and rooms booked from a group.

Every room is a reservation of its own, with its own check-in, dates, price and bill; the
``Booking`` ties them together under one code. All rooms are made in one transaction or
none, behind the same room type locks as a booking of one room.

Rows are locked in this order: group, booking, reservations (by id), room types (by id).
"""
from collections import Counter
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.core.business_date import property_today
from apps.guests.models import Guest
from apps.rates.services import PricingError, PricingService
from apps.rooms.models import RoomType

from .models import Booking, GroupBooking, Reservation
from .pricing import book_room
from .services import AvailabilityService

MAX_ROOMS = 50   # in one booking


class BookingError(Exception):
    """Not possible. ``code`` is for programs, the text for people."""

    def __init__(self, message, code='REFUSED', status=400, **extra):
        super().__init__(message)
        self.code = code
        self.status = status
        self.extra = extra

    def body(self):
        return {'error': str(self), 'code': self.code, **self.extra}


def lock_room_types(hotel, ids):
    """{id: RoomType}, locked: bookings for the same type are handled one after the other."""
    return {rt.pk: rt for rt in RoomType.objects.select_for_update(no_key=True).filter(
        hotel=hotel, pk__in=set(ids)).order_by('pk')}


def split_name(name):
    first, _space, last = ' '.join(name.split()).rpartition(' ')
    return (first or last)[:100], (last if first else '')[:100]


def _room_guest(hotel, booker, name, made):
    """
    The guest of one room. Another name than the booker's gets a guest profile of its own,
    so that the bill, the in-house list and the restaurant show who is in the room.
    """
    name = ' '.join((name or '').split())
    if not name or name.lower() == booker.full_name.lower():
        return booker
    if name.lower() not in made:
        first, last = split_name(name)
        made[name.lower()] = Guest.objects.create(first_name=first, last_name=last, home_property=hotel)
    return made[name.lower()]


def check_group(group):
    if group.status == GroupBooking.Status.CANCELLED:
        raise BookingError('This group is cancelled. No rooms can be booked for it.', 'GROUP_CANCELLED')


@transaction.atomic
def book_rooms(hotel, user, *, booker, rooms, check_in, check_out, source=Reservation.Source.DIRECT,
               special_requests='', group=None, booking=None):
    """
    Book ``rooms``: [{'room_type_id', 'adults', 'children', 'guest_name', 'rate', 'rate_plan'}]
    (the last three may be missing). Returns the reservations, in that order. Two or more
    rooms, or rooms for an existing ``booking``, share one Booking.

    ``group`` (locked by the caller): the rooms are taken from what is kept for it, and
    cost its rate unless another one is given.
    Raises BookingError; nothing is booked then.
    """
    if group is not None:
        check_group(group)
    room_types = lock_room_types(hotel, [room['room_type_id'] for room in rooms])
    missing = [room['room_type_id'] for room in rooms if room['room_type_id'] not in room_types]
    if missing:
        raise BookingError('Room type not found.', 'NOT_FOUND', 404)

    for room_type_id, wanted in sorted(Counter(room['room_type_id'] for room in rooms).items()):
        room_type = room_types[room_type_id]
        free = AvailabilityService.room_type_free_count(
            hotel.pk, room_type_id, check_in, check_out, for_group_id=group.pk if group else None)
        if free < wanted:
            dates = f'{check_in.isoformat()} to {check_out.isoformat()}'
            raise BookingError(
                f'Only {free} {room_type.name} rooms are free for {dates}, and this booking needs {wanted}.'
                if free else AvailabilityService.no_rooms_text(hotel.pk, room_type, check_in, check_out),
                'NO_AVAILABILITY', 409, available=free, room_type=room_type.pk, room_type_name=room_type.name)

    # All prices before the first room is booked: rooms of one booking cost the same also
    # where the price depends on how full the hotel is.
    prices = []
    for room in rooms:
        room_type, rate, plan = room_types[room['room_type_id']], room.get('rate'), room.get('rate_plan')
        if rate is None and plan is None and group is not None and group.group_rate > 0:
            rate = group.group_rate
        nightly = None
        if rate is None:
            try:
                nightly, plan = PricingService.price_stay(
                    room_type, check_in, check_out, room['adults'], room['children'], plan)
            except PricingError as e:
                hint = '' if e.code == 'CLOSED' else ' Set a price for this room type first.'
                reason = f'{e}.{hint}'
                raise BookingError(f'{room_type.name} rooms cannot be booked for these nights. {reason}', e.code)
        prices.append((rate, nightly, plan))

    if booking is None and len(rooms) > 1:
        booking = Booking.objects.create(hotel=hotel, guest=booker, created_by=user)
    made, guests = [], {}
    for room, (rate, nightly, plan) in zip(rooms, prices):
        guest = _room_guest(hotel, booker, room.get('guest_name'), guests)
        reservation = Reservation.objects.create(
            hotel=hotel, guest=guest, booking=booking, group=group, check_in_date=check_in, check_out_date=check_out,
            adults=room['adults'], children=room['children'], source=source, rate_plan=plan,
            special_requests=special_requests, created_by=user)
        book_room(reservation, room_types[room['room_type_id']], nightly=nightly, rate=rate,
                  guest_name='' if guest == booker else guest.full_name[:200])
        made.append(reservation)
    return made


# ── the rooms of a booking ────────────────────────────────────────────────────

S = Reservation.Status
CONFIRMABLE = (S.PENDING, S.WAITLIST)
CANCELLABLE = (S.PENDING, S.CONFIRMED, S.WAITLIST)


def lock_booking(booking):
    list(Booking.objects.select_for_update(no_key=True).filter(pk=booking.pk).values_list('pk', flat=True))


def lock_rooms_of(**match):
    """The reservations, locked in one order (somebody may be checking one in right now)."""
    return list(Reservation.objects.select_for_update(no_key=True).filter(**match).order_by('pk'))


def mark_cancelled(reservation, user, reason=''):
    reservation.status = S.CANCELLED
    reservation.cancelled_at = timezone.now()
    reservation.cancelled_by = user
    reservation.cancellation_reason = reason
    reservation.save()


def cancel_rooms(reservations, user, reason=''):
    """Cancel every (locked) reservation that can be; returns (cancelled, kept)."""
    done, kept = [], []
    for reservation in reservations:
        if reservation.status in CANCELLABLE:
            mark_cancelled(reservation, user, reason)
            done.append(reservation)
        elif reservation.status != S.CANCELLED:
            kept.append(reservation)
    return done, kept


@transaction.atomic
def cancel_booking(booking, user, reason=''):
    """Returns (cancelled, kept): a room whose guest is in the house or has left is kept."""
    lock_booking(booking)
    done, kept = cancel_rooms(lock_rooms_of(booking=booking), user, reason)
    if not done:
        raise BookingError('No room of this booking can be cancelled any more.', 'NOTHING_TO_DO')
    return done, kept


@transaction.atomic
def confirm_booking(booking, user):
    """Confirm every room that waits for it; returns them."""
    lock_booking(booking)
    done = [r for r in lock_rooms_of(booking=booking) if r.status in CONFIRMABLE]
    if not done:
        raise BookingError('No room of this booking waits for a confirmation.', 'NOTHING_TO_DO')
    for reservation in done:
        reservation.status = S.CONFIRMED
        reservation.modified_by = user
        reservation.save(update_fields=['status', 'modified_by'])
    return done


@transaction.atomic
def add_rooms(reservation, user, *, rooms, check_in=None, check_out=None):
    """
    Book more rooms with the booking of ``reservation`` (which becomes a booking of several
    rooms when it was one room). The dates are those of the reservation unless given, from
    today on when the guest is here already; a
    reservation of a group takes the new rooms from that group.
    """
    group = None
    if reservation.group_id:
        group = GroupBooking.objects.select_for_update(no_key=True).get(pk=reservation.group_id)
        if group.status == GroupBooking.Status.CANCELLED:
            group = None
    if reservation.booking_id:
        lock_booking(reservation.booking)
    locked = lock_rooms_of(pk=reservation.pk)[0]
    if locked.booking_id != reservation.booking_id or locked.group_id != reservation.group_id:
        raise BookingError('This booking was changed by somebody else just now. Open it again.', 'CHANGED', 409)
    booking = locked.booking
    others = booking.reservations.all() if booking else Reservation.objects.filter(pk=locked.pk)
    if locked.channel_id and booking is None:
        raise BookingError('This booking came from a booking site. Make a new booking for the other rooms.',
                           'CHANNEL_BOOKING')
    if not others.filter(status__in=AvailabilityService.INVENTORY_STATUSES).exists():
        raise BookingError('This booking is over or cancelled. Make a new booking instead.', 'BOOKING_OVER')
    if others.count() + len(rooms) > MAX_ROOMS:
        raise BookingError(f'A booking can have at most {MAX_ROOMS} rooms.', 'TOO_MANY_ROOMS')
    start, end = check_in or locked.check_in_date, check_out or locked.check_out_date
    start = max(start, property_today(locked.hotel))   # the guest is here already: the new room from tonight on
    if end <= start:
        raise BookingError('The last night of this booking is over. Change its check-out date first, or make a new booking.',
                           'BOOKING_OVER')
    if booking is None:
        booking = Booking.objects.create(hotel=locked.hotel, guest=locked.guest, created_by=user)
        locked.booking = booking
        locked.save(update_fields=['booking'])
    made = book_rooms(locked.hotel, user, booker=booking.guest, rooms=rooms,
                      check_in=start, check_out=end,
                      source=locked.source, group=group, booking=booking)
    return booking, made


# ── money ─────────────────────────────────────────────────────────────────────

ZERO = Decimal('0')


def open_bills(booking):
    """The open bills of the booking that still have something to pay, in the order of the rooms."""
    from apps.billing.exchange import folio_due
    from apps.billing.models import Folio
    folios = Folio.objects.filter(reservation__booking=booking, status=Folio.Status.OPEN).select_related(
        'reservation__hotel', 'guest').order_by('reservation_id', 'pk')
    return [(folio, folio_due(folio)) for folio in folios if folio_due(folio) > 0]
