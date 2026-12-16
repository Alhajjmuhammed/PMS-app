"""
Serializers for Rates Management
"""
from rest_framework import serializers

from api.unique import PropertyUniqueMixin
from apps.rates.models import RatePlan, RoomRate, DateRate, YieldRule
from apps.rooms.models import RoomType


class RatePlanSerializer(PropertyUniqueMixin, serializers.ModelSerializer):
    """Serializer for rate plans."""
    
    property_name = serializers.CharField(source='property.name', read_only=True)
    property = serializers.PrimaryKeyRelatedField(read_only=True)
    room_rates_count = serializers.SerializerMethodField()
    
    class Meta:
        ref_name = 'RatePlanSerializerExtended'
        model = RatePlan
        fields = [
            'id',
            'property',
            'name',
            'code',
            'description',
            'rate_type',
            'is_active',
            'is_refundable',
            'valid_from',
            'valid_to',
            'min_nights',
            'max_nights',
            'min_advance_booking',
            'max_advance_booking',
            'cancellation_policy',
            'cancellation_hours',
            'created_at',
            'updated_at',
            'property_name', 'room_rates_count'
        
        ]
        
        read_only_fields = ['id', 'created_at', 'updated_at']
    
    def get_room_rates_count(self, obj):
        return obj.room_rates.count() if hasattr(obj, 'room_rates') else 0
    
    def validate(self, data):
        """Validate rate plan dates."""
        data = super().validate(data)   # PropertyUniqueMixin
        valid_from = data.get('valid_from')
        valid_to = data.get('valid_to')
        
        if valid_from and valid_to and valid_to <= valid_from:
            raise serializers.ValidationError("Valid to date must be after valid from date.")
        
        min_nights = data.get('min_nights', 1)
        max_nights = data.get('max_nights')
        
        if max_nights and max_nights < min_nights:
            raise serializers.ValidationError("Max nights must be greater than min nights.")
        
        return data


def room_rate_exists(rate_plan, room_type, season, but=None):
    """unique_together does not see two rows without a season."""
    found = RoomRate.objects.filter(rate_plan=rate_plan, room_type=room_type, season=season)
    return (found.exclude(pk=but.pk) if but else found).exists()


class RoomRateSerializer(serializers.ModelSerializer):
    """Serializer for room rates."""
    
    rate_plan_name = serializers.CharField(source='rate_plan.name', read_only=True)
    room_type_name = serializers.CharField(source='room_type.name', read_only=True)
    season_name = serializers.CharField(source='season.name', read_only=True, allow_null=True)
    
    class Meta:
        ref_name = 'RoomRateSerializerExtended'
        model = RoomRate
        fields = [
            'id',
            'rate_plan',
            'room_type',
            'season',
            'single_rate',
            'double_rate',
            'extra_adult',
            'extra_child',
            'sunday_rate',
            'monday_rate',
            'tuesday_rate',
            'wednesday_rate',
            'thursday_rate',
            'friday_rate',
            'saturday_rate',
            'is_active',
            'rate_plan_name', 'room_type_name', 'season_name'
        
        ]
        
        read_only_fields = ['id']
    
    def validate(self, data):
        """Validate room rate."""
        now = self.instance
        for name, value in data.items():
            if name.endswith('_rate') or name.startswith('extra_'):
                if value is not None and value < 0:
                    raise serializers.ValidationError({name: 'The price cannot be negative.'})
        plan, room_type, season = (data.get(name, getattr(now, name, None)) for name in ('rate_plan', 'room_type', 'season'))
        if room_rate_exists(plan, room_type, season, now):
            raise serializers.ValidationError('This room type already has a price in this plan and season. Change that one.')
        single_rate = data.get('single_rate')
        double_rate = data.get('double_rate')

        if single_rate is not None and single_rate < 0:
            raise serializers.ValidationError("Single rate cannot be negative.")

        if double_rate is not None and double_rate < 0:
            raise serializers.ValidationError("Double rate cannot be negative.")

        return data


class DateRateSerializer(serializers.ModelSerializer):
    """Serializer for date-specific rate overrides."""
    
    room_type_name = serializers.CharField(source='room_type.name', read_only=True)
    rate_plan_name = serializers.CharField(source='rate_plan.name', read_only=True, allow_null=True)
    
    class Meta:
        ref_name = 'DateRateSerializerExtended'
        model = DateRate
        fields = [
            'id',
            'room_type',
            'rate_plan',
            'date',
            'rate',
            'min_stay',
            'is_closed',
            'room_type_name', 'rate_plan_name'
        
    
        ]
    
    def validate(self, data):
        """Validate date rate."""
        now = self.instance
        rate = data.get('rate', getattr(now, 'rate', None))
        if rate is not None and rate < 0:
            raise serializers.ValidationError("Rate cannot be negative.")
        if rate is None and not data.get('is_closed', getattr(now, 'is_closed', False)):
            raise serializers.ValidationError({'rate': 'Enter a price, or close the day.'})
        # unique_together does not see two rows for all plans
        same = DateRate.objects.filter(**{name: data.get(name, getattr(now, name, None))
                                          for name in ('room_type', 'rate_plan', 'date')})
        if (same.exclude(pk=now.pk) if now else same).exists():
            raise serializers.ValidationError({'date': 'This day already has its own price. Change that one.'})
        
        return data


class YieldRuleSerializer(serializers.ModelSerializer):
    """Serializer for yield management rules."""
    
    property_name = serializers.CharField(source='property.name', read_only=True)
    
    class Meta:
        ref_name = 'YieldRuleSerializerExtended'
        model = YieldRule
        fields = [
            'id',
            'property',
            'name',
            'trigger_type',
            'min_threshold',
            'max_threshold',
            'adjustment_percent',
            'priority',
            'is_active',
            'property_name'
        
        ]
        
        read_only_fields = ['id']
    
    def validate(self, data):
        """Validate yield rule."""
        min_threshold = data.get('min_threshold')
        max_threshold = data.get('max_threshold')

        if min_threshold is not None and min_threshold < 0:
            raise serializers.ValidationError("Min threshold cannot be negative.")

        if max_threshold is not None and max_threshold < 0:
            raise serializers.ValidationError("Max threshold cannot be negative.")

        if min_threshold is not None and max_threshold is not None and max_threshold <= min_threshold:
            raise serializers.ValidationError("Max threshold must be greater than min threshold.")

        adjustment_percent = data.get('adjustment_percent')
        if adjustment_percent is not None and (adjustment_percent < -100 or adjustment_percent > 100):
            raise serializers.ValidationError("Adjustment percent must be between -100 and 100.")

        return data


class RatePlanDetailSerializer(RatePlanSerializer):
    """Detailed serializer with room rates."""
    
    room_rates = RoomRateSerializer(many=True, read_only=True)
    
    class Meta(RatePlanSerializer.Meta):
        fields = RatePlanSerializer.Meta.fields + ['room_rates']


class BulkRoomRateSerializer(serializers.Serializer):
    """Serializer for bulk room rate creation."""
    
    rate_plan = serializers.PrimaryKeyRelatedField(queryset=RatePlan.objects.all())
    room_types = serializers.ListField(
        child=serializers.PrimaryKeyRelatedField(queryset=RoomType.objects.all())
    )
    base_rate = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0)
    extra_adult_rate = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0, required=False)
    extra_child_rate = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0, required=False)
    weekend_rate = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True)
    effective_from = serializers.DateField(required=False, allow_null=True)
    effective_to = serializers.DateField(required=False, allow_null=True)


class RateCalculationSerializer(serializers.Serializer):
    """Serializer for rate calculation requests."""
    
    room_type = serializers.PrimaryKeyRelatedField(queryset=RoomType.objects.all())
    check_in = serializers.DateField()
    check_out = serializers.DateField()
    adults = serializers.IntegerField(min_value=1, default=1)
    children = serializers.IntegerField(min_value=0, default=0)
    rate_plan = serializers.PrimaryKeyRelatedField(
        queryset=RatePlan.objects.all(),
        required=False,
        allow_null=True
    )
    
    def validate(self, data):
        """Validate rate calculation request."""
        check_in = data.get('check_in')
        check_out = data.get('check_out')
        
        if check_out <= check_in:
            raise serializers.ValidationError("Check-out must be after check-in.")
        
        return data


class DateRangeSerializer(serializers.Serializer):
    """The same price (or "closed for sale") for single days, or for every day of a range."""

    room_types = serializers.ListField(
        child=serializers.PrimaryKeyRelatedField(queryset=RoomType.objects.all()), min_length=1, max_length=100)
    rate_plan = serializers.PrimaryKeyRelatedField(queryset=RatePlan.objects.all(), required=False, allow_null=True,
                                                   default=None)
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    weekdays = serializers.ListField(child=serializers.IntegerField(min_value=0, max_value=6), required=False,
                                     help_text='0 = Monday ... 6 = Sunday; empty: every day')
    rate = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0, required=False, allow_null=True,
                                    default=None)
    is_closed = serializers.BooleanField(default=False)
    # Take the own prices and closings of these days away: the usual price counts again
    clear = serializers.BooleanField(default=False)

    def validate(self, data):
        days = (data['end_date'] - data['start_date']).days + 1
        if days < 1:
            raise serializers.ValidationError({'end_date': 'The last day is before the first day.'})
        if days > 366:
            raise serializers.ValidationError({'end_date': 'At most one year at once.'})
        if not data['clear'] and data['rate'] is None and not data['is_closed']:
            raise serializers.ValidationError({'rate': 'Enter a price, or close the day.'})
        return data
