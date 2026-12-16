from collections import Counter

from django.db.models import Prefetch
from django.utils import timezone
from rest_framework import serializers
from datetime import date
from apps.reservations.bookings import CANCELLABLE, CONFIRMABLE, MAX_ROOMS
from apps.reservations.groups import hold_state, picked_up, rooms_left
from apps.reservations.models import Reservation, ReservationRoom, GroupBooking
from apps.reservations.services import AvailabilityService
from apps.guests.models import Guest


class GuestSerializer(serializers.ModelSerializer):
    class Meta:
        ref_name = 'GuestSerializerEmbedded'
        model = Guest
        fields = [
            'id', 'first_name', 'last_name', 'email', 'phone',
            'nationality'
        ]


class ReservationRoomSerializer(serializers.ModelSerializer):
    room_number = serializers.SerializerMethodField()
    room_type_name = serializers.SerializerMethodField()
    # price of each night; empty when one rate was agreed for all nights (rate_per_night)
    nightly_rates = serializers.SerializerMethodField()
    
    class Meta:
        model = ReservationRoom
        fields = ['id', 'room', 'room_number', 'room_type', 'room_type_name', 'rate_per_night', 'total_rate', 'nightly_rates', 'adults', 'children', 'guest_name']

    def get_nightly_rates(self, obj):
        return [{'date': d.date.isoformat(), 'rate': f'{d.rate:.2f}'} for d in obj.rate_details.all()]
    
    def get_room_number(self, obj):
        """Get room number, handling None values"""
        try:
            return obj.room.room_number if obj.room else None
        except AttributeError:
            return None
    
    def get_room_type_name(self, obj):
        """Get room type name, handling None values"""
        try:
            return obj.room_type.name if obj.room_type else None
        except AttributeError:
            return None


def with_reservation_details(queryset):
    """Load everything ReservationSerializer shows in a few queries, not several per booking."""
    # Separate small queries: joining check-ins and users to every booking of the
    # hotel before sorting is slow once there are tens of thousands of them.
    return queryset.select_related('guest', 'hotel').prefetch_related(
        'channel', 'created_by', 'modified_by', 'cancelled_by', 'group',
        Prefetch('booking__reservations', Reservation.objects.only('id', 'booking_id', 'status')),
        'rooms__room', 'rooms__room_type', 'rooms__rate_details',
        'check_in__room', 'check_in__checked_in_by', 'check_in__check_out__checked_out_by',
    )


class ReservationSerializer(serializers.ModelSerializer):
    guest = GuestSerializer(read_only=True)
    rooms = ReservationRoomSerializer(many=True, read_only=True)
    nights = serializers.IntegerField(read_only=True)

    created_by_name   = serializers.SerializerMethodField()
    modified_by_name  = serializers.SerializerMethodField()
    cancelled_by_name = serializers.SerializerMethodField()
    checked_in_by_name    = serializers.SerializerMethodField()
    checked_out_by_name   = serializers.SerializerMethodField()
    assigned_room_number  = serializers.SerializerMethodField()
    channel_name = serializers.CharField(source='channel.name', read_only=True, default=None)
    # the booking this room belongs to when several rooms were booked together, else null
    booking = serializers.SerializerMethodField()
    group = serializers.SerializerMethodField()

    def get_booking(self, obj):
        if obj.booking_id is None:
            return None
        active = sum(r.status != 'CANCELLED' for r in obj.booking.reservations.all())
        return {'id': obj.booking_id, 'code': obj.booking.code, 'rooms': active or len(obj.booking.reservations.all())}

    def get_group(self, obj):
        return None if obj.group_id is None else {'id': obj.group_id, 'code': obj.group.code, 'name': obj.group.name}

    def _user_name(self, user):
        if not user:
            return None
        name = ('%s %s' % (user.first_name or '', user.last_name or '')).strip()
        return name or user.email

    def get_created_by_name(self, obj):
        return self._user_name(obj.created_by)

    def get_modified_by_name(self, obj):
        return self._user_name(obj.modified_by)

    def get_cancelled_by_name(self, obj):
        return self._user_name(obj.cancelled_by)

    def get_checked_in_by_name(self, obj):
        # Uses prefetched check_in — no extra DB query
        ci = getattr(obj, 'check_in', None)
        self._cached_checkin = ci
        return self._user_name(ci.checked_in_by) if ci else None

    def get_checked_out_by_name(self, obj):
        ci = getattr(self, '_cached_checkin', getattr(obj, 'check_in', None))
        if not ci:
            return None
        # Uses prefetched check_out — no extra DB query
        co = getattr(ci, 'check_out', None)
        return self._user_name(co.checked_out_by) if co else None

    def get_assigned_room_number(self, obj):
        ci = getattr(self, '_cached_checkin', getattr(obj, 'check_in', None))
        if ci and ci.room:
            return ci.room.room_number
        return None

    class Meta:
        model = Reservation
        fields = [
            'id', 'confirmation_number', 'hotel', 'guest',
            'check_in_date', 'check_out_date', 'nights',
            'adults', 'children', 'status', 'source',
            'channel', 'channel_name', 'external_id',
            'rate_plan', 'total_amount',
            'special_requests', 'rooms', 'created_at',
            'created_by_name', 'modified_by_name', 'cancelled_by_name',
            'checked_in_by_name', 'checked_out_by_name', 'assigned_room_number',
            'booking', 'group',
        ]
        # Server-controlled: status only changes via confirm/cancel/check-in/
        # check-out/no-show actions; totals are computed; a booking can never be
        # moved to another property.
        read_only_fields = ['hotel', 'status', 'total_amount', 'rate_plan',
                            'channel', 'external_id']


class ReservationCreateSerializer(serializers.ModelSerializer):
    guest_id = serializers.IntegerField(required=False)
    guest_first_name = serializers.CharField(required=False, max_length=100)
    guest_last_name = serializers.CharField(required=False, max_length=100)
    guest_email = serializers.EmailField(required=False)
    guest_phone = serializers.CharField(required=False, max_length=20)
    room_type_id = serializers.IntegerField()
    room_rate = serializers.DecimalField(max_digits=10, decimal_places=2, required=False)
    rate_plan_id = serializers.IntegerField(required=False)
    
    class Meta:
        model = Reservation
        fields = [
            'hotel', 'check_in_date', 'check_out_date',
            'adults', 'children', 'special_requests', 'source',
            'guest_id', 'guest_first_name', 'guest_last_name',
            'guest_email', 'guest_phone', 'room_type_id', 'room_rate',
            'external_id', 'rate_plan_id',
        ]
        extra_kwargs = {
            'hotel': {'required': False},
            'source': {'required': False},
            'external_id': {'required': False},
        }
    
    def validate_check_in_date(self, value):
        """Validate check-in date is not in the past."""
        if value < timezone.localdate():
            raise serializers.ValidationError("Check-in date cannot be in the past.")
        return value
    
    def validate_check_out_date(self, value):
        """Validate check-out date."""
        if value < timezone.localdate():
            raise serializers.ValidationError("Check-out date cannot be in the past.")
        return value
    
    def validate_adults(self, value):
        """Validate number of adults."""
        if value < 1:
            raise serializers.ValidationError("At least one adult is required.")
        if value > 10:
            raise serializers.ValidationError("Maximum 10 adults per reservation.")
        return value
    
    def validate_children(self, value):
        """Validate number of children."""
        if value < 0:
            raise serializers.ValidationError("Number of children cannot be negative.")
        if value > 10:
            raise serializers.ValidationError("Maximum 10 children per reservation.")
        return value
    
    def validate_room_rate(self, value):
        """Validate room rate."""
        if value <= 0:
            raise serializers.ValidationError("Room rate must be positive.")
        return value
    
    def validate(self, data):
        """Cross-field validation."""
        # Validate dates
        check_in = data.get('check_in_date')
        check_out = data.get('check_out_date')
        
        if check_in and check_out:
            if check_out <= check_in:
                raise serializers.ValidationError(
                    "Check-out date must be after check-in date."
                )
            
            nights = (check_out - check_in).days
            if nights > 365:
                raise serializers.ValidationError(
                    "Maximum stay is 365 nights."
                )
            
            # Use availability service for validation
            is_valid, error_msg = AvailabilityService.validate_booking_dates(
                check_in, check_out
            )
            if not is_valid:
                raise serializers.ValidationError(error_msg)
        
        # Validate guest info
        if not data.get('guest_id'):
            if not data.get('guest_email'):
                raise serializers.ValidationError(
                    "Either guest_id or guest_email is required."
                )
            if not data.get('guest_first_name') or not data.get('guest_last_name'):
                raise serializers.ValidationError(
                    "Guest first name and last name are required for new guests."
                )
        
        # Validate total occupancy
        adults = data.get('adults', 1)
        children = data.get('children', 0)
        if adults + children > 15:
            raise serializers.ValidationError(
                "Total occupancy exceeds maximum (15 persons)."
            )
        
        return data


class BookedRoomSerializer(serializers.Serializer):
    """One room of a booking of several rooms."""
    room_type_id = serializers.IntegerField()
    adults = serializers.IntegerField(min_value=1, max_value=10, default=1)
    children = serializers.IntegerField(min_value=0, max_value=10, default=0)
    # who sleeps in this room; empty: the person who booked
    guest_name = serializers.CharField(required=False, allow_blank=True, max_length=200)
    room_rate = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True)
    rate_plan_id = serializers.IntegerField(required=False, allow_null=True)

    def validate_room_rate(self, value):
        if value is not None and value <= 0:
            raise serializers.ValidationError('Room rate must be positive.')
        return value


class BookingCreateSerializer(ReservationCreateSerializer):
    """Several rooms in one go, or rooms for a group: dates and guest as for one room."""
    room_type_id = room_rate = rate_plan_id = None
    rooms = BookedRoomSerializer(many=True, min_length=1, max_length=MAX_ROOMS)
    group_id = serializers.IntegerField(required=False, allow_null=True)

    class Meta(ReservationCreateSerializer.Meta):
        fields = ['check_in_date', 'check_out_date', 'special_requests', 'source', 'guest_id', 'guest_first_name',
                  'guest_last_name', 'guest_email', 'guest_phone', 'rooms', 'group_id']
        extra_kwargs = {'source': {'required': False}}


class AddRoomsSerializer(serializers.Serializer):
    rooms = BookedRoomSerializer(many=True, min_length=1, max_length=MAX_ROOMS)


def booking_bills(booking, user):
    """{reservation id: its bill}; None when the user may not see bills or the hotel has none."""
    from api.perms import has_perm, module_on
    from apps.billing.exchange import folio_due
    from apps.billing.models import Folio
    if not module_on(booking.hotel, 'billing') or not has_perm(user, 'billing.view'):
        return None
    bills = {}
    for folio in Folio.objects.filter(reservation__booking=booking).select_related('reservation__hotel').order_by('-pk'):
        bills[folio.reservation_id] = {   # (the first bill when there are several)
            'id': folio.pk, 'folio_number': folio.folio_number, 'status': folio.status,
            'total': f'{folio.total_charges + folio.total_taxes:.2f}', 'paid': f'{folio.total_payments:.2f}',
            'balance': f'{folio_due(folio):.2f}'}
    return bills


def booking_data(booking, user):
    """The whole booking: its rooms with what can be done, their bills, and the totals."""
    from decimal import Decimal
    from apps.core.money import property_currency

    rooms = list(with_reservation_details(booking.reservations.all()).order_by('pk'))
    bills = booking_bills(booking, user)
    rows = []
    for r in rooms:
        line = next(iter(r.rooms.all()), None)
        stay = getattr(r, 'check_in', None)
        room = stay.room if stay else line.room if line else None
        rows.append({
            'id': r.pk, 'confirmation_number': r.confirmation_number, 'status': r.status,
            'guest': {'id': r.guest_id, 'name': r.guest.full_name},
            'room_type': line.room_type_id if line else None, 'room_type_name': line.room_type.name if line else None,
            'room_number': room.room_number if room else None,
            'check_in_date': r.check_in_date.isoformat(), 'check_out_date': r.check_out_date.isoformat(),
            'nights': r.nights, 'adults': r.adults, 'children': r.children, 'total_amount': f'{r.total_amount:.2f}',
            'can_confirm': r.status in CONFIRMABLE, 'can_cancel': r.status in CANCELLABLE,
            'bill': bills.get(r.pk) if bills is not None else None,
        })
    live = [r for r in rooms if r.status not in ('CANCELLED', 'NO_SHOW')]
    group = next((r.group for r in rooms if r.group_id), None)

    def bill_sum(key):
        # money paid in advance on one bill does not pay another: that is not taken off here
        amounts = (Decimal(bill[key]) for bill in bills.values())
        return f'{sum((max(x, Decimal(0)) if key == "balance" else x for x in amounts), Decimal(0)):.2f}'
    return {
        'id': booking.pk, 'code': booking.code, 'created_at': booking.created_at.isoformat(),
        'created_by_name': (booking.created_by.get_full_name() or booking.created_by.email) if booking.created_by else None,
        'guest': GuestSerializer(booking.guest).data,
        'group': {'id': group.pk, 'code': group.code, 'name': group.name} if group else None,
        'check_in_date': min(r.check_in_date for r in live or rooms).isoformat() if rooms else None,
        'check_out_date': max(r.check_out_date for r in live or rooms).isoformat() if rooms else None,
        'currency': property_currency(booking.hotel),
        'rooms': rows,
        'totals': {
            'rooms': len(live), 'statuses': Counter(r.status for r in rooms),
            'price': f'{sum((r.total_amount for r in live), Decimal(0)):.2f}',
            'bills': None if bills is None else {key: bill_sum(key) for key in ('total', 'paid', 'balance')},
        },
    }


# ============= Group Booking Serializers =============

class GroupBookingSerializer(serializers.ModelSerializer):
    """Serializer for group bookings."""
    
    hotel_name = serializers.CharField(source='hotel.name', read_only=True)
    company_name = serializers.CharField(source='company.name', read_only=True, allow_null=True)
    created_by_name = serializers.CharField(source='created_by.get_full_name', read_only=True)
    nights = serializers.SerializerMethodField()
    pickup_percentage = serializers.SerializerMethodField()
    # counted from the group's bookings; only a group from before room types could be
    # chosen still shows the number that was typed
    rooms_picked_up = serializers.SerializerMethodField()
    rooms = serializers.SerializerMethodField()
    # NO_ROOMS, HOLDING, RELEASED, OVER or CANCELLED (apps/reservations/groups.py)
    hold_state = serializers.SerializerMethodField()
    
    class Meta:
        model = GroupBooking
        fields = [
            'id', 'hotel', 'hotel_name', 'name', 'code', 'contact_name',
            'contact_email', 'contact_phone', 'company', 'company_name',
            'check_in_date', 'check_out_date', 'cutoff_date', 'nights',
            'rooms_blocked', 'rooms_picked_up', 'pickup_percentage',
            'status', 'group_rate', 'deposit_required', 'notes',
            'rooms', 'hold_state',
            'created_by', 'created_by_name', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'code', 'created_at', 'updated_at']
    
    def get_nights(self, obj):
        """Calculate number of nights."""
        if obj.check_in_date and obj.check_out_date:
            delta = obj.check_out_date - obj.check_in_date
            return delta.days
        return 0
    
    def get_pickup_percentage(self, obj):
        """Calculate pickup percentage."""
        if obj.rooms_blocked > 0:
            return round((self.get_rooms_picked_up(obj) / obj.rooms_blocked) * 100, 2)
        return 0

    def get_rooms_picked_up(self, obj):
        return sum(picked_up(obj).values()) or (0 if obj.holds.all() else obj.rooms_picked_up)

    def get_rooms(self, obj):
        picked = picked_up(obj)
        left = rooms_left(obj) if self.get_hold_state(obj) == 'HOLDING' else {}
        return [{'room_type': hold.room_type_id, 'room_type_name': hold.room_type.name, 'rooms': hold.rooms,
                 'picked_up': picked[hold.room_type_id], 'left': left.get(hold.room_type_id, 0)}
                for hold in obj.holds.all()]

    def get_hold_state(self, obj):
        return hold_state(obj, obj.holds.all())


def with_group_details(queryset):
    return queryset.select_related('hotel', 'company', 'created_by').prefetch_related(
        'holds__room_type', 'reservations__rooms')


class GroupRoomSerializer(serializers.Serializer):
    room_type = serializers.IntegerField()
    rooms = serializers.IntegerField(min_value=0, max_value=1000)


def _room_counts(value):
    """[{'room_type', 'rooms'}] -> {room type id: rooms}"""
    counts = Counter()
    for row in value:
        counts[row['room_type']] += row['rooms']
    return dict(counts)


def _cutoff_not_past(data, group_hotel, instance=None):
    """A new cut-off date in the past would keep nothing at all."""
    from apps.core.business_date import property_today
    cutoff = data.get('cutoff_date')
    if cutoff and group_hotel and cutoff < property_today(group_hotel) and (
            instance is None or cutoff != instance.cutoff_date):
        raise serializers.ValidationError({'cutoff_date': 'This date has passed already.'})


class GroupBookingCreateSerializer(serializers.ModelSerializer):
    """Create serializer for group bookings."""
    # [{"room_type": id, "rooms": n}]: what the group keeps. Without it (older apps) the
    # group only says how many rooms it wants and keeps none.
    rooms = GroupRoomSerializer(many=True, required=False, write_only=True)
    
    class Meta:
        model = GroupBooking
        fields = [
            'hotel', 'name', 'contact_name', 'contact_email', 'contact_phone',
            'company', 'check_in_date', 'check_out_date', 'cutoff_date',
            'rooms_blocked', 'rooms', 'status', 'group_rate', 'deposit_required', 'notes'
        ]
        # status only changes via the confirm/cancel actions
        read_only_fields = ['status']
        # hotel is forced to the user's property by the view
        extra_kwargs = {'hotel': {'required': False}}
    
    def validate(self, data):
        # Validate dates
        if data['check_out_date'] <= data['check_in_date']:
            raise serializers.ValidationError(
                "Check-out date must be after check-in date"
            )
        
        # Validate cutoff date
        if data.get('cutoff_date'):
            if data['cutoff_date'] > data['check_in_date']:
                raise serializers.ValidationError(
                    "Cutoff date must be before check-in date"
                )
        
        if data.get('rooms') is not None:
            data['rooms'] = _room_counts(data['rooms'])
            data['rooms_blocked'] = sum(data['rooms'].values())
            _cutoff_not_past(data, self.context.get('hotel'))

        # Validate rooms blocked
        if data.get('rooms_blocked', 0) < 1:
            raise serializers.ValidationError(
                "Must block at least 1 room for group booking"
            )
        
        return data
    
    def create(self, validated_data):
        # Generate unique group code with collision-safe retry loop
        import random
        import string
        hotel = validated_data['hotel']
        prefix = hotel.code if hasattr(hotel, 'code') else 'GRP'
        for _ in range(10):
            suffix = ''.join(random.choices(string.digits, k=6))
            code = f"{prefix}{suffix}"
            if not GroupBooking.objects.filter(code=code).exists():
                break
        validated_data['code'] = code

        from apps.reservations.groups import save_group
        counts = validated_data.pop('rooms', None)
        return save_group(GroupBooking(**validated_data), counts)


class GroupBookingUpdateSerializer(serializers.ModelSerializer):
    """Update serializer for group bookings."""
    rooms = GroupRoomSerializer(many=True, required=False, write_only=True)
    
    class Meta:
        model = GroupBooking
        fields = [
            'name', 'contact_name', 'contact_email', 'contact_phone',
            'company', 'check_in_date', 'check_out_date', 'cutoff_date',
            'rooms_blocked', 'rooms', 'rooms_picked_up', 'status', 'group_rate',
            'deposit_required', 'notes'
        ]
        # status / pickup only change via the confirm/cancel/pickup actions
        read_only_fields = ['rooms_picked_up', 'status']
    
    def validate(self, data):
        # Validate dates if provided
        instance = self.instance
        check_in = data.get('check_in_date', instance.check_in_date)
        check_out = data.get('check_out_date', instance.check_out_date)
        
        if check_out <= check_in:
            raise serializers.ValidationError(
                "Check-out date must be after check-in date"
            )
        
        # Validate cutoff date
        cutoff = data.get('cutoff_date')
        if cutoff and cutoff > check_in:
            raise serializers.ValidationError(
                "Cutoff date must be before check-in date"
            )
        
        if instance.status == GroupBooking.Status.CANCELLED:
            raise serializers.ValidationError('This group is cancelled and can no longer be changed.')

        if data.get('rooms') is not None:
            data['rooms'] = _room_counts(data['rooms'])
        elif instance.holds.exists():
            data.pop('rooms_blocked', None)   # the sum of the room types
        _cutoff_not_past(data, instance.hotel, instance)
        return data

    def update(self, instance, validated_data):
        from apps.reservations.groups import save_group
        counts = validated_data.pop('rooms', None)
        for field, value in validated_data.items():
            setattr(instance, field, value)
        return save_group(instance, counts)
