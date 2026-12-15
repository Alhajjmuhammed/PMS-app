"""
Paying a bill with loyalty points.

Only when the hotel said what a point is worth (LoyaltyProgram.point_value of an
active program) and the guest has enough of them. The points are taken in the same
transaction as the payment, and given back when the payment is voided or refunded.
"""
from decimal import ROUND_CEILING, Decimal

from django.db import transaction

from apps.guests.models import Guest, LoyaltyProgram, LoyaltyTransaction

from .exchange import folio_due
from .payments import PaymentError


def paying_program(prop):
    """The program that says what a point is worth at this hotel, or None."""
    from api.perms import module_on
    if prop is None or not module_on(prop, 'loyalty'):
        return None
    return LoyaltyProgram.objects.filter(property=prop, is_active=True, point_value__gt=0).order_by('id').first()


@transaction.atomic
def set_point_value(prop, value):
    """
    What one point pays at this hotel (None: points cannot pay a bill). Kept on the
    loyalty program; a hotel without one gets a program. Returns (before, after).
    """
    list(type(prop).objects.select_for_update(no_key=True).filter(pk=prop.pk).values_list('pk', flat=True))
    active = LoyaltyProgram.objects.filter(property=prop, is_active=True).order_by('id')
    paying = active.filter(point_value__gt=0).first()
    before = paying.point_value if paying else None
    if value is None:
        active.update(point_value=None)
        return before, None
    program = paying or active.first() or LoyaltyProgram(property=prop, name='Loyalty points')
    program.point_value = value
    program.save()
    return before, value


def points_info(folio):
    """What the payment form needs: {'available', 'reason', 'points', 'point_value', 'max_amount'}."""
    prop = folio.hotel
    program = paying_program(prop)
    points = folio.guest.loyalty_points
    info = {'available': False, 'reason': '', 'points': points, 'point_value': None, 'max_amount': '0.00'}
    if program is None:
        info['reason'] = 'The value of a loyalty point is not set for this hotel, so points cannot pay a bill.'
        return info
    info['point_value'] = str(program.point_value)
    if folio.guest.home_property_id != prop.pk:
        info['reason'] = 'This guest is not in the loyalty program of this hotel.'
    elif points <= 0:
        info['reason'] = 'This guest has no loyalty points.'
    else:
        info['available'] = True
        info['max_amount'] = f"{min(points * program.point_value, max(folio_due(folio), Decimal('0'))):.2f}"
    return info


def points_for(folio, amount):
    """How many points pay ``amount`` (part of a point counts as a whole one)."""
    info = points_info(folio)
    if not info['available']:
        raise PaymentError(info['reason'], 'LOYALTY_NOT_AVAILABLE')
    return int((amount / Decimal(info['point_value'])).to_integral_value(rounding=ROUND_CEILING))


def _move(folio, points, kind, text, payment):
    guest = Guest.objects.select_for_update(no_key=True).get(pk=folio.guest_id)
    left = guest.loyalty_points + points
    if left < 0:
        raise PaymentError(f'The guest has {guest.loyalty_points} points; {-points} are needed.',
                           'NOT_ENOUGH_POINTS', points=guest.loyalty_points, needed=-points)
    guest.loyalty_points = left
    guest.save(update_fields=['loyalty_points'])
    LoyaltyTransaction.objects.create(guest=guest, transaction_type=kind, points=points, description=text[:200],
                                      reference=payment.payment_number, balance_after=left)


def take_points(folio, points, text, payment):
    _move(folio, -points, 'REDEEM', text, payment)


def give_back_points(folio, points, text, payment):
    _move(folio, points, 'ADJUST', text, payment)
