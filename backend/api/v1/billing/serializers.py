from decimal import Decimal
from rest_framework import serializers
from apps.billing.models import Folio, FolioCharge, Payment, ChargeCode
from django.utils import timezone
import uuid


class ChargeCodeSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChargeCode
        fields = ['id', 'code', 'name', 'category', 'default_amount', 'is_taxable']


class ChargeCodeCreateSerializer(serializers.ModelSerializer):
    """Serializer for creating charge codes."""
    
    class Meta:
        model = ChargeCode
        fields = ['code', 'name', 'category', 'default_amount', 'is_taxable', 'is_active']
    
    def validate_code(self, value):
        """Validate charge code uniqueness."""
        value = value.strip().upper()
        qs = ChargeCode.objects.filter(code=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("Charge code already exists.")
        return value
    
    def validate_default_amount(self, value):
        """Validate default amount."""
        if value < 0:
            raise serializers.ValidationError("Default amount cannot be negative.")
        return value


class FolioChargeSerializer(serializers.ModelSerializer):
    charge_code_name = serializers.CharField(source='charge_code.name', read_only=True)
    total = serializers.SerializerMethodField()
    
    class Meta:
        model = FolioCharge
        fields = [
            'id', 'charge_code', 'charge_code_name', 'description',
            'quantity', 'unit_price', 'amount', 'tax_amount', 'total',
            'charge_date', 'is_posted', 'reference'
        ]
    
    def get_total(self, obj):
        """Calculate total including tax."""
        return obj.amount + obj.tax_amount


class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        ref_name = 'PaymentDetail'
        fields = [
            'id', 'payment_method', 'amount', 'reference',
            'card_last_four', 'payment_date', 'status'
        ]


class FolioSerializer(serializers.ModelSerializer):
    charges = FolioChargeSerializer(many=True, read_only=True)
    payments = PaymentSerializer(many=True, read_only=True)
    guest_name = serializers.CharField(source='guest.full_name', read_only=True)
    room_number = serializers.SerializerMethodField()
    balance = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    
    class Meta:
        model = Folio
        fields = [
            'id', 'folio_number', 'folio_type', 'status', 'guest', 'guest_name',
            'room_number', 'total_charges', 'total_taxes', 'total_payments',
            'balance', 'charges', 'payments', 'open_date', 'close_date',
            'created_at', 'updated_at'
        ]
        # Totals are computed from charges/payments; status changes only via
        # the close action. Only descriptive fields stay editable.
        read_only_fields = [
            'folio_number', 'status', 'total_charges', 'total_taxes',
            'total_payments', 'open_date', 'close_date', 'created_at', 'updated_at',
        ]
    
    def get_room_number(self, obj):
        if obj.reservation and hasattr(obj.reservation, 'rooms') and obj.reservation.rooms.exists():
            room_reservation = obj.reservation.rooms.first()
            return room_reservation.room.room_number if room_reservation.room else ''
        return ''


class FolioListSerializer(serializers.ModelSerializer):
    """Lightweight serializer for folio list view."""
    guest_name = serializers.CharField(source='guest.full_name', read_only=True)
    room_number = serializers.SerializerMethodField()
    balance = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    
    class Meta:
        model = Folio
        fields = [
            'id', 'folio_number', 'folio_type', 'status', 'guest_name',
            'room_number', 'total_charges', 'total_payments', 'balance',
            'open_date', 'close_date'
        ]
    
    def get_room_number(self, obj):
        if obj.reservation and hasattr(obj.reservation, 'rooms') and obj.reservation.rooms.exists():
            room_reservation = obj.reservation.rooms.first()
            return room_reservation.room.room_number if room_reservation.room else ''
        return ''


class FolioCreateSerializer(serializers.ModelSerializer):
    """Serializer for creating folios."""
    
    class Meta:
        model = Folio
        fields = [
            'folio_type', 'guest', 'company', 'reservation',
            'billing_address', 'notes'
        ]
    
    def validate(self, data):
        """Validate folio creation."""
        guest = data.get('guest')
        reservation = data.get('reservation')
        
        # If reservation provided, ensure it belongs to the guest
        if reservation and reservation.guest_id != guest.id:
            raise serializers.ValidationError({
                'reservation': 'Reservation does not belong to the specified guest.'
            })
        
        # Check if reservation already has a folio
        if reservation and hasattr(reservation, 'folio'):
            raise serializers.ValidationError({
                'reservation': 'Reservation already has a folio.'
            })
        
        return data
    
    def create(self, validated_data):
        """Create folio with auto-generated folio number."""
        # Generate unique folio number
        while True:
            folio_number = f"F-{timezone.now().strftime('%Y%m%d')}-{str(uuid.uuid4())[:8].upper()}"
            if not Folio.objects.filter(folio_number=folio_number).exists():
                break
        
        validated_data['folio_number'] = folio_number
        validated_data['open_date'] = timezone.now().date()
        validated_data['status'] = Folio.Status.OPEN
        
        return Folio.objects.create(**validated_data)


class AddChargeSerializer(serializers.Serializer):
    charge_code_id = serializers.IntegerField()
    description = serializers.CharField(required=False, allow_blank=True)
    quantity = serializers.IntegerField(default=1, min_value=1)
    unit_price = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal('0'))


class AddPaymentSerializer(serializers.Serializer):
    payment_method = serializers.ChoiceField(choices=Payment.PaymentMethod.choices)
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal('0.01'))
    reference_number = serializers.CharField(required=False, allow_blank=True)
    card_last_four = serializers.CharField(required=False, allow_blank=True, max_length=4)


class InvoiceSerializer(serializers.ModelSerializer):
    """Invoice serializer."""
    customer_name = serializers.CharField(source='bill_to_name', read_only=True)
    
    class Meta:
        from apps.billing.models import Invoice
        model = Invoice
        fields = [
            'id', 'invoice_number', 'folio', 'status', 'invoice_date',
            'due_date', 'subtotal', 'tax_amount', 'total',
            'bill_to_name', 'customer_name', 'bill_to_address',
            'notes', 'created_at'
        ]
        # Amounts are derived from the folio, status changes via payment,
        # number/date are assigned by the server.
        read_only_fields = [
            'invoice_number', 'status', 'invoice_date', 'subtotal',
            'tax_amount', 'total', 'created_at',
        ]

    def create(self, validated_data):
        from apps.billing.models import Invoice
        folio = validated_data['folio']
        folio.recalculate_totals()
        validated_data['subtotal'] = folio.total_charges
        validated_data['tax_amount'] = folio.total_taxes
        validated_data['total'] = folio.total_charges + folio.total_taxes
        prefix = 'INV'
        hotel = folio.reservation.hotel if folio.reservation_id else getattr(folio.guest, 'home_property', None)
        if hotel is not None and getattr(hotel, 'code', ''):
            prefix = f'INV-{hotel.code}'
        while True:
            number = f"{prefix}-{timezone.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
            if not Invoice.objects.filter(invoice_number=number).exists():
                break
        validated_data['invoice_number'] = number
        return super().create(validated_data)


class PaymentSerializer(serializers.ModelSerializer):
    """Payment serializer."""
    
    class Meta:
        model = Payment
        ref_name = 'PaymentList'
        fields = [
            'id', 'folio', 'payment_method', 'amount', 'status',
            'reference', 'card_last_four', 'payment_date',
            'notes'
        ]
