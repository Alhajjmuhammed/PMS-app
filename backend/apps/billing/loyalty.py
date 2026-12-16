"""
Loyalty points: earned at check-out, and used to pay a bill.

Earning: only when the program says for how much money a guest gets one point
(LoyaltyProgram.spend_per_point) and only for guests who joined (Guest.loyalty_number).
Counted is the money received on the bills of the stay when the guest checks out, what is
owed back to him taken off; points, vouchers and what a company pays give none.

Only when the hotel said what a point is worth (LoyaltyProgram.point_value of an
active program) and the guest has enough of them. The points are taken in the same
transaction as the payment, and given back when the payment is voided or refunded.
"""
import secrets
from decimal import ROUND_CEILING, Decimal

from django.db import IntegrityError, transaction

from apps.guests.models import Guest, LoyaltyProgram, LoyaltyTier, LoyaltyTransaction

from .exchange import folio_due
from .models import Payment
from .payments import PaymentError


def paying_program(prop):
    """The program that says what a point is worth at this hotel, or None."""
    from api.perms import module_on
    if prop is None or not module_on(prop, 'loyalty'):
        return None
    return LoyaltyProgram.objects.filter(property=prop, is_active=True, point_value__gt=0).order_by('id').first()


def lock_programs(prop):
    """Only one program of a hotel can be on: whoever changes that waits here for the others."""
    list(type(prop).objects.select_for_update(no_key=True).filter(pk=prop.pk).values_list('pk', flat=True))


def active_program(prop):
    """The program in use at this hotel, or None (the first one, where an old hotel has several on)."""
    from api.perms import module_on
    if prop is None or not module_on(prop, 'loyalty'):
        return None
    active = LoyaltyProgram.objects.filter(property=prop, is_active=True).order_by('id')
    return active.filter(point_value__gt=0).first() or active.first()


def level_of(program, points):
    """The highest level of the program these points reach, or None."""
    if program is None:
        return None
    return LoyaltyTier.objects.filter(program=program, min_points__lte=points).order_by('-min_points', 'pk').first()


def members(prop):
    """Guests with a loyalty number or points: what is lost when the last program is deleted."""
    from django.db.models import Q
    return Guest.objects.filter(home_property=prop).filter(
        Q(loyalty_points__gt=0) | (Q(loyalty_number__isnull=False) & ~Q(loyalty_number='')))


@transaction.atomic
def join(guest, number=''):
    """Give the guest a loyalty number (a card's, or a new one). Joined already: nothing changes."""
    guest = Guest.objects.select_for_update(no_key=True).get(pk=guest.pk)
    if guest.loyalty_number:
        return guest
    if active_program(guest.home_property) is None:
        raise PaymentError('Switch a loyalty program on first.', 'NO_PROGRAM', 409)
    for _attempt in range(10):
        guest.loyalty_number = number or f'{guest.home_property.code}-{secrets.randbelow(900000) + 100000}'
        try:
            with transaction.atomic():
                guest.save(update_fields=['loyalty_number', 'updated_at'])
            return guest
        except IntegrityError:
            if number:
                break
    raise PaymentError('This loyalty number is used already.', 'NUMBER_USED', field='loyalty_number')


@transaction.atomic
def change_points(guest, points, kind, text, reference='', user=None, code='NOT_ENOUGH_POINTS'):
    """Add (or with minus take) points, with a line in the guest's history."""
    guest = Guest.objects.select_for_update(no_key=True).get(pk=guest.pk)
    left = guest.loyalty_points + points
    if left < 0:
        raise PaymentError(f'The guest has {guest.loyalty_points} points; {-points} are needed.', code,
                           points=guest.loyalty_points, needed=-points)
    guest.loyalty_points = left
    guest.save(update_fields=['loyalty_points'])
    return LoyaltyTransaction.objects.create(guest=guest, transaction_type=kind, points=points, description=text[:200],
                                             reference=reference, balance_after=left, created_by=user)


def earn_at_check_out(reservation, folios, user=None):
    """
    The points of a stay that ends now; returns how many. Called once, in the transaction
    of the check-out, with the folios locked.
    """
    guest = reservation.guest
    program = active_program(reservation.hotel)
    if (program is None or not program.spend_per_point or not guest.loyalty_number
            or guest.home_property_id != reservation.hotel_id):
        return 0
    spent = Decimal('0')
    for folio in folios:
        paid = sum((p.amount for p in Payment.objects.filter(folio=folio, status=Payment.Status.COMPLETED).exclude(
            payment_method__in=Payment.NOT_MONEY)), Decimal('0'))
        spent += max(min(paid, folio.total_charges + folio.total_taxes), Decimal('0'))
    points = int(spent // program.spend_per_point)
    if points > 0:
        change_points(guest, points, 'EARN', f'Points of the stay {reservation.confirmation_number}',
                      reservation.confirmation_number, user)
    return points


def check_worth(spend_per_point, point_value):
    """A point must be worth less than what is paid to get it (a zero too many is easily typed)."""
    if spend_per_point and point_value and point_value >= spend_per_point:
        raise PaymentError('A point must be worth less than the money a guest pays to get it.', 'POINT_TOO_DEAR',
                           field='point_value')


@transaction.atomic
def set_point_value(prop, value):
    """
    What one point pays at this hotel (None: points cannot pay a bill). Kept on the
    loyalty program; a hotel without one gets a program. Returns (before, after).
    """
    lock_programs(prop)
    active = LoyaltyProgram.objects.filter(property=prop, is_active=True).order_by('id')
    paying = active.filter(point_value__gt=0).first()
    before = paying.point_value if paying else None
    if value is None:
        active.update(point_value=None)
        return before, None
    program = paying or active.first() or LoyaltyProgram(property=prop, name='Loyalty points')
    check_worth(program.spend_per_point, value)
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


def take_points(folio, points, text, payment, user=None):
    change_points(folio.guest, -points, 'REDEEM', text, payment.payment_number, user)


def give_back_points(folio, points, text, payment, user=None):
    change_points(folio.guest, points, 'ADJUST', text, payment.payment_number, user)
