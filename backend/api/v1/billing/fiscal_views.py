"""
TRA fiscal receipts of folios: recording the receipt issued on the hotel's EFD machine
or VFD app, correcting it (managers, with a reason and history), and finding paid
folios without one. Nothing is sent to the TRA.
"""
from datetime import datetime, time, timedelta

from django.core.validators import RegexValidator, URLValidator
from django.db import IntegrityError, transaction
from django.db.models import Exists, F, Max, OuterRef, Sum
from django.shortcuts import get_object_or_404
from rest_framework import generics, serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from api.audit import audit
from api.params import parse_date
from api.perms import HasPerm
from api.v1.reports.financial import refuse_mixed
from apps.billing.documents import current_invoice
from apps.billing.models import FiscalReceipt, FiscalReceiptChange
from apps.properties.places import word
from apps.core.business_date import property_now, property_today, property_tz
from .document_views import own_folios
from .serializers import first_room_number

# Whoever takes the payment or settles the bill hands out the receipt.
RECORD = ('billing.payment', 'billing.close')
CORRECT = 'billing.fiscal_correct'

_code = RegexValidator(r'^[A-Za-z0-9][A-Za-z0-9/ -]*$', 'Use only letters, numbers, spaces, "-" and "/".')


class ChangeSerializer(serializers.ModelSerializer):
    action = serializers.CharField(source='get_action_display')

    class Meta:
        model = FiscalReceiptChange
        fields = ['action', 'before', 'after', 'reason', 'by_name', 'at']


class FiscalReceiptSerializer(serializers.ModelSerializer):
    receipt_number = serializers.CharField(max_length=50, validators=[_code])
    verification_code = serializers.CharField(max_length=50, validators=[_code])
    verification_url = serializers.CharField(max_length=300, required=False, allow_blank=True)
    changes = ChangeSerializer(many=True, read_only=True)

    class Meta:
        model = FiscalReceipt
        fields = ['id', 'folio', *FiscalReceipt.DETAILS, 'recorded_at', 'is_removed', 'place', 'changes']
        read_only_fields = ['folio', 'place', 'recorded_at', 'is_removed']

    def validate_verification_code(self, value):
        return value.upper()

    def validate_verification_url(self, value):
        if not value:
            return ''
        try:
            URLValidator(schemes=['https'])(value)
        except Exception:
            raise serializers.ValidationError('Enter a full link that starts with https://')
        if '@' in value.split('/')[2]:
            raise serializers.ValidationError('This link is not allowed.')
        return value

    def validate_receipt_date(self, value):
        # one day of slack: the property's time zone may not be set up right
        if value > property_today(self.context['property']) + timedelta(days=1):
            raise serializers.ValidationError('The receipt date is in the future.')
        return value


class ReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=300)


def _log(request, receipt, action, before, after, reason=''):
    user = request.user
    FiscalReceiptChange.objects.create(
        receipt=receipt, action=action, before=before, after=after, reason=reason,
        by=user, by_name=(user.get_full_name() or user.email)[:200])
    audit(request, 'CREATE' if action == 'RECORDED' else 'UPDATE',
          f'{word(receipt.place, "TRA receipt")} {receipt.receipt_number} {action.lower()} on folio {receipt.folio.folio_number}',
          target=receipt, prop=receipt.property, extra={'before': before, 'after': after, 'reason': reason})


def _already_used(data, prop, exclude=None):
    other = FiscalReceipt.objects.filter(
        property=prop, receipt_number=data['receipt_number'], verification_code=data['verification_code'],
        is_removed=False).exclude(pk=exclude).select_related('folio').first()
    where = f' on folio {other.folio.folio_number}' if other else ''
    return Response({'error': f'This receipt is already recorded{where}.', 'code': 'receipt_exists'},
                    status=status.HTTP_400_BAD_REQUEST)


class FolioFiscalReceiptsView(APIView):
    """The fiscal receipts of a folio (removed ones too, marked) / record one."""
    permission_classes = [IsAuthenticated, HasPerm]
    required_perms = {'GET': 'billing.view', 'POST': RECORD}

    def get(self, request, pk):
        folio = get_object_or_404(own_folios(request), pk=pk)
        receipts = folio.fiscal_receipts.prefetch_related('changes')
        return Response(FiscalReceiptSerializer(receipts, many=True).data)

    def post(self, request, pk):
        folio = get_object_or_404(own_folios(request), pk=pk)
        prop = folio.hotel
        if prop is None:
            return Response({'error': 'This folio does not belong to a property.'}, status=status.HTTP_400_BAD_REQUEST)
        serializer = FiscalReceiptSerializer(data=request.data, context={'property': prop})
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                receipt = serializer.save(folio=folio, property=prop, place=prop.location, recorded_by=request.user)
                _log(request, receipt, 'RECORDED', {}, receipt.details())
        except IntegrityError:
            return _already_used(serializer.validated_data, prop)
        return Response(FiscalReceiptSerializer(receipt).data, status=status.HTTP_201_CREATED)


class _ReceiptView(APIView):
    permission_classes = [IsAuthenticated, HasPerm]

    def receipt(self, request, pk):
        """Locked for the change; a removed receipt is not found."""
        return get_object_or_404(
            FiscalReceipt.objects.select_for_update(no_key=True).filter(is_removed=False, folio__in=own_folios(request)), pk=pk)

    def reason(self, request):
        serializer = ReasonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data['reason']


class FiscalReceiptCorrectView(_ReceiptView):
    """Correct a typing mistake. Needs a reason; the old values stay in the history."""
    required_perms = {'PATCH': CORRECT}

    def patch(self, request, pk):
        reason = self.reason(request)
        try:
            with transaction.atomic():
                receipt = self.receipt(request, pk)
                before, prop = receipt.details(), receipt.property
                serializer = FiscalReceiptSerializer(receipt, data=request.data, partial=True,
                                                     context={'property': prop})
                serializer.is_valid(raise_exception=True)
                wanted = {**{f: getattr(receipt, f) for f in FiscalReceipt.DETAILS}, **serializer.validated_data}
                serializer.save()
                if receipt.details() != before:
                    _log(request, receipt, 'CORRECTED', before, receipt.details(), reason)
        except IntegrityError:
            return _already_used(wanted, prop, exclude=pk)
        return Response(FiscalReceiptSerializer(receipt).data)


class FiscalReceiptRemoveView(_ReceiptView):
    """Take a receipt recorded by mistake off the folio. Needs a reason; it stays in the history."""
    required_perms = {'POST': CORRECT}

    @transaction.atomic
    def post(self, request, pk):
        reason = self.reason(request)
        receipt = self.receipt(request, pk)
        receipt.is_removed = True
        receipt.save(update_fields=['is_removed'])
        _log(request, receipt, 'REMOVED', receipt.details(), {}, reason)
        return Response(FiscalReceiptSerializer(receipt).data)


class MissingFolioSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    folio_number = serializers.CharField()
    status = serializers.CharField()
    guest_name = serializers.CharField(source='guest.full_name')
    room_number = serializers.SerializerMethodField()
    invoice_number = serializers.SerializerMethodField()
    total_payments = serializers.DecimalField(max_digits=12, decimal_places=2)
    paid_on = serializers.SerializerMethodField()

    def get_room_number(self, folio):
        return first_room_number(folio)

    def get_invoice_number(self, folio):
        invoice = current_invoice(folio)
        return invoice.invoice_number if invoice else ''

    def get_paid_on(self, folio):
        return property_now(folio.hotel, folio.last_payment).date().isoformat()


class MissingFiscalReceiptsView(generics.ListAPIView):
    """
    Fully paid folios whose last payment is in ?start_date= .. ?end_date= (the hotel's
    dates; default: this month) and that have no fiscal receipt recorded.
    """
    permission_classes = [IsAuthenticated, HasPerm]
    required_perms = {'GET': 'billing.view'}
    serializer_class = MissingFolioSerializer
    filter_backends = []

    def dates(self):
        today = property_today(self.request.user.assigned_property)
        end = parse_date(self.request.query_params, 'end_date', default=today)
        start = parse_date(self.request.query_params, 'start_date', default=end.replace(day=1))
        if start > end:
            raise serializers.ValidationError({'detail': 'The start date is after the end date.'})
        return start, end

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return own_folios(self.request).none()
        start, end = self.dates()
        tz = property_tz(self.request.user.assigned_property)
        receipts = FiscalReceipt.objects.filter(folio=OuterRef('pk'), is_removed=False)
        return own_folios(self.request).filter(
            total_payments__gt=0, total_payments__gte=F('total_charges') + F('total_taxes'),
        ).annotate(last_payment=Max('payments__payment_date')).filter(
            ~Exists(receipts),
            last_payment__gte=datetime.combine(start, time.min, tz),
            last_payment__lt=datetime.combine(end + timedelta(days=1), time.min, tz),
        ).select_related('guest__home_property', 'reservation__hotel').prefetch_related(
            'invoices', 'reservation__rooms__room').order_by('last_payment', 'pk')

    def list(self, request, *args, **kwargs):
        refuse_mixed(request.user)   # the answer has one total
        response = super().list(request, *args, **kwargs)
        start, end = self.dates()
        # over the plain table: the list itself is grouped by folio
        ids = self.get_queryset().order_by().values('pk')
        total = own_folios(request).filter(pk__in=ids).aggregate(total=Sum('total_payments'))['total']
        response.data.update(start_date=start.isoformat(), end_date=end.isoformat(), total_paid=str(total or 0))
        return response
