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

from .models import CompanySettlement, FolioCharge, Payment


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


def day_revenue(prop, day):
    """{'room', 'fb', 'other', 'total'}: revenue before tax charged for one date."""
    sums = {'ROOM': Decimal('0'), 'FOOD': Decimal('0'), 'OTHER': Decimal('0')}
    rows = FolioCharge.objects.filter(_of_property(prop), charge_date=day).order_by().values(
        'charge_code__category').annotate(total=Sum('amount'))
    for row in rows:
        category = row['charge_code__category']
        sums[category if category in sums else 'OTHER'] += row['total'] or Decimal('0')
    return {'room': sums['ROOM'], 'fb': sums['FOOD'], 'other': sums['OTHER'], 'total': sum(sums.values())}
