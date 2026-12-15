"""
Putting guests into rooms and letting them leave: the one place for it.

Every path (web, mobile, the two check-in endpoints, both room-move endpoints, the
three check-out endpoints) goes through these functions, so the same rules hold
everywhere. Rows are always locked in the same order - reservation, rooms (by id),
folio - so two desks working at the same moment wait for each other.
"""
import uuid
from decimal import Decimal

from django.db import transaction

from apps.billing.models import Folio
from apps.core.business_date import property_now, property_today
from apps.rates.services import PricingError, PricingService
from apps.reservations.models import Reservation, ReservationRoom
from apps.reservations.pricing import book_room
from apps.rooms.models import Room, RoomBlock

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


def _lock(model, **match):
    """The row, locked until the end of the transaction (None if there is none)."""
    return model.objects.select_for_update().filter(**match).first()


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
        line.room = room
        line.save(update_fields=['room'])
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


@transaction.atomic
def move_guest(check_in_id, new_room_id, reason, user, notes=''):
    """Move an in-house guest to another room. Returns the RoomMove."""
    found = CheckIn.objects.filter(pk=check_in_id).values('reservation_id', 'room_id').first()
    if found is None:
        raise FrontDeskError('Check-in not found', 'NOT_FOUND', 404)
    reservation = _lock(Reservation, pk=found['reservation_id'])
    check_in = CheckIn.objects.select_related('guest').get(pk=check_in_id)   # read again behind the lock
    rooms = {r.pk: r for r in Room.objects.select_for_update().filter(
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

    move = RoomMove.objects.create(check_in=check_in, from_room=old_room, to_room=new_room, reason=reason,
                                   notes=notes or '', moved_by=user)
    _vacate(old_room)
    _occupy(new_room)
    check_in.room = new_room
    check_in.save(update_fields=['room'])
    # the booking's line follows the guest (the rate stays as agreed)
    line = reservation.rooms.filter(room=old_room).order_by('id').first()
    if line is None and reservation.rooms.count() == 1:
        line = reservation.rooms.first()
    if line is not None:
        line.room = new_room
        line.save(update_fields=['room'])
    return move


def leave_room(check_in):
    """The guest's room becomes free and dirty (the room row is locked)."""
    room = _lock(Room, pk=check_in.room_id)
    _vacate(room)
    check_in.room = room


