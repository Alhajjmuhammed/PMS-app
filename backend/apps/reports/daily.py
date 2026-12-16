"""
The daily figures for the reports. The night audit stores a day's statistics when it closes
the day, but guests still arrive and things are still charged until midnight: what came
after the audit is added here, so that every report shows the same for a day. The audit
itself stays as it was signed.
"""
from collections import Counter
from datetime import timedelta
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from apps.billing.reporting import day_bounds, property_tz, revenue_by_date

from .models import DailyStatistics

ZERO = Decimal('0')


def nights_sold(prop, start, end):
    """{date: rooms in which somebody slept}, from the check-ins and check-outs."""
    from apps.frontdesk.models import CheckIn
    first, after = day_bounds(prop, start, end)
    tz = property_tz(prop)
    out = Counter()
    for came, left in CheckIn.objects.filter(
            Q(check_out__isnull=True) | Q(check_out__check_out_time__gte=first),
            room__hotel=prop, check_in_time__lt=after).values_list('check_in_time', 'check_out__check_out_time'):
        day = max(timezone.localdate(came, tz), start)
        last = min(timezone.localdate(left, tz) - timedelta(days=1), end) if left else end
        while day <= last:
            out[day] += 1
            day += timedelta(days=1)
    return out


def _ratio(amount, count):
    return (Decimal(amount) / count).quantize(Decimal('0.01')) if count else ZERO


def daily_statistics(prop, start, end):
    """The DailyStatistics of the audited days in order, brought up to date (nothing is saved)."""
    if prop is None:   # all hotels: each one has its own days
        from apps.properties.models import Property
        return sorted((s for hotel in Property.objects.all() for s in daily_statistics(hotel, start, end)),
                      key=lambda s: s.date)
    stats = list(DailyStatistics.objects.filter(property=prop, date__range=(start, end)).select_related(
        'property').order_by('date'))
    if not stats:
        return stats
    revenue, sold = revenue_by_date(prop, start, end), nights_sold(prop, start, end)
    for stat in stats:
        # never fewer than the audit counted: those nights were charged
        rooms = max(stat.rooms_sold, sold[stat.date])
        money = revenue.get(stat.date)
        if money:
            stat.room_revenue, stat.fb_revenue, stat.other_revenue, stat.total_revenue = (
                money[kind] for kind in ('room', 'fb', 'other', 'total'))
        stat.in_house += rooms - stat.rooms_sold
        stat.rooms_sold = rooms
        stat.available_rooms = max(stat.total_rooms - rooms, 0)
        stat.occupancy_percent = _ratio(rooms * 100, stat.total_rooms)
        stat.adr, stat.revpar = _ratio(stat.room_revenue, rooms), _ratio(stat.room_revenue, stat.total_rooms)
    return stats


def period_averages(stats):
    """
    Occupancy, ADR and RevPAR of all these days together: the room revenue per room sold
    and per room there was. (The average of the days' ADR would count an empty day as a
    room sold for nothing.)
    """
    sold, rooms = sum(s.rooms_sold for s in stats), sum(s.total_rooms for s in stats)
    revenue = sum((s.room_revenue for s in stats), ZERO)
    return {'occupancy': _ratio(sold * 100, rooms), 'adr': _ratio(revenue, sold), 'revpar': _ratio(revenue, rooms)}
