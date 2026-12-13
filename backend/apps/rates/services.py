"""
Pricing Service
Handles dynamic rate calculation with seasons, discounts, packages, and yield rules
"""

from decimal import Decimal
from datetime import datetime, timedelta
from django.db import models

from apps.rates.models import RatePlan, Season, RoomRate, Discount, YieldRule


class PricingService:
    """Service for calculating dynamic prices."""
    
    @staticmethod
    def calculate_room_rate(room_type_id, rate_plan_id, check_in_date, check_out_date, adults=1, children=0):
        """
        Calculate total room rate for a stay.
        
        Args:
            room_type_id: Room type ID
            rate_plan_id: Rate plan ID
            check_in_date: Check-in date
            check_out_date: Check-out date
            adults: Number of adults
            children: Number of children
            
        Returns:
            dict: Pricing breakdown
        """
        nights = (check_out_date - check_in_date).days
        if nights <= 0:
            return {'error': 'Invalid date range'}
        
        try:
            rate_plan = RatePlan.objects.get(id=rate_plan_id, is_active=True)
        except (RatePlan.DoesNotExist, ValueError, TypeError):
            return {'error': 'Rate plan not found'}
        try:
            adults, children = int(adults), int(children)
        except (TypeError, ValueError):
            return {'error': 'Invalid number of guests'}

        property_id = rate_plan.property_id
        nightly, error = PricingService.nightly_rates(
            rate_plan, room_type_id, check_in_date, check_out_date, adults, children)
        if error:
            return {'error': error}

        # Pre-fetch yield rules once
        yield_rules = list(YieldRule.objects.filter(property_id=property_id, is_active=True))

        daily_rates = []
        total_base = Decimal('0')
        today = datetime.now().date()

        for night in nightly:
            current_date = night['date']
            daily_rate = night['rate']

            # Apply yield management from pre-fetched rules
            for rule in yield_rules:
                if rule.trigger_type == 'OCCUPANCY':
                    daily_rate = daily_rate * (Decimal('1') + rule.adjustment_percent / 100)
                elif rule.trigger_type == 'DAY_AHEAD':
                    days_until = (current_date - today).days
                    if rule.min_threshold <= days_until:
                        if rule.max_threshold is None or days_until <= rule.max_threshold:
                            daily_rate = daily_rate * (Decimal('1') + rule.adjustment_percent / 100)
                elif rule.trigger_type == 'DEMAND':
                    pass

            daily_rates.append({
                'date': current_date.isoformat(),
                'rate': float(daily_rate),
                'season': night['season'],
            })
            total_base += daily_rate

        # Apply discounts
        discount_amount, discount_details = PricingService._calculate_discounts(
            rate_plan.property_id,
            rate_plan_id,
            total_base,
            nights,
            check_in_date
        )
        
        # Apply packages
        package_value, package_details = PricingService._apply_packages(
            rate_plan_id,
            nights
        )
        
        subtotal = total_base - discount_amount
        tax_rate = Decimal('0.15')  # 15% tax (configure per property)
        tax_amount = subtotal * tax_rate
        total = subtotal + tax_amount + package_value
        
        return {
            'nights': nights,
            'adults': adults,
            'children': children,
            'daily_rates': daily_rates,
            'base_amount': float(total_base),
            'discount_amount': float(discount_amount),
            'discount_details': discount_details,
            'package_value': float(package_value),
            'package_details': package_details,
            'subtotal': float(subtotal),
            'tax_rate': float(tax_rate),
            'tax_amount': float(tax_amount),
            'total_amount': float(total),
            'average_per_night': float(total / nights) if nights > 0 else 0,
        }
    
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
    def nightly_rates(rate_plan, room_type_id, check_in_date, check_out_date, adults=1, children=0):
        """
        Price of every night of a stay (check-in night up to, not including, the
        check-out day) before yield rules, discounts and tax. Returns (nights, error):
        nights = [{'date', 'rate' (Decimal), 'season'}].

        Per night:
          - the room rate: see room_rate_for_night (season priority, else the plan's
            rate without a season); with neither, the room type's base rate (no extras);
            with no base rate either, an error;
          - the price: a date rate (DateRate) of this plan, else one for all plans; else
            the rate's day-of-week rate; else single (1 adult) / double (2+ adults) rate;
            a closed date is an error;
          - plus extra_adult per adult beyond 2 and extra_child per child.
        """
        from apps.rates.models import DateRate
        from apps.rooms.models import RoomType

        room_type = RoomType.objects.filter(pk=room_type_id).first() if str(room_type_id or '').isdigit() \
            else None
        if room_type is None or room_type.hotel_id != rate_plan.property_id:
            return None, 'Room type not found'

        seasons = PricingService.seasons_by_precedence(rate_plan.property_id, check_in_date, check_out_date)
        rates_by_season = {}
        for rr in RoomRate.objects.filter(rate_plan=rate_plan, room_type=room_type,
                                          is_active=True).order_by('pk'):
            rates_by_season.setdefault(rr.season_id, rr)
        date_rates = {}
        for dr in DateRate.objects.filter(
                room_type=room_type, date__gte=check_in_date, date__lt=check_out_date,
        ).filter(models.Q(rate_plan=rate_plan) | models.Q(rate_plan__isnull=True)).order_by('pk'):
            # this plan's date rate wins over one for all plans
            if dr.date not in date_rates or (dr.rate_plan_id and not date_rates[dr.date].rate_plan_id):
                date_rates[dr.date] = dr
        base_rate = room_type.base_rate or Decimal('0')

        nights = []
        day = check_in_date
        while day < check_out_date:
            room_rate, season = PricingService.room_rate_for_night(day, seasons, rates_by_season)
            if room_rate is None and base_rate <= 0:
                return None, f'No rate found for date {day}'
            date_rate = date_rates.get(day)
            if date_rate is not None and date_rate.is_closed:
                return None, f'Room type closed on {day}'
            if room_rate is None:
                rate = date_rate.rate if date_rate is not None else base_rate
            else:
                weekday = (room_rate.monday_rate, room_rate.tuesday_rate, room_rate.wednesday_rate,
                           room_rate.thursday_rate, room_rate.friday_rate, room_rate.saturday_rate,
                           room_rate.sunday_rate)[day.weekday()]
                if date_rate is not None:
                    rate = date_rate.rate
                elif weekday is not None:
                    rate = weekday
                else:
                    rate = room_rate.double_rate if adults >= 2 else room_rate.single_rate
                rate = rate + room_rate.extra_adult * max(0, adults - 2) + room_rate.extra_child * max(0, children)
            nights.append({'date': day, 'rate': Decimal(rate),
                           'season': season.name if season else 'Standard'})
            day += timedelta(days=1)
        return nights, None

    @staticmethod
    def _get_season(property_id, date):
        """Get applicable season for a date."""
        seasons = Season.objects.filter(
            property_id=property_id,
            is_active=True,
            start_date__lte=date,
            end_date__gte=date
        ).order_by('-priority')
        
        return seasons.first()
    
    @staticmethod
    def _apply_yield_rules(property_id, room_type_id, date, base_rate):
        """Apply yield management rules to adjust pricing."""
        rules = YieldRule.objects.filter(
            property_id=property_id,
            is_active=True
        )
        
        for rule in rules:
            # Apply rules based on trigger type
            if rule.trigger_type == 'OCCUPANCY':
                # Would need actual occupancy calculation
                # For now, apply adjustment
                base_rate = base_rate * (Decimal('1') + rule.adjustment_percent / 100)
            elif rule.trigger_type == 'DAY_AHEAD':
                # Calculate days until check-in
                days_until = (date - datetime.now().date()).days
                if rule.min_threshold <= days_until:
                    if rule.max_threshold is None or days_until <= rule.max_threshold:
                        base_rate = base_rate * (Decimal('1') + rule.adjustment_percent / 100)
            elif rule.trigger_type == 'DEMAND':
                # Would need demand calculation
                pass
        
        return base_rate
    
    @staticmethod
    def _calculate_discounts(property_id, rate_plan_id, base_amount, nights, check_in_date):
        """Calculate applicable discounts."""
        discount_amount = Decimal('0')
        discount_details = []
        
        # Get applicable discounts
        discounts = Discount.objects.filter(
            property_id=property_id,
            is_active=True,
            valid_from__lte=check_in_date,
            valid_to__gte=check_in_date
        )
        
        for discount in discounts:
            amount = Decimal('0')
            applies = False
            
            # Check if discount applies
            if discount.min_nights and nights < discount.min_nights:
                continue
            
            # Calculate discount
            if discount.discount_type == 'PERCENTAGE':
                amount = base_amount * (discount.value / 100)
                applies = True
            elif discount.discount_type == 'FIXED':
                amount = discount.value
                applies = True
            
            if applies:
                discount_amount += amount
                discount_details.append({
                    'name': discount.name,
                    'type': discount.discount_type,
                    'amount': float(amount)
                })
        
        return discount_amount, discount_details
    
    @staticmethod
    def _apply_packages(rate_plan_id, nights):
        """Apply package additions."""
        # Packages functionality can be added later
        # For now, return empty values
        package_value = Decimal('0')
        package_details = []
        
        return package_value, package_details
    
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
