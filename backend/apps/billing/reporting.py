"""
The day's money figures, used by both night audits, the dashboards and the reports so
that they all count the same way:

  revenue         charge lines of the day (discounts are negative lines)
  money received  completed payments of the day in money: refunds count as less,
                  voided payments not at all, and bills put on a company account,
                  vouchers and loyalty points are not money. What a company pays on its
                  account is money received the day it pays.
"""
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db.models import Q, Sum
from django.db.models.functions import TruncDate

from apps.core.business_date import property_tz
from apps.core.money import property_currency

from .models import RESTAURANT_CATEGORY, CompanySettlement, FolioCharge, Payment


def _of_property(prop, prefix='folio__'):
    if prop is None:
        return Q()
    return (Q(**{f'{prefix}reservation__hotel': prop})
            | Q(**{f'{prefix}reservation__isnull': True, f'{prefix}guest__home_property': prop}))


def day_bounds(prop, start, end):
    """[first moment of start, first moment after end) in the hotel's own time."""
    tz = property_tz(prop)
    return (datetime.combine(start, time.min, tzinfo=tz),
            datetime.combine(end + timedelta(days=1), time.min, tzinfo=tz))


def money_payments(prop, start, end):
    """Payments and refunds in money between two dates (both included)."""
    first, after = day_bounds(prop, start, end)
    return Payment.objects.filter(
        _of_property(prop), status=Payment.Status.COMPLETED, payment_date__gte=first, payment_date__lt=after,
    ).exclude(payment_method__in=Payment.NOT_MONEY)


def company_money(prop, start, end):
    """What companies paid on their accounts between two dates (both included)."""
    first, after = day_bounds(prop, start, end)
    found = CompanySettlement.objects.filter(
        status=Payment.Status.COMPLETED, payment_date__gte=first, payment_date__lt=after)
    return found if prop is None else found.filter(account__property=prop)


def received_by_date(prop, start, end):
    """{date: money received that day}."""
    out = {}
    tz = property_tz(prop)
    for source in (money_payments(prop, start, end), company_money(prop, start, end)):
        rows = source.order_by().annotate(day=TruncDate('payment_date', tzinfo=tz)).values('day').annotate(
            total=Sum('amount'))
        for row in rows:
            out[row['day']] = out.get(row['day'], Decimal('0')) + (row['total'] or Decimal('0'))
    return out


def received_total(prop, start, end=None):
    return sum(received_by_date(prop, start, end or start).values(), Decimal('0'))


KINDS = {'CASH': 'cash', 'CREDIT_CARD': 'card', 'DEBIT_CARD': 'card', 'BANK_TRANSFER': 'bank',
         **dict.fromkeys(Payment.MOBILE_MONEY, 'mobile')}


def count_by_currency(base, payments, settlements):
    """
    Money as it was received, one row per currency, the property's own (``base``) first:
      {'currency', 'cash', 'card', 'bank', 'mobile', 'amount', 'base_amount', 'cash_base', ...}
    ``amount`` is in the row's currency, the ``..base`` figures are what it paid in the
    property's currency: the base_amount of all rows together is the money received.
    """
    rows = {}

    def add(currency, method, received, value):
        row = rows.setdefault(currency, {
            k: Decimal('0') for kind in ('cash', 'card', 'bank', 'mobile') for k in (kind, f'{kind}_base')})
        kind = KINDS.get(method, 'bank')
        row[kind] += received or Decimal('0')
        row[f'{kind}_base'] += value or Decimal('0')

    add(base, 'CASH', None, None)   # there is always a row for the hotel's own currency
    sums = payments.exclude(payment_method__in=Payment.NOT_MONEY).order_by().values(
        'payment_method', 'received_currency').annotate(value=Sum('amount'), received=Sum('received_amount'))
    for s in sums:
        own = not s['received_currency'] or s['received_currency'] == base
        add(s['received_currency'] or base, s['payment_method'], s['value'] if own else s['received'], s['value'])
    for s in settlements.order_by().values('payment_method').annotate(value=Sum('amount')):
        add(base, s['payment_method'], s['value'], s['value'])
    return [{
        'currency': currency, **{k: f'{v:.2f}' for k, v in row.items()},
        'amount': f"{row['cash'] + row['card'] + row['bank'] + row['mobile']:.2f}",
        'base_amount': f"{sum(v for k, v in row.items() if k.endswith('_base')):.2f}",
    } for currency, row in sorted(rows.items(), key=lambda item: (item[0] != base, item[0]))]


def received_by_currency(prop, start, end=None):
    """count_by_currency of a hotel between two dates ([] without a hotel: no common currency)."""
    if prop is None:
        return []
    return count_by_currency(property_currency(prop), money_payments(prop, start, end or start),
                             company_money(prop, start, end or start))


def day_revenue(prop, day):
    """{'room', 'fb', 'other', 'total'}: revenue before tax charged for one date (not what a
    connected restaurant charged to rooms: that is its own sale)."""
    sums = {'ROOM': Decimal('0'), 'FOOD': Decimal('0'), 'OTHER': Decimal('0')}
    rows = FolioCharge.objects.filter(_of_property(prop), charge_date=day).exclude(
        charge_code__category=RESTAURANT_CATEGORY).order_by().values(
        'charge_code__category').annotate(total=Sum('amount'))
    for row in rows:
        category = row['charge_code__category']
        sums[category if category in sums else 'OTHER'] += row['total'] or Decimal('0')
    return {'room': sums['ROOM'], 'fb': sums['FOOD'], 'other': sums['OTHER'], 'total': sum(sums.values())}
