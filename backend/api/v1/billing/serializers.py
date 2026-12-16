from decimal import Decimal
from rest_framework import serializers
from apps.billing.models import RESTAURANT_CATEGORY, Folio, FolioCharge, FolioDiscount, Payment, ChargeCode
from apps.billing.exchange import folio_currencies, folio_due, payment_received
from apps.billing.payments import refundable_amount, refundable_received
from django.db import transaction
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
            'charge_date', 'is_posted', 'reference', 'discount', 'void_of'
        ]
        read_only_fields = ['discount', 'void_of']
    
    def get_total(self, obj):
        """Calculate total including tax."""
        return obj.amount + obj.tax_amount

    def to_representation(self, obj):
        data = super().to_representation(obj)
        line = getattr(obj, 'voided_by_line', None)
        data['voided'] = line and {'reason': line.void_reason, 'by': person_name(line.posted_by),
                                   'date': line.charge_date.isoformat()}
        if obj.charge_code.category == RESTAURANT_CATEGORY:   # charged by a connected restaurant
            from apps.poslink.services import TAX_NOTE
            first = getattr(obj, 'pos_charge', None)
            data['restaurant'] = {'note': TAX_NOTE, 'taken_back': bool(first and first.reversed_at),
                                  'reason': first.reverse_reason if first else ''}
            charge = first or getattr(obj, 'pos_reversal', None)
            if charge:   # the order behind it (api/v1/poslink/views.OrderView)
                data['restaurant'].update(charge=charge.pk, order=charge.order_number)
        return data


def person_name(user):
    return (user.get_full_name() or user.email) if user else ''


class PaymentSerializer(serializers.ModelSerializer):
    """
    A payment, or a refund (negative amount, refund_of set). A voided payment stays in
    the list with status VOIDED and does not count.
    """
    method_label = serializers.CharField(source='get_payment_method_display', read_only=True)
    received_by_name = serializers.SerializerMethodField()
    voided_by_name = serializers.SerializerMethodField()
    company_name = serializers.CharField(source='company_account.company.name', read_only=True, default='')
    refundable_amount = serializers.SerializerMethodField()
    # What was handed over when that was not the property's currency: {currency, amount,
    # rate, unit_currency, rate_text}, else null. ``amount`` is always what it paid of the bill.
    received = serializers.SerializerMethodField()
    refundable_received = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        ref_name = 'PaymentDetail'
        fields = [
            'id', 'payment_number', 'folio', 'payment_method', 'method_label', 'amount', 'status', 'reference',
            'card_last_four', 'payment_date', 'notes', 'received_by_name',
            'company_account', 'company_name', 'loyalty_points',
            'refund_of', 'refund_reason', 'refundable_amount', 'received', 'refundable_received', 'voided_at', 'voided_by_name', 'void_reason',
            'idempotency_key',
        ]

    def get_received_by_name(self, obj):
        return person_name(obj.received_by)

    def get_voided_by_name(self, obj):
        return person_name(obj.voided_by)

    def get_refundable_amount(self, obj):
        return str(refundable_amount(obj))

    def get_received(self, obj):
        return payment_received(obj)

    def get_refundable_received(self, obj):
        left = refundable_received(obj)
        return None if left is None else f'{left:.2f}'


class FolioDiscountSerializer(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()
    cancelled_by_name = serializers.SerializerMethodField()

    class Meta:
        model = FolioDiscount
        fields = [
            'id', 'discount_type', 'value', 'amount', 'tax_amount', 'reason', 'created_by_name', 'created_at',
            'cancelled_at', 'cancelled_by_name', 'cancel_reason',
            'idempotency_key',
        ]

    def get_created_by_name(self, obj):
        return person_name(obj.created_by)

    def get_cancelled_by_name(self, obj):
        return person_name(obj.cancelled_by)


def first_room_number(folio):
    """Number of the first room booked; uses the rooms already loaded with a list."""
    rooms = list(folio.reservation.rooms.all()) if folio.reservation else []
    if not rooms:
        return ''
    first = min(rooms, key=lambda booked: booked.pk)
    return first.room.room_number if first.room else ''


class FolioSerializer(serializers.ModelSerializer):
    charges = FolioChargeSerializer(many=True, read_only=True)
    payments = PaymentSerializer(many=True, read_only=True)
    discounts = FolioDiscountSerializer(many=True, read_only=True)
    guest_name = serializers.CharField(source='guest.full_name', read_only=True)
    room_number = serializers.SerializerMethodField()
    balance = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    left_unpaid = serializers.SerializerMethodField()
    # The balance without a leftover too small to pay (TZS 0.44 is nothing)
    amount_due = serializers.SerializerMethodField()
    second_currency = serializers.SerializerMethodField()
    
    class Meta:
        model = Folio
        fields = [
            'id', 'folio_number', 'folio_type', 'status', 'guest', 'guest_name',
            'room_number', 'total_charges', 'total_taxes', 'total_payments',
            'balance', 'amount_due', 'second_currency', 'charges', 'payments', 'discounts', 'left_unpaid', 'open_date', 'close_date',
            'created_at', 'updated_at'
        ]
        # Totals are computed from charges/payments; status changes only via
        # the close action. Only descriptive fields stay editable.
        read_only_fields = [
            'folio_number', 'status', 'total_charges', 'total_taxes',
            'total_payments', 'open_date', 'close_date', 'created_at', 'updated_at',
        ]
    
    def get_room_number(self, obj):
        return first_room_number(obj)

    def get_amount_due(self, obj):
        return f'{folio_due(obj):.2f}'

    def get_second_currency(self, obj):
        return folio_currencies(obj)['second']

    def get_left_unpaid(self, obj):
        """The guest was checked out with money open: how much, why, who allowed it (else null)."""
        from apps.frontdesk.models import CheckOut
        record = CheckOut.objects.select_related('unpaid_allowed_by').filter(
            check_in__reservation_id=obj.reservation_id, unpaid_amount__gt=0).first() if obj.reservation_id else None
        if record is None:
            return None
        return {'amount': f'{record.unpaid_amount:.2f}', 'reason': record.unpaid_reason,
                'allowed_by': record.unpaid_allowed_by.get_full_name() if record.unpaid_allowed_by else None,
                'date': record.check_out_time}


class FolioListSerializer(serializers.ModelSerializer):
    """Lightweight serializer for folio list view."""
    guest_name = serializers.CharField(source='guest.full_name', read_only=True)
    room_number = serializers.SerializerMethodField()
    balance = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    amount_due = serializers.SerializerMethodField()
    
    class Meta:
        model = Folio
        fields = [
            'id', 'reservation', 'folio_number', 'folio_type', 'status', 'guest_name',
            'room_number', 'total_charges', 'total_payments', 'balance', 'amount_due',
            'open_date', 'close_date'
        ]
    
    def get_room_number(self, obj):
        return first_room_number(obj)

    def get_amount_due(self, obj):
        return f'{folio_due(obj):.2f}'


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
        validated_data['open_date'] = timezone.localdate()
        validated_data['status'] = Folio.Status.OPEN
        
        return Folio.objects.create(**validated_data)


class AddChargeSerializer(serializers.Serializer):
    charge_code_id = serializers.IntegerField()
    description = serializers.CharField(required=False, allow_blank=True, max_length=200)
    quantity = serializers.IntegerField(default=1, min_value=1, max_value=9999)
    unit_price = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal('0'))


class SecondCurrencySerializer(serializers.Serializer):
    """
    For a payment in the hotel's second currency: ``amount`` is then what was received
    in ``currency``, and ``rate_id`` the rate shown to the user (from payment-options).
    """
    currency = serializers.CharField(required=False, allow_blank=True, max_length=3)
    rate_id = serializers.IntegerField(required=False, allow_null=True, min_value=1)


class AddPaymentSerializer(SecondCurrencySerializer):
    payment_method = serializers.ChoiceField(choices=Payment.PaymentMethod.choices)
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal('0.01'))
    reference_number = serializers.CharField(required=False, allow_blank=True, max_length=100)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=500)
    card_last_four = serializers.CharField(required=False, allow_blank=True, max_length=4)
    # CITY_LEDGER: the CompanyAccount that will pay (checked against the folio's hotel)
    company_account = serializers.IntegerField(required=False, allow_null=True, min_value=1)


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
        from apps.billing.services import next_invoice_number
        with transaction.atomic():
            validated_data['invoice_number'] = next_invoice_number(folio.hotel)
            return super().create(validated_data)


class ReasonSerializer(serializers.Serializer):
    """Voiding a payment or cancelling a discount: why."""
    reason = serializers.CharField(max_length=255)


class RefundSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal('0.01'))
    # must name the currency the payment was received in when that was the second one
    currency = serializers.CharField(required=False, allow_blank=True, max_length=3)
    payment_method = serializers.ChoiceField(choices=Payment.PaymentMethod.choices, required=False)
    reference_number = serializers.CharField(required=False, allow_blank=True, max_length=100)
    reason = serializers.CharField(max_length=255)


class DiscountSerializer(serializers.Serializer):
    discount_type = serializers.ChoiceField(choices=FolioDiscount.DiscountType.choices)
    value = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0.01'))
    reason = serializers.CharField(max_length=255)
