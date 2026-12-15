"""
What a booking site has to know: free rooms and the price of every night, in the hotel's
own currency. Prices come from PricingService, the same as quotes and bookings at the
desk. Independent of any company; a provider translates it into its own format.
"""
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from apps.core.money import property_currency
from apps.rates.services import PricingError, PricingService
from apps.reservations.services import AvailabilityService

CENT = Decimal('0.01')


def _days(start, end):
    """Every night from start to end, both included."""
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def _header(property_channel, start, end):
    return {
        'property_code': property_channel.property_code,
        'channel': property_channel.channel.code,
        'currency': property_currency(property_channel.property),
        'start_date': start.isoformat(),
        'end_date': end.isoformat(),
    }


def _room_mappings(property_channel):
    return property_channel.room_mappings.filter(
        is_active=True, room_type__hotel_id=property_channel.property_id).select_related('room_type__hotel')


def free_rooms(room_type, start, end):
    """{night: rooms that can still be sold}; counts like a booking at the desk does."""
    from apps.reservations.models import ReservationRoom

    total = AvailabilityService.sellable_rooms(room_type.hotel_id, room_type.pk).count()
    stays = list(ReservationRoom.objects.filter(
        room_type=room_type, reservation__hotel_id=room_type.hotel_id,
        reservation__status__in=AvailabilityService.INVENTORY_STATUSES,
        reservation__check_in_date__lte=end, reservation__check_out_date__gt=start,
    ).values_list('reservation__check_in_date', 'reservation__check_out_date'))
    return {day: max(total - sum(ci <= day < co for ci, co in stays), 0) for day in _days(start, end)}


def _offered(free, property_channel):
    """
    Rooms to offer on the site: none once only ``min_availability`` are left (kept for
    the hotel itself), never more than ``max_availability``.
    """
    if free <= property_channel.min_availability:
        return 0
    limit = property_channel.max_availability
    return free if limit is None else min(free, limit)


def availability_payload(property_channel, start, end):
    return {**_header(property_channel, start, end), 'room_types': [{
        'room_type_code': mapping.channel_room_code,
        'availability': [
            {'date': day.isoformat(), 'available': _offered(free, property_channel)}
            for day, free in free_rooms(mapping.room_type, start, end).items()],
    } for mapping in _room_mappings(property_channel)]}


def _plans(property_channel):
    """[(code on the site, RatePlan or None)]; None: the hotel's usual price."""
    plans = [(m.channel_rate_code, m.rate_plan) for m in property_channel.rate_mappings.filter(
        is_active=True, rate_plan__is_active=True, rate_plan__property_id=property_channel.property_id,
    ).select_related('rate_plan').order_by('pk')]
    if plans:
        return plans
    plan = property_channel.rate_plan
    usable = plan is not None and plan.is_active and plan.property_id == property_channel.property_id
    return [(plan.code, plan)] if usable else [('', None)]


def night_prices(room_type, plan, start, end, adults):
    """{night: price} with None for a night that cannot be sold (closed, no price, plan not valid)."""
    days = _days(start, end)
    valid = [day for day in days if plan is None or (
        (plan.valid_from is None or day >= plan.valid_from) and (plan.valid_to is None or day <= plan.valid_to))]
    prices = dict.fromkeys(days)
    if plan is not None and len(valid) == len(days):
        try:   # usually every night has a price: one calculation for all
            nights, _plan = PricingService.price_stay(
                room_type, start, end + timedelta(days=1), adults, rate_plan=plan)
            return {night['date']: night['rate'] for night in nights}
        except PricingError:
            pass
    for day in valid:
        try:
            nights, _plan = PricingService.price_stay(room_type, day, day + timedelta(days=1), adults, rate_plan=plan)
            prices[day] = nights[0]['rate']
        except PricingError:
            pass
    return prices


def rates_payload(property_channel, start, end):
    """
    The price per room and night for two adults (one, in a room for one), with the
    markup of the connection; before tax, as everywhere in the hotel's price lists.
    """
    factor = 1 + property_channel.rate_markup / Decimal(100)
    room_types = []
    for mapping in _room_mappings(property_channel):
        adults = 1 if mapping.room_type.max_occupancy == 1 else 2
        plans = []
        for code, plan in _plans(property_channel):
            prices = night_prices(mapping.room_type, plan, start, end, adults)
            plans.append({'rate_code': code, 'adults': adults, 'nights': [{
                'date': day.isoformat(),
                'price': None if price is None else str((price * factor).quantize(CENT, ROUND_HALF_UP)),
                'closed': price is None or price <= 0,
            } for day, price in prices.items()]})
        room_types.append({'room_type_code': mapping.channel_room_code, 'rate_plans': plans})
    return {**_header(property_channel, start, end), 'tax_included': False, 'room_types': room_types}
