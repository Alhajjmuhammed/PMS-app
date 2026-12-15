import re
from decimal import Decimal

from rest_framework import serializers
from apps.billing.cashier import drawer
from apps.billing.exchange import current_rate
from apps.billing.models import CashierShift
from django.utils import timezone


class CurrencyAmounts(serializers.DictField):
    """{"TZS": "250000"}: counted cash per currency other than the hotel's own."""
    child = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal('0'))

    def to_internal_value(self, data):
        counted = super().to_internal_value(data)
        if any(not re.fullmatch(r'[A-Z]{3}', code) for code in counted):
            raise serializers.ValidationError('Use currency codes like "TZS".')
        return counted


class CashierShiftSerializer(serializers.ModelSerializer):
    """Serializer for cashier shifts."""
    user_name = serializers.SerializerMethodField()
    property_name = serializers.CharField(source='property.name', read_only=True)
    duration_hours = serializers.SerializerMethodField()
    expected_closing = serializers.SerializerMethodField()
    is_open = serializers.SerializerMethodField()
    total_received = serializers.SerializerMethodField()
    # Cash per currency; first, because it works out an open shift's totals up to now
    cash = serializers.SerializerMethodField()
    
    class Meta:
        model = CashierShift
        fields = [
            'id',
            'cash',
            'user',
            'property',
            'shift_start',
            'shift_end',
            'opening_balance',
            'closing_balance',
            'total_cash_received',
            'total_card_received',
            'total_mobile_received',
            'other_currencies',
            'is_balanced',
            'variance',
            'notes',
            'user_name', 'property_name', 'duration_hours', 'expected_closing', 'is_open', 'total_received'
        
        ]
        
        read_only_fields = ['id', 'other_currencies']
    
    def get_cash(self, obj):
        return drawer(obj)

    def get_user_name(self, obj):
        return obj.user.get_full_name()
    
    def get_duration_hours(self, obj):
        if obj.shift_end:
            duration = obj.shift_end - obj.shift_start
            return round(duration.total_seconds() / 3600, 2)
        return None
    
    def get_expected_closing(self, obj):
        # Card money never enters the drawer: expected cash = float + cash taken
        # (same rule CloseCashierShiftView uses for variance / is_balanced), only in
        # the property's currency: see other_currencies for the rest of the drawer.
        return obj.expected_cash()
    
    def get_is_open(self, obj):
        return obj.shift_end is None
    
    def get_total_received(self, obj):
        return obj.total_cash_received + obj.total_card_received + obj.total_mobile_received


class CashierShiftOpenSerializer(serializers.ModelSerializer):
    """Serializer for opening a cashier shift."""
    # The float in the hotel's second currency
    opening_other = CurrencyAmounts(required=False, write_only=True)
    
    class Meta:
        model = CashierShift
        fields = ['opening_balance', 'opening_other', 'notes']

    def validate_opening_other(self, counted):
        rate = current_rate(self.context['request'].user.assigned_property)
        unknown = sorted(set(counted) - ({rate.second_currency} if rate else set()))
        if unknown:
            raise serializers.ValidationError(f'This hotel does not take payments in {", ".join(unknown)}.')
        return counted
    
    def validate_opening_balance(self, value):
        if value < 0:
            raise serializers.ValidationError("Opening balance cannot be negative.")
        return value
    
    def create(self, validated_data):
        # Auto-set user, property, and shift_start
        request = self.context.get('request')
        validated_data['user'] = request.user
        validated_data['property'] = request.user.assigned_property
        validated_data['shift_start'] = timezone.now()
        validated_data['other_currencies'] = {
            code: {'opening': f'{amount:.2f}'} for code, amount in validated_data.pop('opening_other', {}).items()}
        return super().create(validated_data)


class CashierShiftCloseSerializer(serializers.Serializer):
    """Serializer for closing a cashier shift."""
    closing_balance = serializers.DecimalField(max_digits=12, decimal_places=2)
    other_balances = CurrencyAmounts(required=False)
    notes = serializers.CharField(required=False, allow_blank=True)
    
    def validate_closing_balance(self, value):
        if value < 0:
            raise serializers.ValidationError("Closing balance cannot be negative.")
        return value


class CashierShiftReconcileSerializer(serializers.Serializer):
    """Serializer for reconciling a cashier shift."""
    actual_cash = serializers.DecimalField(max_digits=12, decimal_places=2)
    actual_card = serializers.DecimalField(max_digits=12, decimal_places=2)
    actual_mobile = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    actual_other_cash = CurrencyAmounts(required=False)
    notes = serializers.CharField(required=False, allow_blank=True)
    
    def validate(self, data):
        if data.get('actual_cash', 0) < 0:
            raise serializers.ValidationError({
                'actual_cash': 'Actual cash cannot be negative.'
            })
        if data.get('actual_card', 0) < 0:
            raise serializers.ValidationError({
                'actual_card': 'Actual card cannot be negative.'
            })
        if (data.get('actual_mobile') or 0) < 0:
            raise serializers.ValidationError({
                'actual_mobile': 'Actual mobile money cannot be negative.'
            })
        return data
