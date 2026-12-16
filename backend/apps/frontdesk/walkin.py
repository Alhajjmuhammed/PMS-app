"""
A guest at the desk without a booking: price, room, booking, bill and payment in one go.

``walk_in`` does everything in one transaction, so a guest is either in the room with a
bill or nothing happened at all. The booking is an ordinary one (source WALK_IN): the
night audit, changes and check-out know no difference.
"""
from datetime import timedelta
from decimal import Decimal

from django.db import transaction

from apps.billing.models import Payment
from apps.core.business_date import property_today
from apps.core.money import property_currency
from apps.guests.models import Guest
from apps.guests.phone import with_phone
from apps.rates.services import PricingError, PricingService
from apps.reservations.models import Reservation
from apps.reservations.pricing import book_room
from apps.reservations.services import AvailabilityService
from apps.rooms.models import Room, RoomType

from .models import WalkIn
from .services import CLEAN, FrontDeskError, check_in_guest, free_rooms

ZERO = Decimal('0')
MAX_NIGHTS = 365


def _price(room_type, start, end, adults, children, rate=None):
    """({'nights', 'subtotal', 'tax', 'total'}, nightly or None, rate plan). Raises PricingError."""
    nightly = plan = None
    if rate is None:
        nightly, plan = PricingService.price_stay(room_type, start, end, adults, children)
        rates = [night['rate'] for night in nightly]
    else:
        rates = [rate] * (end - start).days
    subtotal = sum(rates, ZERO)
    tax = PricingService.room_tax(room_type.hotel, rates, [(adults, children)] * len(rates))
    return {
        'nights': [{'date': start + timedelta(days=i), 'rate': f'{r:.2f}'} for i, r in enumerate(rates)],
        'subtotal': f'{subtotal:.2f}', 'tax': f'{tax:.2f}', 'total': f'{subtotal + tax:.2f}',
    }, nightly, plan


def payment_choices(hotel):
    """How a walk-in guest can pay at once: money only (points and company accounts pay what is owed, not ahead)."""
    return [{'value': value, 'label': str(label), 'available': True, 'reason': '',
             'reference_required': value in Payment.REFERENCE_REQUIRED, 'second_currency': True}
            for value, label in Payment.PaymentMethod.choices if value not in Payment.NOT_MONEY]


def walk_in_choices(hotel, nights, adults, children, rate=None):
    """
    Every room type a guest could have from today for this many nights: its price, how many
    are free, and the free rooms. Changes nothing.
    """
    from api.perms import module_on
    from apps.billing.exchange import second_currency
    today = property_today(hotel)
    until = today + timedelta(days=nights)
    rooms = {}
    for room in free_rooms(hotel, until):
        rooms.setdefault(room.room_type_id, []).append(
            {'id': room.pk, 'room_number': room.room_number, 'clean': room.status in CLEAN})
    types = []
    for room_type in RoomType.objects.filter(hotel=hotel, is_active=True).select_related('hotel').order_by(
            'sort_order', 'name'):
        row = {'id': room_type.pk, 'name': room_type.name, 'max_occupancy': room_type.max_occupancy,
               'free': AvailabilityService.room_type_free_count(hotel.pk, room_type.pk, today, until),
               'rooms': rooms.get(room_type.pk, []), 'price': None, 'no_price': '', 'second_currency': None}
        try:
            row['price'], _nightly, _plan = _price(room_type, today, until, adults, children, rate)
            row['second_currency'] = second_currency(hotel, balance=Decimal(row['price']['total']))
        except PricingError as e:
            row['no_price'] = str(e)
        types.append(row)
    return {'check_in_date': today, 'check_out_date': until, 'currency': property_currency(hotel), 'types': types,
            'billing': module_on(hotel, 'billing'), 'methods': payment_choices(hotel)}


def _guest(hotel, guest_id, new_guest, same_phone_ok):
    """The guest chosen, or a new one. A known phone number is a question, not a second record."""
    mine = Guest.objects.filter(home_property=hotel)
    if guest_id:
        guest = mine.filter(pk=guest_id).first()
        if guest is None:
            raise FrontDeskError('Guest not found', 'NOT_FOUND', 404)
        return guest
    known = list(with_phone(mine, new_guest['phone'])[:5])
    if known and not same_phone_ok:
        raise FrontDeskError(
            'There is already a guest with this phone number. Choose the guest, or confirm that this is somebody else.',
            'GUEST_KNOWN', 409, matches=[{'id': g.pk, 'first_name': g.first_name, 'last_name': g.last_name,
                                          'phone': g.phone, 'is_blacklisted': g.is_blacklisted} for g in known])
    return Guest.objects.create(home_property=hotel, **new_guest)


@transaction.atomic
def walk_in(hotel, user, *, room_id, nights, adults, children, guest_id=None, new_guest=None, same_phone_ok=False,
            rate=None, expected_total=None, dirty_ok=False, id_type='', id_number='', notes='', payment=None):
    """
    Check a guest in who just came to the desk. Returns (CheckIn, Folio or None, Payment or None).

    ``rate``: a price per night agreed at the desk; without it every night has the hotel's
    price. ``expected_total``: the total with tax the guest was told; with another one now
    nothing is done. ``payment``: arguments of take_payment.
    """
    today = property_today(hotel)
    until = today + timedelta(days=nights)
    type_id = Room.objects.filter(pk=room_id, hotel=hotel).values_list('room_type_id', flat=True).first()
    # the same lock as every new booking: two of them cannot take the last room of a type
    room_type = RoomType.objects.select_for_update(no_key=True).filter(pk=type_id, hotel=hotel).first()
    if room_type is None:
        raise FrontDeskError('Room not found', 'NOT_FOUND', 404)
    if AvailabilityService.room_type_free_count(hotel.pk, room_type.pk, today, until) < 1:
        raise FrontDeskError(f'No {room_type.name} rooms available for {today.isoformat()} to {until.isoformat()}.',
                             'NO_AVAILABILITY', 409, available=0)
    try:
        price, nightly, plan = _price(room_type, today, until, adults, children, rate)
    except PricingError as e:
        raise FrontDeskError(f'{e}. Type the price per night that was agreed, or set a price for this room type.', e.code)
    if expected_total is not None and Decimal(price['total']) != expected_total:
        raise FrontDeskError('The price has changed. Check the new price and save again.', 'PRICE_CHANGED', 409,
                             total=price['total'])

    guest = _guest(hotel, guest_id, new_guest, same_phone_ok)
    if id_number and not guest.id_number:
        guest.id_type, guest.id_number = id_type, id_number
        guest.save(update_fields=['id_type', 'id_number', 'updated_at'])
    reservation = Reservation.objects.create(
        hotel=hotel, guest=guest, check_in_date=today, check_out_date=until, adults=adults, children=children,
        status=Reservation.Status.CONFIRMED, source=Reservation.Source.WALK_IN, internal_notes=notes,
        rate_plan=plan, created_by=user)
    book_room(reservation, room_type, nightly=nightly, rate=rate)
    WalkIn.objects.create(
        property=hotel, first_name=guest.first_name, last_name=guest.last_name, email=guest.email, phone=guest.phone,
        room_type=room_type, check_in_date=today, check_out_date=until, adults=adults, children=children,
        rate_per_night=reservation.rooms.get().rate_per_night, is_converted=True, reservation=reservation,
        notes=notes, created_by=user)

    room = Room.objects.select_for_update(no_key=True).get(pk=room_id)
    if room.status == 'VD' and not dirty_ok:
        raise FrontDeskError('This room is not clean yet. Choose a clean room, or confirm that the guest may go in.',
                             'ROOM_NOT_CLEAN', 409)
    check_in, folio = check_in_guest(reservation.pk, room_id, user, id_type=id_type, id_number=id_number, notes=notes)
    paid = None
    if payment:
        from apps.billing.payments import take_payment
        if folio is None:
            raise FrontDeskError('The hotel has no billing module, so no payment can be recorded here.', 'NO_BILLING')
        if payment['method'] in Payment.NOT_MONEY:
            raise FrontDeskError('Points, vouchers and company accounts are entered on the bill after the check-in.',
                                 'METHOD')
        paid = take_payment(folio, user=user, stay_total=Decimal(price['total']), **payment)
        folio.refresh_from_db()
    return check_in, folio, paid
