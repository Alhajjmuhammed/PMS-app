"""
Serializers for Front Desk operations
"""
from rest_framework import serializers
from api.guest_id import GuestIdFieldsMixin
from apps.frontdesk.models import CheckIn, CheckOut, RoomMove, WalkIn
from apps.frontdesk.services import room_blocker

def _request_property(serializer):
    request = serializer.context.get('request')
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated or user.is_superuser:
        return None
    return getattr(user, 'assigned_property', None)


def _immutable_on_update(serializer, data, names):
    """Reject attempts to re-point the given relations of an existing record."""
    if serializer.instance is None:
        return
    for name in names:
        if name in data and data[name] != getattr(serializer.instance, name):
            raise serializers.ValidationError({name: 'This cannot be changed after creation.'})


class CheckInSerializer(GuestIdFieldsMixin, serializers.ModelSerializer):
    """Serializer for check-in operations.

    ID type / number / expiry and the registration card are shown only with
    guests.documents; without it they may be entered at check-in but are not echoed
    back, and an edit leaves them unchanged (api/guest_id.py)."""
    
    guest_name = serializers.CharField(source='guest.full_name', read_only=True)
    room_number = serializers.CharField(source='room.room_number', read_only=True)
    reservation_number = serializers.CharField(source='reservation.confirmation_number', read_only=True)
    checked_in_by_name = serializers.CharField(source='checked_in_by.get_full_name', read_only=True)
    
    class Meta:
        ref_name = 'CheckInSerializerExtended'
        model = CheckIn
        fields = [
            'id',
            'reservation',
            'room',
            'guest',
            'check_in_time',
            'expected_check_out',
            'id_type',
            'id_number',
            'id_expiry',
            'registration_number',
            'registration_card',
            'signature',
            'key_card_number',
            'keys_issued',
            'deposit_amount',
            'deposit_method',
            'notes',
            'checked_in_by',
            'created_at',
            'guest_name', 'room_number', 'reservation_number', 'checked_in_by_name'
        
        ]
        
        read_only_fields = ['id', 'registration_number', 'check_in_time', 'checked_in_by', 'created_at']
    
    def validate(self, data):
        """Validate check-in data."""
        # Reservation/room/guest are fixed once checked in (use a room move to change room)
        _immutable_on_update(self, data, ('reservation', 'room', 'guest'))
        if self.instance is not None:
            return data

        reservation = data.get('reservation')
        room = data.get('room')

        # Check if reservation already has a check-in
        if reservation and CheckIn.objects.filter(reservation=reservation).exists():
            raise serializers.ValidationError("This reservation is already checked in.")
        if reservation and reservation.status not in ('CONFIRMED', 'PENDING'):
            raise serializers.ValidationError(
                f"Cannot check in a reservation with status {reservation.status}."
            )

        # Reservation, room and the user's property must all match
        if reservation and room and reservation.hotel_id != room.hotel_id:
            raise serializers.ValidationError("Room and reservation belong to different properties.")
        prop = _request_property(self)
        if prop is not None:
            if (reservation and reservation.hotel_id != prop.id) or (room and room.hotel_id != prop.id):
                raise serializers.ValidationError("Room or reservation does not belong to your property.")

        # Check if room is available (real Room.RoomStatus codes)
        reason = room_blocker(room, reservation) if room else None
        if reason:
            raise serializers.ValidationError(reason)

        return data


class CheckOutSerializer(serializers.ModelSerializer):
    """Serializer for check-out operations."""
    
    guest_name = serializers.CharField(source='check_in.guest.full_name', read_only=True)
    room_number = serializers.CharField(source='check_in.room.room_number', read_only=True)
    check_in_time = serializers.DateTimeField(source='check_in.check_in_time', read_only=True)
    nights_stayed = serializers.SerializerMethodField()
    unpaid_allowed_by_name = serializers.CharField(source='unpaid_allowed_by.get_full_name', read_only=True,
                                                   default=None)
    
    class Meta:
        model = CheckOut
        ref_name = 'CheckOutDetail'
        fields = [
            'id',
            'check_in',
            'check_out_time',
            'keys_returned',
            'total_charges',
            'total_payments',
            'balance',
            'unpaid_amount',
            'unpaid_reason',
            'unpaid_allowed_by_name',
            'is_express',
            'rating',
            'feedback',
            'notes',
            'guest_name', 'room_number', 'check_in_time', 'nights_stayed'
        
        ]
        
        # Money fields are computed from the folio at check-out time
        read_only_fields = ['id', 'check_out_time', 'total_charges', 'total_payments', 'balance',
                            'unpaid_amount', 'unpaid_reason']
    
    def get_nights_stayed(self, obj):
        """Calculate nights stayed."""
        if obj.check_out_time and obj.check_in.check_in_time:
            delta = obj.check_out_time.date() - obj.check_in.check_in_time.date()
            return delta.days
        return 0
    
    def validate(self, data):
        """Validate check-out data."""
        _immutable_on_update(self, data, ('check_in',))
        check_in = data.get('check_in')
        
        # Check if already checked out
        if self.instance is None and check_in and CheckOut.objects.filter(check_in=check_in).exists():
            raise serializers.ValidationError("This guest is already checked out.")
        prop = _request_property(self)
        if self.instance is None and check_in and prop is not None and check_in.room.hotel_id != prop.id:
            raise serializers.ValidationError("Check-in does not belong to your property.")
        
        # Check outstanding balance
        outstanding = data.get('outstanding_balance', 0)
        if outstanding > 0 and data.get('payment_status') == 'PAID':
            raise serializers.ValidationError("Cannot mark as paid with outstanding balance.")
        
        return data


class RoomMoveSerializer(serializers.ModelSerializer):
    """Serializer for room move operations."""
    
    guest_name = serializers.CharField(source='check_in.guest.full_name', read_only=True)
    from_room_number = serializers.CharField(source='from_room.room_number', read_only=True)
    to_room_number = serializers.CharField(source='to_room.room_number', read_only=True)
    moved_by_name = serializers.CharField(source='moved_by.get_full_name', read_only=True)
    from_room_type = serializers.CharField(source='from_room.room_type.name', read_only=True)
    to_room_type = serializers.CharField(source='to_room.room_type.name', read_only=True)
    reservation = serializers.IntegerField(source='check_in.reservation_id', read_only=True)
    confirmation_number = serializers.CharField(source='check_in.reservation.confirmation_number', read_only=True)
    
    class Meta:
        ref_name = 'RoomMoveSerializerExtended'
        model = RoomMove
        fields = [
            'id',
            'check_in',
            'from_room',
            'to_room',
            'move_time',
            'reason',
            'notes',
            'moved_by',
            'guest_name', 'from_room_number', 'to_room_number', 'moved_by_name',
            'from_room_type', 'to_room_type', 'reservation', 'confirmation_number',
            'new_price', 'price_before', 'price_after',
        ]
        
        read_only_fields = ['id', 'moved_by', 'move_time', 'new_price', 'price_before', 'price_after']
    
    def validate(self, data):
        """Validate room move."""
        # A completed move can't be re-pointed (statuses were already applied)
        _immutable_on_update(self, data, ('check_in', 'from_room', 'to_room'))
        if self.instance is not None:
            return data

        check_in = data.get('check_in')
        from_room = data.get('from_room')
        to_room = data.get('to_room')
        
        if from_room == to_room:
            raise serializers.ValidationError("Cannot move to the same room.")
        if check_in and from_room and check_in.room_id != from_room.id:
            raise serializers.ValidationError({'from_room': "Guest is not in this room."})
        if check_in and to_room and check_in.room.hotel_id != to_room.hotel_id:
            raise serializers.ValidationError({'to_room': "Target room belongs to a different property."})
        if check_in and CheckOut.objects.filter(check_in=check_in).exists():
            raise serializers.ValidationError("Guest has already checked out.")

        # Check if target room is available (real Room.RoomStatus codes)
        reason = room_blocker(to_room, check_in.reservation if check_in else None) if to_room else None
        if reason:
            raise serializers.ValidationError({'to_room': f"Target room: {reason}"})
        
        return data


class WalkInSerializer(serializers.ModelSerializer):
    """Serializer for walk-in guests."""
    
    room_type_name = serializers.CharField(source='room_type.name', read_only=True)
    created_by_name = serializers.CharField(source='created_by.get_full_name', read_only=True)
    full_name = serializers.SerializerMethodField()
    
    class Meta:
        ref_name = 'WalkInSerializerExtended'
        model = WalkIn
        fields = [
            'id',
            'property',
            'first_name',
            'last_name',
            'email',
            'phone',
            'room_type',
            'check_in_date',
            'check_out_date',
            'adults',
            'children',
            'rate_per_night',
            'is_converted',
            'reservation',
            'notes',
            'created_by',
            'created_at',
            'room_type_name', 'created_by_name', 'full_name'
        
        ]
        
        # reservation is set by the convert action only
        read_only_fields = ['id', 'created_by', 'created_at', 'is_converted', 'reservation']
    
    def get_full_name(self, obj):
        return f"{obj.first_name} {obj.last_name}"
    
    def validate(self, data):
        """Validate walk-in data."""
        arrival = data.get('check_in_date', getattr(self.instance, 'check_in_date', None))
        departure = data.get('check_out_date', getattr(self.instance, 'check_out_date', None))
        
        if arrival and departure and departure <= arrival:
            raise serializers.ValidationError("Departure date must be after arrival date.")

        room_type = data.get('room_type')
        prop = data.get('property') or getattr(self.instance, 'property', None) or _request_property(self)
        if room_type and prop is not None and room_type.hotel_id != prop.id:
            raise serializers.ValidationError({'room_type': "Room type belongs to a different property."})
        
        # Check room availability for the dates
        room = data.get('room')
        if room and room.status == 'OCCUPIED':
            raise serializers.ValidationError("Room is currently occupied.")
        
        return data


class CheckInDashboardSerializer(serializers.Serializer):
    """Serializer for check-in dashboard statistics."""

    total_check_ins_today = serializers.IntegerField()
    total_check_outs_today = serializers.IntegerField()
    expected_arrivals = serializers.IntegerField()
    expected_departures = serializers.IntegerField()
    in_house_guests = serializers.IntegerField()
    available_rooms = serializers.IntegerField()
    occupied_rooms = serializers.IntegerField()
    dirty_rooms = serializers.IntegerField()
    walk_ins_today = serializers.IntegerField()
    room_moves_today = serializers.IntegerField()
    # Frontend DashboardStats alias fields
    total_rooms = serializers.IntegerField()
    check_ins_today = serializers.IntegerField()
    check_outs_today = serializers.IntegerField()
    total_reservations_today = serializers.IntegerField()
    occupancy_rate = serializers.FloatField()
    revenue_today = serializers.FloatField()
    money_received_today = serializers.FloatField()
    pending_maintenance = serializers.IntegerField()
    housekeeping_pending = serializers.IntegerField()
