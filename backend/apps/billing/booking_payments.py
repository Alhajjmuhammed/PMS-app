"""
One payment of a guest for all rooms of a booking: shared out over the open bills, in the
order of the rooms, never more on a bill than it has open. Each bill gets a payment line
of its own through ``take_payment``, so every rule of a single payment holds (shift, method,
reference, exchange rate, company account), and it is voided or refunded per bill.
"""
from decimal import Decimal

from django.db import transaction

from apps.core.money import format_money, property_currency
from apps.reservations.bookings import open_bills

from .exchange import current_rate, folio_due, to_second
from .models import Folio, Payment
from .payments import PaymentError, check_reference, check_whole_units, method_label, rate_in_force, take_payment, to_cents

ZERO = Decimal('0')


def bills_due(booking, second=False):
    """[(folio, amount to pay)] in the hotel's currency, or in its second one."""
    bills = open_bills(booking)
    rate = current_rate(booking.hotel) if second else None
    if rate is not None:
        bills = [(folio, to_second(due, rate)) for folio, due in bills]
        bills = [(folio, due) for folio, due in bills if due > 0]
    return bills


def total_due(booking, second=False):
    return sum((due for _folio, due in bills_due(booking, second)), ZERO)


@transaction.atomic
def pay_for_all_rooms(booking, *, amount, method, reference='', currency='', rate_id=None, notes='', user=None,
                      key=None, **details):
    """
    Returns the payments made. ``amount`` is in ``currency`` (the hotel's own unless it is
    its second one, with the ``rate_id`` the person saw). Raises PaymentError.
    """
    if method == Payment.PaymentMethod.LOYALTY_POINTS:
        raise PaymentError('Loyalty points are used on one bill at a time. Open the bill of the room.', 'ONE_BILL_ONLY')
    check_reference(method, (reference or '').strip())   # before the booking code is put in its place
    mine = list(Folio.objects.filter(reservation__booking=booking).values_list('pk', flat=True))
    list(Folio.objects.select_for_update(no_key=True).filter(pk__in=mine).order_by('pk').values_list('pk', flat=True))
    own = property_currency(booking.hotel)
    currency = (currency or '').strip().upper() or own
    amount = to_cents(amount)
    check_whole_units(amount, currency)
    if currency != own:
        first = next((folio for folio, _due in open_bills(booking)), None)
        if first is not None:
            rate_in_force(first, currency, rate_id)
    bills = bills_due(booking, second=currency != own)
    total = sum((due for _folio, due in bills), ZERO)
    if total <= 0:
        raise PaymentError('There is nothing to pay on the bills of this booking.', 'NOTHING_TO_PAY', 409)
    if amount > total:
        raise PaymentError(f'The open bills of this booking are {format_money(total, currency)} together. '
                           'Enter that amount or less.', 'MORE_THAN_BALANCE', 409, field='amount', balance=f'{total:.2f}')

    note = f'Booking {booking.code}: {format_money(amount, currency)} {method_label(method)} for all rooms'
    notes = f'{notes.strip()} ({note})' if (notes or '').strip() else note
    payments, left = [], amount
    for folio, due in bills:
        part = min(left, due)
        if part <= 0:
            break
        payments.append(take_payment(
            folio, amount=part, method=method, reference=(reference or '').strip() or booking.code,
            notes=notes, user=user, key=key, currency='' if currency == own else currency, rate_id=rate_id, **details))
        left -= part
    return payments


def rest_due(booking):
    return sum((folio_due(folio) for folio, _due in open_bills(booking)), ZERO)
