"""
Pricing Service
Handles dynamic rate calculation with seasons, date rates and yield rules
"""

from decimal import ROUND_HALF_UP, Decimal
from datetime import timedelta
from django.db import models

from apps.rates.models import RatePlan, Season, RoomRate, YieldRule

CENT = Decimal('0.01')


class PricingError(ValueError):
    """The stay has no price. ``code`` is for programs, the text for people."""

    def __init__(self, message, code='NO_PRICE'):
        super().__init__(message)
        self.code = code


class PricingService:
    """
    What a stay costs. ``price_stay`` prices it night by night; quotes, new bookings,
    walk-ins, date changes and the nightly room charge all use it, so the guest is
    charged what was quoted.
    """

    @staticmethod
    def default_plan(hotel_id, room_type_id, check_in_date, nights=1):
        """
        The rate plan of a guest who did not ask for one: an active plan with a price
        for the room type, valid on the arrival day and for this many nights. Best
        available rate first, then rack rate, then the others. None: the hotel has no
        such plan (the room type's base rate counts then).
        """
        plans = RatePlan.objects.filter(
            models.Q(room_rates__room_type_id=room_type_id, room_rates__is_active=True)
            | models.Q(daterate__room_type_id=room_type_id, daterate__date__gte=check_in_date,
                       daterate__date__lt=check_in_date + timedelta(days=nights)),
            models.Q(valid_from__isnull=True) | models.Q(valid_from__lte=check_in_date),
            models.Q(valid_to__isnull=True) | models.Q(valid_to__gte=check_in_date),
            models.Q(max_nights__isnull=True) | models.Q(max_nights__gte=nights),
            property_id=hotel_id, is_active=True, min_nights__lte=max(nights, 1),
        ).distinct()
        order = {RatePlan.RateType.BAR: 0, RatePlan.RateType.RACK: 1}
        return min(plans, key=lambda plan: (order.get(plan.rate_type, 2), plan.pk), default=None)

    @staticmethod
    def price_stay(room_type, check_in_date, check_out_date, adults=1, children=0, rate_plan=None,
                   ignore_closed=False):
        """
        The price of every night (check-in night up to, not including, the check-out
        day) before tax. Returns (nights, rate plan or None); nights =
        [{'date', 'rate' (Decimal, 2 places), 'season'}]. Raises PricingError.
        ``ignore_closed``: for a guest who already has the room.
        """
        if rate_plan is None:
            rate_plan = PricingService.default_plan(
                room_type.hotel_id, room_type.pk, check_in_date, (check_out_date - check_in_date).days)
        nights, error = PricingService.nightly_rates(
            rate_plan, room_type, check_in_date, check_out_date, adults, children, ignore_closed)
        if error:
            raise PricingError(error, 'CLOSED' if 'closed' in error else 'NO_PRICE')
        PricingService._apply_yield_rules(room_type.hotel, nights, check_in_date, check_out_date)
        for night in nights:
            night['rate'] = max(night['rate'], Decimal('0')).quantize(CENT, ROUND_HALF_UP)
        return nights, rate_plan

    @staticmethod
    def price_calendar(room_type, start, end, adults=2, children=0, rate_plan=None):
        """
        What one night costs a guest who arrives that day, for every day from ``start`` to
        ``end``, and which rule gave the price. The rules are those of price_stay: a longer
        stay adds up the same nights (another plan may count when plans ask for more nights).
        [{'date', 'rate' (Decimal or None), 'closed', 'source', 'season', 'plan', 'rules'}]
        """
        days = []
        day = start
        while day <= end:
            plan = rate_plan or PricingService.default_plan(room_type.hotel_id, room_type.pk, day)
            tomorrow = day + timedelta(days=1)
            nights, _error = PricingService.nightly_rates(plan, room_type, day, tomorrow, adults, children, True)
            row = {'date': day, 'rate': None, 'closed': False, 'source': None, 'season': None, 'rules': [],
                   'plan': plan.name if plan else None}
            if nights:
                PricingService._apply_yield_rules(room_type.hotel, nights, day, tomorrow)
                night = nights[0]
                row.update(rate=max(night['rate'], Decimal('0')).quantize(CENT, ROUND_HALF_UP), source=night['source'],
                           closed=night['closed'], season=night['season'] if night['source'] != 'BASE' else None,
                           rules=[{'name': rule.name, 'percent': rule.adjustment_percent} for rule in night.get('rules', [])])
            days.append(row)
            day = tomorrow
        return days

    @staticmethod
    def calculate_room_rate(room_type_id, rate_plan_id, check_in_date, check_out_date, adults=1, children=0):
        """
        A quote for a stay: the nights of ``price_stay`` plus the tax the folio will
        carry. ``rate_plan_id`` None or '': the hotel's default plan. Returns a dict,
        with only 'error' in it when there is no price.
        """
        from apps.rooms.models import RoomType

        nights = (check_out_date - check_in_date).days
        if nights <= 0:
            return {'error': 'Invalid date range'}
        room_type = RoomType.objects.select_related('hotel').filter(pk=room_type_id).first() \
            if str(room_type_id or '').isdigit() else None
        rate_plan = None
        if rate_plan_id not in (None, ''):
            rate_plan = RatePlan.objects.filter(pk=rate_plan_id, is_active=True).first() \
                if str(rate_plan_id).isdigit() else None
            if rate_plan is None:
                return {'error': 'Rate plan not found'}
        if room_type is None:
            return {'error': 'Room type not found'}
        try:
            adults, children = int(adults), int(children)
        except (TypeError, ValueError):
            return {'error': 'Invalid number of guests'}
        try:
            nightly, rate_plan = PricingService.price_stay(
                room_type, check_in_date, check_out_date, adults, children, rate_plan)
        except PricingError as e:
            return {'error': str(e)}

        subtotal = sum((night['rate'] for night in nightly), Decimal('0'))
        tax_amount = PricingService.room_tax(room_type.hotel, [night['rate'] for night in nightly],
                                             [(adults, children)] * len(nightly))
        total = subtotal + tax_amount
        return {
            'nights': nights,
            'adults': adults,
            'children': children,
            'rate_plan_id': rate_plan.pk if rate_plan else None,
            'rate_plan_name': rate_plan.name if rate_plan else None,
            'daily_rates': [{'date': night['date'].isoformat(), 'rate': float(night['rate']),
                             'season': night['season']} for night in nightly],
            'base_amount': float(subtotal),
            # Discount codes are not taken off by themselves: nobody asked for one, and
            # a booking would not get it either.
            'discount_amount': 0.0,
            'discount_details': [],
            'package_value': 0.0,
            'package_details': [],
            'subtotal': float(subtotal),
            'tax_rate': float(tax_amount / subtotal) if subtotal else 0.0,
            'tax_amount': float(tax_amount),
            'total_amount': float(total),
            'average_rate': float((subtotal / nights).quantize(CENT, ROUND_HALF_UP)),
            'average_per_night': float(total / nights),
        }

    @staticmethod
    def room_tax(hotel, rates, guests=()):
        """
        The tax the folio will add to these room nights (see FolioCharge.save). ``guests``:
        (adults, children) of each night, for a tax per person.
        """
        from itertools import zip_longest

        from apps.billing.models import ChargeCode
        from apps.billing.taxes import TaxTable

        if ChargeCode.objects.filter(code='ROOM', is_taxable=False).exists():
            return Decimal('0')
        table = TaxTable(hotel, is_room=True)
        return sum((table.work_out(rate, people)[0] for rate, people in zip_longest(rates, guests)), Decimal('0'))

    # ── one night's price ────────────────────────────────────────────────────

    @staticmethod
    def seasons_by_precedence(property_id, start, end):
        """Active seasons of the property touching [start, end], the one that wins first:
        higher priority, then the later start (the more specific season), then id."""
        return list(Season.objects.filter(
            property_id=property_id, is_active=True, start_date__lte=end, end_date__gte=start,
        ).order_by('-priority', '-start_date', 'pk'))

    @staticmethod
    def room_rate_for_night(day, seasons, rates_by_season):
        """(RoomRate, Season or None) for one night: the rate of the winning season that
        covers the night and has a rate in this plan; else the plan's rate without a
        season; else (None, None). A season that does not cover the night never counts."""
        for season in seasons:
            if season.start_date <= day <= season.end_date and season.pk in rates_by_season:
                return rates_by_season[season.pk], season
        return rates_by_season.get(None), None

    @staticmethod
    def nightly_rates(rate_plan, room_type, check_in_date, check_out_date, adults=1, children=0,
                      ignore_closed=False):
        """
        Price of every night of a stay (check-in night up to, not including, the
        check-out day) before yield rules and tax. Returns (nights, error):
        nights = [{'date', 'rate' (Decimal), 'season', 'source', 'closed'}]. ``rate_plan`` None: only the
        date rates for all plans and the base rate count.

        Per night:
          - the room rate: see room_rate_for_night (season priority, else the plan's
            rate without a season); with neither, the room type's base rate (no extras);
            with no base rate either, an error;
          - the price: a date rate (DateRate) of this plan, else one for all plans; else
            the rate's day-of-week rate; else single (1 adult) / double (2+ adults) rate;
            a closed date is an error (a date rate without a price only closes the day);
          - plus extra_adult per adult beyond 2 and extra_child per child.
        """
        from apps.rates.models import DateRate

        if rate_plan is not None and room_type.hotel_id != rate_plan.property_id:
            return None, 'Room type not found'

        seasons = PricingService.seasons_by_precedence(room_type.hotel_id, check_in_date, check_out_date)
        rates_by_season = {}
        for rr in RoomRate.objects.filter(rate_plan=rate_plan, room_type=room_type,
                                          is_active=True).order_by('pk') if rate_plan else ():
            rates_by_season.setdefault(rr.season_id, rr)
        date_rates = {}
        for dr in DateRate.objects.filter(
                room_type=room_type, date__gte=check_in_date, date__lt=check_out_date,
        ).filter(models.Q(rate_plan=rate_plan) | models.Q(rate_plan__isnull=True)).order_by('pk'):
            # this plan's date rate wins over one for all plans
            if dr.date not in date_rates or (dr.rate_plan_id and not date_rates[dr.date].rate_plan_id):
                date_rates[dr.date] = dr
        base_rate = Decimal(room_type.base_rate or 0)

        nights = []
        day = check_in_date
        while day < check_out_date:
            room_rate, season = PricingService.room_rate_for_night(day, seasons, rates_by_season)
            date_rate = date_rates.get(day)
            if date_rate is not None and date_rate.is_closed and not ignore_closed:
                return None, f'Room type closed on {day}'
            closed = date_rate is not None and date_rate.is_closed
            if date_rate is not None and date_rate.rate is None:
                date_rate = None   # only closed for sale: the usual price counts
            if room_rate is None and date_rate is None and base_rate <= 0:
                return None, f'No rate found for date {day}'
            # which rule gave the price (PricingService.price_calendar shows it)
            source = 'DATE' if date_rate is not None else 'BASE' if room_rate is None else 'SEASON' if season else 'PLAN'
            if room_rate is None:
                rate = date_rate.rate if date_rate is not None else base_rate
            else:
                weekday = (room_rate.monday_rate, room_rate.tuesday_rate, room_rate.wednesday_rate,
                           room_rate.thursday_rate, room_rate.friday_rate, room_rate.saturday_rate,
                           room_rate.sunday_rate)[day.weekday()]
                if date_rate is not None:
                    rate = date_rate.rate
                elif weekday is not None:
                    rate, source = weekday, 'WEEKDAY'
                else:
                    rate = room_rate.double_rate if adults >= 2 else room_rate.single_rate
                rate = rate + room_rate.extra_adult * max(0, adults - 2) + room_rate.extra_child * max(0, children)
            nights.append({'date': day, 'rate': Decimal(rate),
                           'season': season.name if season else 'Standard', 'source': source, 'closed': closed})
            day += timedelta(days=1)
        return nights, None

    @staticmethod
    def _apply_yield_rules(hotel, nights, check_in_date, check_out_date):
        """
        Adjust the nights by the hotel's active rules. A rule counts for a night when its
        figure lies within the thresholds: OCCUPANCY - percent of the hotel's rooms
        booked that night; DAY_AHEAD - days from today to that night. DEMAND has no
        figure to look at and changes nothing.
        """
        rules = list(YieldRule.objects.filter(property=hotel, is_active=True,
                                              trigger_type__in=['OCCUPANCY', 'DAY_AHEAD']))
        if not rules:
            return
        from apps.core.business_date import property_today
        today = property_today(hotel)
        occupancy = PricingService._occupancy(hotel, check_in_date, check_out_date) \
            if any(rule.trigger_type == 'OCCUPANCY' for rule in rules) else {}
        for night in nights:
            for rule in rules:
                figure = occupancy[night['date']] if rule.trigger_type == 'OCCUPANCY' \
                    else (night['date'] - today).days
                if rule.min_threshold <= figure and (rule.max_threshold is None or figure <= rule.max_threshold):
                    night['rate'] *= 1 + rule.adjustment_percent / 100
                    night.setdefault('rules', []).append(rule)

    @staticmethod
    def _occupancy(hotel, check_in_date, check_out_date):
        """{night: percent of the sellable rooms booked}."""
        from apps.reservations.models import ReservationRoom
        from apps.reservations.services import AvailabilityService

        rooms = AvailabilityService.sellable_rooms(hotel.pk).count()
        stays = list(ReservationRoom.objects.filter(
            reservation__hotel=hotel, reservation__status__in=AvailabilityService.INVENTORY_STATUSES,
            reservation__check_in_date__lt=check_out_date, reservation__check_out_date__gt=check_in_date,
        ).values_list('reservation__check_in_date', 'reservation__check_out_date'))
        result, day = {}, check_in_date
        while day < check_out_date:
            booked = sum(1 for start, end in stays if start <= day < end)
            result[day] = booked * 100 / rooms if rooms else 0
            day += timedelta(days=1)
        return result

    @staticmethod
    def get_rate_comparison(room_type_id, check_in_date, check_out_date, property_id):
        """Compare rates across all available rate plans."""
        rate_plans = RatePlan.objects.filter(
            property_id=property_id,
            is_active=True
        )
        
        comparisons = []
        for rate_plan in rate_plans:
            pricing = PricingService.calculate_room_rate(
                room_type_id, 
                rate_plan.id, 
                check_in_date, 
                check_out_date
            )
            
            if 'error' not in pricing:
                comparisons.append({
                    'rate_plan_id': rate_plan.id,
                    'rate_plan_name': rate_plan.name,
                    'rate_type': rate_plan.rate_type,
                    'is_refundable': rate_plan.is_refundable,
                    'total_amount': pricing['total_amount'],
                    'average_per_night': pricing['average_per_night'],
                    'has_discount': pricing['discount_amount'] > 0,
                    'includes_package': pricing['package_value'] > 0,
                })
        
        # Sort by price
        comparisons.sort(key=lambda x: x['total_amount'])
        
        return comparisons
