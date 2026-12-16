"""
Changing a hotel's currency. Nothing is converted: every price, bill and payment that is
already there keeps its number and only gets the new sign. That is right for a hotel that
priced in shillings while the setting still said USD, and wrong for every other one. So
the change is
  - free while there is no amount yet,
  - refused where the stored amounts certainly are in the present currency,
  - asked about, with real amounts of the hotel, in every other case.
"""
from django.db import transaction

from apps.core.money import format_money, property_currency

# A room costs tens or hundreds of the first, and thousands of the second. Only used to
# point at settings that look wrong, never to decide anything.
STRONG = frozenset('USD EUR GBP AUD CAD SGD AED SAR MYR'.split())
WEAK = frozenset('TZS UGX RWF BIF'.split())


class CurrencyRefused(Exception):
    def __init__(self, message, code, data=None):
        super().__init__(message)
        self.code, self.data = code, data or {}


def room_prices(prop, limit=3):
    """[(room type, price)], the cheapest, the dearest and some between."""
    rows = list(prop.room_types.filter(base_rate__gt=0).order_by('base_rate', 'id').values_list('name', 'base_rate'))
    if len(rows) > limit:
        step = (len(rows) - 1) / (limit - 1)
        rows = [rows[round(i * step)] for i in range(limit)]
    return rows


def looks_wrong(currency, prices):
    """'' or why these room prices do not fit the currency."""
    amounts = [p for _name, p in prices]
    if amounts and currency in STRONG and max(amounts) >= 5000:
        return f'a room for {format_money(max(amounts), currency)}: are these shillings?'
    if amounts and currency in WEAK and max(amounts) < 2000:
        return f'a room for {format_money(max(amounts), currency)}: is this another currency?'
    return ''


def _room_limit(prop):
    """What restaurants may charge to one room, or None."""
    from apps.poslink.models import LinkSettings
    return LinkSettings.objects.filter(property=prop).values_list('stay_limit', flat=True).first()


def examples(prop, new):
    """Amounts of this hotel as they read now and as they would read: [{kind, name, before, after}]"""
    from apps.billing.models import Folio, Payment
    from apps.billing.reporting import _of_property
    old, rows = property_currency(prop), []

    def add(kind, name, amount):
        rows.append({'kind': kind, 'name': name, 'before': format_money(amount, old), 'after': format_money(amount, new)})

    for name, price in room_prices(prop):
        add('room', name, price)
    if (limit := _room_limit(prop)) is not None:
        add('limit', '', limit)
    folios = Folio.objects.filter(_of_property(prop, '')).exclude(total_charges=0)
    bill = folios.filter(status=Folio.Status.OPEN).order_by('-id').first() or folios.order_by('-id').first()
    if bill:
        add('bill', bill.folio_number, bill.total_charges + bill.total_taxes)
    paid = Payment.objects.filter(_of_property(prop), status=Payment.Status.COMPLETED, amount__gt=0).order_by('-id').first()
    if paid:
        add('payment', paid.payment_number, paid.amount)
    return rows


def counts(prop):
    from apps.billing.models import Folio, Payment
    from apps.billing.reporting import _of_property
    from apps.reservations.models import Reservation
    return {
        'bookings': Reservation.objects.filter(hotel=prop).count(),
        'open_bills': Folio.objects.filter(_of_property(prop, ''), status=Folio.Status.OPEN).count(),
        'payments': Payment.objects.filter(_of_property(prop)).count(),
    }


def has_amounts(prop):
    from apps.guests.models import LoyaltyProgram
    from apps.payroll.models import SalaryChange
    from apps.rates.models import DateRate, RoomRate
    return bool(
        room_prices(prop) or _room_limit(prop) is not None or any(counts(prop).values()) 
        or LoyaltyProgram.objects.filter(property=prop).exclude(point_value=None, spend_per_point=None).exists()
        or RoomRate.objects.filter(room_type__hotel=prop).exists()
        or DateRate.objects.filter(room_type__hotel=prop).exists()
        or SalaryChange.objects.filter(employee__property=prop).exists())


def check_change(prop, new, confirmed=False):
    """Raises CurrencyRefused when the currency cannot be changed to ``new``, or not yet."""
    from apps.billing.models import CashierShift, Payment
    from apps.billing.reporting import _of_property
    from apps.payroll.models import PayRun
    from apps.poslink.models import RoomCharge
    old = property_currency(prop)
    if not old or old == new:
        return
    if PayRun.objects.filter(property=prop, currency=old).exists():
        raise CurrencyRefused(
            f'The currency cannot be changed: there are payslips in {old}.', 'currency_in_use')
    if RoomCharge.objects.filter(link__property=prop, currency_posted=old).exists():
        # Easyfix confirmed the restaurant's real prices in this currency before the first charge
        raise CurrencyRefused(
            f'The currency cannot be changed: a restaurant has charged rooms in {old}.', 'currency_in_use')
    if Payment.objects.filter(_of_property(prop)).exclude(received_currency='').exists():
        raise CurrencyRefused(
            f'The currency cannot be changed: amounts were converted to {old} at an exchange rate, so the bills '
            f'really are in {old}.', 'currency_in_use')
    if CashierShift.objects.filter(property=prop, shift_end__isnull=True).exists():
        raise CurrencyRefused('Close all cashier shifts first, then change the currency.', 'currency_open_shift')
    if not confirmed and has_amounts(prop):
        raise CurrencyRefused(
            f'Amounts are not converted: every price, bill and payment keeps its number and becomes {new}.',
            'confirm_currency', {'from': old, 'to': new, 'examples': examples(prop, new), 'counts': counts(prop)})


@transaction.atomic
def prepare_change(prop, new, user=None, confirmed=False):
    """
    Before ``new`` is saved: checks, and ends the exchange rate. A rate belongs to the old
    currency; without the entry it would be in force again when the old currency comes back.
    """
    from apps.billing.exchange import set_rate
    list(type(prop).objects.select_for_update(no_key=True).filter(pk=prop.pk).values_list('pk', flat=True))
    check_change(prop, new, confirmed)
    if property_currency(prop) != new:
        set_rate(prop, second_currency='', user=user)
        prop.taxes.exclude(own_rate=None).update(own_rate=None)   # was a rate to the old currency
