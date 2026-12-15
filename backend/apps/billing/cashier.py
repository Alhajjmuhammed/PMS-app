"""
Cashier shifts: the money one person took between opening and closing a shift.

Only money recorded by that person counts: payments and refunds on folios, and what
companies pay on their accounts. Restaurant orders paid at the till carry no payment
record, so they are not part of it. Nobody has to open a shift to take a payment.
"""
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from apps.core.money import property_currency

from .exchange import current_rate
from .models import CompanySettlement, Payment
from .reporting import count_by_currency


def shift_payments(shift, end_time=None):
    """
    Completed payments taken by this shift's cashier during the shift, on
    folios of the shift's property (the reservation's hotel; for folios with
    no reservation, the guest's home property).
    """
    end_time = end_time or shift.shift_end or timezone.now()
    return Payment.objects.filter(
        Q(folio__reservation__hotel_id=shift.property_id)
        | Q(folio__reservation__isnull=True, folio__guest__home_property_id=shift.property_id),
        received_by_id=shift.user_id,
        status=Payment.Status.COMPLETED,
        payment_date__gte=shift.shift_start,
        payment_date__lte=end_time,
    )


def shift_settlements(shift, end_time=None):
    """What companies paid on their accounts to this cashier during the shift."""
    end_time = end_time or shift.shift_end or timezone.now()
    return CompanySettlement.objects.filter(
        account__property_id=shift.property_id, received_by_id=shift.user_id, status=Payment.Status.COMPLETED,
        payment_date__gte=shift.shift_start, payment_date__lte=end_time,
    )


def shift_by_currency(shift, end_time=None):
    """One row per currency received (apps/billing/reporting.count_by_currency), the hotel's own first."""
    return count_by_currency(property_currency(shift.property), shift_payments(shift, end_time),
                             shift_settlements(shift, end_time))


def set_shift_totals(shift, end_time=None):
    """
    Fill in what the shift received: the totals in the property's currency, and for
    every other currency the money itself. Returns the rows.
    """
    rows = shift_by_currency(shift, end_time)
    shift.total_cash_received, shift.total_card_received, shift.total_mobile_received = (
        sum((Decimal(row[f'{kind}_base']) for row in rows), Decimal('0')) for kind in ('cash', 'card', 'mobile'))
    keys = [f'{kind}{base}' for kind in ('cash', 'card', 'mobile') for base in ('', '_base')]
    others = {code: {**data, **dict.fromkeys(keys, '0.00')} for code, data in shift.other_currencies.items()}
    for row in rows[1:]:
        others.setdefault(row['currency'], {'opening': '0.00'}).update({k: row[k] for k in keys})
    shift.other_currencies = others
    return rows


def count_other_drawers(shift, counted):
    """
    The counted cash of every other currency in the drawer. Returns the currencies that
    were not counted although there must be money of them.
    """
    missing = []
    for code in sorted(set(shift.other_currencies) | set(counted)):
        data = shift.other_currencies.setdefault(code, {'opening': '0.00'})
        expected = Decimal(data['opening']) + Decimal(data.get('cash', '0'))
        if code not in counted:
            if expected:
                missing.append(code)
                continue
            counted = {**counted, code: Decimal('0')}
        data.update(closing=f'{counted[code]:.2f}', variance=f'{counted[code] - expected:.2f}')
    return missing


def accepted_currencies(prop):
    """Other currencies the hotel takes now."""
    rate = current_rate(prop)
    return {rate.second_currency} if rate else set()


def drawer(shift):
    """
    The cash per currency, the hotel's own first: what was there at the start, what came
    in (refunds taken off), what must be there, what was counted and the difference. An
    open shift is worked out up to now (nothing is saved).
    """
    is_open = shift.shift_end is None
    if is_open:
        set_shift_totals(shift)
    expected = shift.expected_cash()
    rows = [(property_currency(shift.property), shift.opening_balance, expected, shift.closing_balance,
             None if is_open else shift.variance)]
    others = dict(shift.other_currencies)
    if is_open:   # may have been forgotten at the start, so it can still be counted
        for code in accepted_currencies(shift.property):
            others.setdefault(code, {'opening': '0.00'})
    for code, data in sorted(others.items()):
        opening = Decimal(data['opening'])
        rows.append((code, opening, opening + Decimal(data.get('cash', '0')), data.get('closing'), data.get('variance')))
    return [{
        'currency': code, 'opening': f'{opening:.2f}', 'received': f'{must - opening:.2f}', 'expected': f'{must:.2f}',
        'counted': None if counted is None else f'{Decimal(counted):.2f}',
        'difference': None if difference is None else f'{Decimal(difference):.2f}',
    } for code, opening, must, counted, difference in rows]
