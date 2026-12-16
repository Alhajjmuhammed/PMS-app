"""
The agreed price of a booked room, night by night.

A line (ReservationRoom) priced by the hotel's rates keeps the price of each night in
its rate details: rate_per_night is then only the average. A line without rate details
has one agreed rate for every night: a rate typed by the desk, a channel's (OTA) rate,
and every booking made before the nights were kept. Agreed nights never change by
themselves when the hotel changes its rates.
"""
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from apps.rates.services import PricingError, PricingService

from .models import ReservationRateDetail, ReservationRoom

CENT = Decimal('0.01')


def _store(line, rates):
    """Write {date: rate} as the line's nights and totals."""
    line.rate_details.exclude(date__in=rates).delete()
    have = {detail.date for detail in line.rate_details.all()}
    ReservationRateDetail.objects.bulk_create(
        ReservationRateDetail(reservation_room=line, date=day, rate=rate)
        for day, rate in sorted(rates.items()) if day not in have)
    line.total_rate = sum(rates.values(), Decimal('0'))
    line.rate_per_night = (line.total_rate / len(rates)).quantize(CENT, ROUND_HALF_UP) if rates else Decimal('0')


def book_room(reservation, room_type, nightly=None, rate=None, **fields):
    """
    Add a room to a booking: at the hotel's prices (``nightly`` from
    PricingService.price_stay) or at one agreed ``rate`` per night. The booking's total
    is updated.
    """
    nights = (reservation.check_out_date - reservation.check_in_date).days
    line = ReservationRoom.objects.create(
        reservation=reservation, room_type=room_type, rate_per_night=rate or 0, total_rate=(rate or 0) * nights,
        **{'adults': reservation.adults, 'children': reservation.children, **fields})
    if rate is None:
        _store(line, {night['date']: night['rate'] for night in nightly or ()})
        line.save(update_fields=['total_rate', 'rate_per_night'])
    reservation.total_amount = sum((x.total_rate for x in reservation.rooms.all()), Decimal('0'))
    reservation.save(update_fields=['total_amount'])
    return line


def _price_nights(line, start, end):
    """Prices of nights that were not agreed yet, for a guest who keeps the room."""
    nightly, _plan = PricingService.price_stay(
        line.priced_as or line.room_type, start, end, line.adults, line.children, line.reservation.rate_plan, ignore_closed=True)
    return {night['date']: night['rate'] for night in nightly}


def change_dates(reservation):
    """
    New dates: every night already agreed keeps its price, new nights are priced by the
    hotel's rates (or at the line's one agreed rate). Updates the booking's total.
    """
    start, end = reservation.check_in_date, reservation.check_out_date
    days = [start + timedelta(days=i) for i in range((end - start).days)]
    lines = list(reservation.rooms.all())
    for line in lines:
        agreed = {detail.date: detail.rate for detail in line.rate_details.all()}
        if not agreed:
            line.total_rate = line.rate_per_night * len(days)
        else:
            rates = {day: agreed[day] for day in days if day in agreed}
            if len(rates) < len(days):
                try:
                    priced = _price_nights(line, start, end)
                except PricingError:   # the hotel has no price any more: the last agreed one
                    priced = dict.fromkeys(days, agreed[max(agreed)])
                rates = {day: rates.get(day, priced[day]) for day in days}
            _store(line, rates)
        line.save(update_fields=['total_rate', 'rate_per_night'])
    if lines:
        reservation.total_amount = sum((line.total_rate for line in lines), Decimal('0'))
        reservation.save(update_fields=['total_amount'])


def put_in_room(line, room):
    """
    The guest of this line is in ``room``. A room of another type is counted as used of its
    own type; the price stays that of the type the guest booked.
    """
    if room.room_type_id != line.room_type_id:
        line.priced_as_id = line.priced_as_id or line.room_type_id
        if line.priced_as_id == room.room_type_id:
            line.priced_as_id = None
        if line.reservation.group_id:   # his group used up a room of the type he booked, not of this one
            booked = line.group_type_id or line.room_type_id
            line.group_type_id = None if booked == room.room_type_id else booked
        line.room_type_id = room.room_type_id
    line.room = room
    line.save(update_fields=['room', 'room_type', 'priced_as', 'group_type'])


def reprice_nights(line, rates):
    """
    Agree other prices for some nights of the stay ({date: rate}); the rest keeps its price.
    The room type the guest is in is the one he pays for from now on.
    """
    reservation = line.reservation
    start, end = reservation.check_in_date, reservation.check_out_date
    agreed = {detail.date: detail.rate for detail in line.rate_details.all()}
    days = [start + timedelta(days=i) for i in range((end - start).days)]
    nights = {day: rates.get(day, agreed.get(day, line.rate_per_night)) for day in days}
    line.rate_details.all().delete()
    _store(line, nights)
    line.priced_as = None
    line.save(update_fields=['total_rate', 'rate_per_night', 'priced_as'])
    reservation.total_amount = sum((x.total_rate for x in reservation.rooms.all()), Decimal('0'))
    reservation.save(update_fields=['total_amount'])


def night_rate(line, night):
    """What to charge for one night of a booked room."""
    agreed = {detail.date: detail.rate for detail in line.rate_details.all()}
    if not agreed:
        return line.rate_per_night or Decimal('0')
    if night in agreed:
        return agreed[night]
    # the guest came earlier or stays longer than booked
    try:
        return _price_nights(line, night, night + timedelta(days=1))[night]
    except PricingError:
        return agreed[max(agreed)]
