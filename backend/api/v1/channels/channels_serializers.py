"""
Serializers for Channels Module
"""
from django.utils import timezone
from rest_framework import serializers
from apps.channels.models import (
    PropertyChannel, RoomTypeMapping, RatePlanMapping,
    AvailabilityUpdate, RateUpdate, ChannelReservation, Channel, SyncLog
)
from apps.channels.providers import NOT_CONNECTED_TEXT, get_provider


class OwnConnection:
    """The connection must be one of the caller's own hotel (not another hotel's id)."""

    def validate_property_channel(self, value):
        request = self.context.get('request')
        prop = getattr(getattr(request, 'user', None), 'assigned_property', None)
        if request is not None and (prop is None or value.property_id != prop.pk):
            raise serializers.ValidationError('Property channel not found')
        return value


class OneLinkPerCode:
    """
    A code of the site means one room type (or rate plan) here: with two, a booking would
    get either of them.
    """
    code_field = ''

    def check_code(self, data, property_channel):
        code = data.get(self.code_field)
        if not code or property_channel is None:
            return
        same = self.Meta.model.objects.filter(property_channel=property_channel, **{self.code_field: code})
        if self.instance is not None:
            same = same.exclude(pk=self.instance.pk)
        if same.exists():
            raise serializers.ValidationError({self.code_field: f'The code {code} is linked already on this site.'})


class NotSentUpdate(OwnConnection):
    """An entry made by hand is a note: nothing is sent to the booking site for it."""

    def create(self, validated_data):
        return super().create({**validated_data, 'status': 'NOT_SENT', 'error_message': NOT_CONNECTED_TEXT})


class ChannelSerializer(serializers.ModelSerializer):
    """Serializer for channels."""
    
    class Meta:
        model = Channel
        ref_name = 'ChannelDetail'
        fields = [
            'id', 'name', 'code', 'channel_type', 'commission_percent',
            'api_url', 'logo', 'is_active'
        ]
        read_only_fields = ['id']
        extra_kwargs = {
            'api_key': {'write_only': True},
            'api_secret': {'write_only': True}
        }


class PropertyChannelSerializer(serializers.ModelSerializer):
    """Serializer for property channels."""
    channel_name = serializers.CharField(source='channel.name', read_only=True)
    channel_code = serializers.CharField(source='channel.code', read_only=True)
    channel_type = serializers.CharField(source='channel.channel_type', read_only=True)
    rate_plan_name = serializers.CharField(source='rate_plan.name', read_only=True)
    room_mappings_count = serializers.IntegerField(
        source='room_mappings.count', read_only=True
    )
    rate_mappings_count = serializers.IntegerField(
        source='rate_mappings.count', read_only=True
    )
    commission_percent = serializers.DecimalField(
        source='channel.commission_percent', max_digits=5, decimal_places=2, read_only=True)
    reservations_count = serializers.IntegerField(source='reservations.count', read_only=True)
    # Are rooms and prices really sent? (see apps/channels/providers.py)
    sending_connected = serializers.SerializerMethodField()
    # Can bookings come in? Only signed messages are taken, so a secret must be set.
    incoming_ready = serializers.SerializerMethodField()
    incoming_key_set = serializers.SerializerMethodField()
    
    class Meta:
        ref_name = 'PropertyChannelSerializerExtended'
        model = PropertyChannel
        fields = [
            'id',
            'property',
            'channel',
            'property_code',
            'rate_plan',
            'rate_markup',
            'min_availability',
            'max_availability',
            'sync_rates',
            'sync_availability',
            'sync_restrictions',
            'last_sync',
            'is_active',
            'channel_name', 'channel_code', 'channel_type', 'rate_plan_name', 'room_mappings_count', 'rate_mappings_count',
            'commission_percent', 'reservations_count', 'sending_connected', 'incoming_ready',
            'incoming_key_set',
        
        ]
        
        read_only_fields = ['id', 'last_sync']
    
    def get_sending_connected(self, obj):
        return obj.is_active and get_provider(obj) is not None

    def get_incoming_ready(self, obj):
        return obj.is_active and bool(obj.webhook_secret)

    def get_incoming_key_set(self, obj):
        return bool(obj.webhook_secret)

    def validate_rate_markup(self, value):
        """Validate rate markup percentage."""
        if value < -100 or value > 100:
            raise serializers.ValidationError(
                "Rate markup must be between -100% and 100%"
            )
        return value


class RoomTypeMappingSerializer(OwnConnection, OneLinkPerCode, serializers.ModelSerializer):
    """Serializer for room type mappings."""
    code_field = 'channel_room_code'
    room_type_name = serializers.CharField(source='room_type.name', read_only=True)
    room_type_code = serializers.CharField(source='room_type.code', read_only=True)
    channel_name = serializers.CharField(
        source='property_channel.channel.name', read_only=True
    )
    
    class Meta:
        ref_name = 'RoomTypeMappingSerializerExtended'
        model = RoomTypeMapping
        fields = [
            'id',
            'property_channel',
            'room_type',
            'channel_room_code',
            'channel_room_name',
            'is_active',
            'room_type_name', 'room_type_code', 'channel_name'
        
        ]
        
        read_only_fields = ['id']
    
    def validate(self, data):
        """Room type and channel must belong to the same property (also on partial updates)."""
        property_channel = data.get('property_channel', getattr(self.instance, 'property_channel', None))
        room_type = data.get('room_type', getattr(self.instance, 'room_type', None))
        
        if property_channel and room_type:
            # Check room type belongs to same property (RoomType's FK is `hotel`)
            if room_type.hotel_id != property_channel.property_id:
                raise serializers.ValidationError(
                    "Room type must belong to the same property"
                )
        
        self.check_code(data, property_channel)
        return data


class RatePlanMappingSerializer(OwnConnection, OneLinkPerCode, serializers.ModelSerializer):
    """Serializer for rate plan mappings."""
    code_field = 'channel_rate_code'
    rate_plan_name = serializers.CharField(source='rate_plan.name', read_only=True)
    rate_plan_code = serializers.CharField(source='rate_plan.code', read_only=True)
    channel_name = serializers.CharField(
        source='property_channel.channel.name', read_only=True
    )
    
    class Meta:
        ref_name = 'RatePlanMappingSerializerExtended'
        model = RatePlanMapping
        fields = [
            'id',
            'property_channel',
            'rate_plan',
            'channel_rate_code',
            'channel_rate_name',
            'is_active',
            'rate_plan_name', 'rate_plan_code', 'channel_name'
        
        ]
        
        read_only_fields = ['id']
    
    def validate(self, data):
        """Rate plan and channel must belong to the same property (also on partial updates)."""
        property_channel = data.get('property_channel', getattr(self.instance, 'property_channel', None))
        rate_plan = data.get('rate_plan', getattr(self.instance, 'rate_plan', None))
        
        if property_channel and rate_plan:
            # Check rate plan belongs to same property
            if rate_plan.property_id != property_channel.property_id:
                raise serializers.ValidationError(
                    "Rate plan must belong to the same property"
                )
        
        self.check_code(data, property_channel)
        return data


class AvailabilityUpdateSerializer(NotSentUpdate, serializers.ModelSerializer):
    """Serializer for availability updates."""
    channel_name = serializers.CharField(
        source='property_channel.channel.name', read_only=True
    )
    room_type_name = serializers.CharField(source='room_type.name', read_only=True)
    
    class Meta:
        ref_name = 'AvailabilityUpdateSerializerExtended'
        model = AvailabilityUpdate
        fields = [
            'id',
            'property_channel',
            'room_type',
            'date',
            'availability',
            'status',
            'error_message',
            'created_at',
            'sent_at',
            'channel_name', 'room_type_name'
        
        ]
        
        # status / error are set by the sync process, not by clients
        read_only_fields = ['id', 'status', 'error_message', 'created_at', 'sent_at']
    
    def validate_availability(self, value):
        """Validate availability is non-negative."""
        if value < 0:
            raise serializers.ValidationError("Availability cannot be negative")
        return value
    
    def validate_date(self, value):
        """Validate date is not in the past."""
        from datetime import date
        if value < timezone.localdate():
            raise serializers.ValidationError("Cannot update availability for past dates")
        return value


class RateUpdateSerializer(NotSentUpdate, serializers.ModelSerializer):
    """Serializer for rate updates."""
    channel_name = serializers.CharField(
        source='property_channel.channel.name', read_only=True
    )
    room_type_name = serializers.CharField(source='room_type.name', read_only=True)
    rate_plan_name = serializers.CharField(source='rate_plan.name', read_only=True)
    
    class Meta:
        ref_name = 'RateUpdateSerializerExtended'
        model = RateUpdate
        fields = [
            'id',
            'property_channel',
            'room_type',
            'rate_plan',
            'date',
            'rate',
            'status',
            'error_message',
            'created_at',
            'sent_at',
            'channel_name', 'room_type_name', 'rate_plan_name'
        
        ]
        
        # status / error are set by the sync process, not by clients
        read_only_fields = ['id', 'status', 'error_message', 'created_at', 'sent_at']
    
    def validate_rate(self, value):
        """Validate rate is positive."""
        if value <= 0:
            raise serializers.ValidationError("Rate must be greater than 0")
        return value
    
    def validate_date(self, value):
        """Validate date is not in the past."""
        from datetime import date
        if value < timezone.localdate():
            raise serializers.ValidationError("Cannot update rates for past dates")
        return value


class ChannelReservationSerializer(serializers.ModelSerializer):
    """Serializer for channel reservations."""
    channel_name = serializers.CharField(
        source='property_channel.channel.name', read_only=True
    )
    property_name = serializers.CharField(
        source='property_channel.property.name', read_only=True
    )
    reservation_number = serializers.CharField(
        source='reservation.confirmation_number', read_only=True
    )
    nights = serializers.SerializerMethodField()
    
    class Meta:
        ref_name = 'ChannelReservationSerializerExtended'
        model = ChannelReservation
        fields = [
            'id',
            'property_channel',
            'channel_booking_id',
            'reservation',
            'guest_name',
            'check_in_date',
            'check_out_date',
            'room_type_code',
            'rate_amount',
            'total_amount',
            'currency',
            'status',
            'error_message',
            'received_at',
            'processed_at',
            'raw_data',
            'channel_name', 'property_name', 'reservation_number', 'nights'
        
        ]
        
        read_only_fields = ['id', 'received_at', 'processed_at']
    
    def get_nights(self, obj):
        """Calculate number of nights."""
        delta = obj.check_out_date - obj.check_in_date
        return delta.days
    
    def validate(self, data):
        """Validate channel reservation data."""
        check_in = data.get('check_in_date')
        check_out = data.get('check_out_date')
        
        if check_in and check_out:
            if check_out <= check_in:
                raise serializers.ValidationError(
                    "Check-out date must be after check-in date"
                )
        
        return data


class ChannelDashboardSerializer(serializers.Serializer):
    """Serializer for channel dashboard statistics."""
    active_channels = serializers.IntegerField()
    total_mappings = serializers.IntegerField()
    pending_updates = serializers.IntegerField()
    failed_updates = serializers.IntegerField()
    unprocessed_reservations = serializers.IntegerField()
    reservations_today = serializers.IntegerField()
    last_sync_time = serializers.DateTimeField(allow_null=True)
    sending_connected = serializers.BooleanField()
    sending_message = serializers.CharField()
    needs_attention = serializers.IntegerField()


class SyncLogSerializer(serializers.ModelSerializer):
    channel_name = serializers.CharField(source='channel.name', read_only=True)
    type_display = serializers.CharField(source='get_type_display', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)

    class Meta:
        model = SyncLog
        fields = ['id', 'property_channel', 'channel_name', 'type', 'type_display', 'status', 'status_display',
                  'message', 'records_synced', 'created_at']
        read_only_fields = fields


class BulkAvailabilityUpdateSerializer(serializers.Serializer):
    """Serializer for bulk availability updates."""
    property_channel = serializers.IntegerField()
    room_type = serializers.IntegerField()
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    availability = serializers.IntegerField(min_value=0)
    
    def validate(self, data):
        """Validate bulk update data."""
        if data['end_date'] < data['start_date']:
            raise serializers.ValidationError(
                "End date must be after start date"
            )
        return data


class BulkRateUpdateSerializer(serializers.Serializer):
    """Serializer for bulk rate updates."""
    property_channel = serializers.IntegerField()
    room_type = serializers.IntegerField()
    rate_plan = serializers.IntegerField()
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    rate = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0)
    
    def validate(self, data):
        """Validate bulk update data."""
        if data['end_date'] < data['start_date']:
            raise serializers.ValidationError(
                "End date must be after start date"
            )
        if data['rate'] <= 0:
            raise serializers.ValidationError("Rate must be greater than 0")
        return data
