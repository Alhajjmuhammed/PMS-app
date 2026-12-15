import re
from decimal import Decimal

from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.filters import SearchFilter, OrderingFilter
from django_filters.rest_framework import DjangoFilterBackend
from django.shortcuts import get_object_or_404
from django.db.models import Prefetch, Q
from apps.billing.company_accounts import why_not, with_balances
from apps.billing.loyalty import points_info
from apps.billing.exchange import currency_of, folio_due, payment_received, second_currency
from apps.billing.models import CompanyAccount, Folio, FolioCharge, FolioDiscount, Payment, ChargeCode
from apps.billing.services import (
    BillingService, InvoiceService, FolioClosedError,
    InsufficientBalanceError
)
from apps.billing.adjustments import DISCOUNT_CODES, apply_discount, cancel_discount
from apps.billing.payments import (
    PaymentError, folio_property, refund_payment, take_payment, void_payment,
)
from api.audit import audit
from api.permissions import IsAccountantOrAbove, CanViewBilling, IsAccountantOrFrontDesk
from api.params import parse_id
from api.perms import HasPerm, PermissionDenied, has_perm
from api.endpoint_perms import SUPERUSER


class ChargeCodeWritePermission(HasPerm):
    """
    Charge codes are global master data shared by every property: anyone with
    billing access may read them, only the system admin may change them
    (see api/endpoint_perms.py).
    """
    fallback = {'GET': 'billing.view', 'WRITE': SUPERUSER}


def idempotency_key(request):
    """
    The key the app made for this payment (body ``idempotency_key`` or header
    ``Idempotency-Key``), or None for apps that do not send one.
    """
    raw = request.data.get('idempotency_key') if hasattr(request.data, 'get') else None
    raw = raw or request.headers.get('Idempotency-Key')
    if raw in (None, ''):
        return None
    if not isinstance(raw, str) or not re.fullmatch(r'[A-Za-z0-9_-]{8,64}', raw.strip()):
        raise ValidationError({'idempotency_key': ['Use 8 to 64 letters, digits, "-" or "_" (for example a UUID).']})
    return raw.strip()


from .serializers import (
    FolioSerializer, FolioListSerializer, FolioCreateSerializer,
    ChargeCodeSerializer, ChargeCodeCreateSerializer,
    AddChargeSerializer, AddPaymentSerializer, PaymentSerializer,
    DiscountSerializer, FolioDiscountSerializer, ReasonSerializer, RefundSerializer, SecondCurrencySerializer,
)


def both_amounts(payment):
    """'TZS 250,000 (100.00)' for the audit log; just the amount in the hotel's own currency."""
    amount = abs(payment.amount)
    if not payment.received_currency:
        return f'{amount}'
    return f'{payment.received_currency} {abs(payment.received_amount):,} ({amount}, {payment.exchange_rate_text})'


def received_extra(payment):
    """The same for the details of the audit log."""
    return {'received': payment_received(payment)} if payment.received_currency else {}


def payments_with_details():
    return Payment.objects.select_related('received_by', 'voided_by', 'company_account__company').prefetch_related('refunds')


def of_property(user, prefix=''):
    """Filter: folios (or rows with a folio, prefix 'folio__') of the user's hotel."""
    prop = user.assigned_property
    if not prop:
        return Q()
    return (Q(**{f'{prefix}reservation__hotel': prop})
            | Q(**{f'{prefix}reservation__isnull': True, f'{prefix}guest__home_property': prop}))


class FolioListCreateView(generics.ListCreateAPIView):
    """List all folios or create a new folio."""
    permission_classes = [IsAuthenticated, CanViewBilling]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['status', 'folio_type', 'guest']
    search_fields = ['folio_number', 'guest__first_name', 'guest__last_name']
    ordering_fields = ['open_date', 'folio_number', 'total_charges']
    ordering = ['-open_date']
    
    def get_queryset(self):
        qs = Folio.objects.select_related('guest__home_property', 'reservation__hotel', 'company') \
                          .prefetch_related('reservation__rooms__room')
        prop = self.request.user.assigned_property
        if prop:
            qs = qs.filter(
                Q(reservation__hotel=prop) |
                Q(reservation__isnull=True, guest__home_property=prop)
            )
        return qs
    
    def get_serializer_class(self):
        if self.request.method == 'POST':
            return FolioCreateSerializer
        return FolioListSerializer
    
    def perform_create(self, serializer):
        prop = self.request.user.assigned_property
        if prop:
            from rest_framework.exceptions import ValidationError
            guest = serializer.validated_data.get('guest')
            if guest and guest.home_property_id and guest.home_property_id != prop.id:
                raise ValidationError({'guest': 'Guest does not belong to your property.'})
            reservation = serializer.validated_data.get('reservation')
            if reservation and reservation.hotel_id != prop.id:
                raise ValidationError({'reservation': 'Reservation does not belong to your property.'})
        serializer.save()

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        # Return full folio data (including id and folio_number) after creation
        full = FolioSerializer(serializer.instance, context={'request': request})
        return Response(full.data, status=status.HTTP_201_CREATED)


class FolioDetailView(generics.RetrieveUpdateAPIView):
    """Retrieve or update a folio."""
    permission_classes = [IsAuthenticated, CanViewBilling]
    serializer_class = FolioSerializer
    
    def get_queryset(self):
        qs = Folio.objects.select_related('guest', 'reservation', 'company') \
                          .prefetch_related('charges__charge_code', 'reservation__rooms__room',
                                            Prefetch('payments', payments_with_details()),
                                            'discounts__created_by', 'discounts__cancelled_by')
        prop = self.request.user.assigned_property
        if prop:
            qs = qs.filter(
                Q(reservation__hotel=prop) |
                Q(reservation__isnull=True, guest__home_property=prop)
            )
        return qs


class ChargeCodeListCreateView(generics.ListCreateAPIView):
    """
    List all charge codes or create a new one.
    
    NOTE: Intentionally GLOBAL - ChargeCode is master data (Room Charge, Food,
    Minibar, Laundry, etc.) shared across all properties. These are standard
    billing categories used system-wide.
    """
    permission_classes = [IsAuthenticated, IsAccountantOrAbove, ChargeCodeWritePermission]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_fields = ['category', 'is_active']
    search_fields = ['code', 'name']
    
    def get_queryset(self):
        # Intentionally global - master billing codes
        qs = ChargeCode.objects.all()
        
        # Filter active only by default
        show_all = self.request.query_params.get('show_all')
        if not show_all:
            qs = qs.filter(is_active=True)
        
        return qs.order_by('category', 'name')
    
    def get_serializer_class(self):
        if self.request.method == 'POST':
            return ChargeCodeCreateSerializer
        return ChargeCodeSerializer


class ChargeCodeDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    Retrieve, update or delete a charge code.
    
    NOTE: Intentionally GLOBAL - ChargeCode is master data shared system-wide.
    """
    permission_classes = [IsAuthenticated, IsAccountantOrAbove, ChargeCodeWritePermission]
    serializer_class = ChargeCodeCreateSerializer
    queryset = ChargeCode.objects.all()


class FolioChargesView(generics.ListAPIView):
    """List all charges for a specific folio."""
    permission_classes = [IsAuthenticated, IsAccountantOrAbove]
    
    def get_serializer_class(self):
        from .serializers import FolioChargeSerializer
        return FolioChargeSerializer
    
    def get_queryset(self):
        folio_id = self.kwargs.get('pk')
        qs = FolioCharge.objects.filter(folio_id=folio_id).select_related('charge_code', 'folio')
        prop = self.request.user.assigned_property
        if prop:
            qs = qs.filter(
                Q(folio__reservation__hotel=prop) |
                Q(folio__reservation__isnull=True, folio__guest__home_property=prop)
            )
        return qs.order_by('-charge_date')


class AddChargeView(APIView):
    permission_classes = [IsAuthenticated, IsAccountantOrAbove]
    
    def post(self, request, pk):
        prop = request.user.assigned_property
        try:
            folio_qs = Folio.objects.all()
            if prop:
                folio_qs = folio_qs.filter(
                    Q(reservation__hotel=prop) |
                    Q(reservation__isnull=True, guest__home_property=prop)
                )
            folio = folio_qs.get(pk=pk)
        except Folio.DoesNotExist:
            return Response({'error': 'Folio not found'}, status=status.HTTP_404_NOT_FOUND)
        
        serializer = AddChargeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        
        try:
            charge_code = ChargeCode.objects.get(pk=data['charge_code_id'])
        except ChargeCode.DoesNotExist:
            return Response({'error': 'Charge code not found'}, status=status.HTTP_404_NOT_FOUND)
        if charge_code.code in DISCOUNT_CODES:
            return Response({'error': 'Give a discount with the Discount button, not as a charge.'},
                            status=status.HTTP_400_BAD_REQUEST)
        
        # Use service layer
        try:
            BillingService.add_charge_to_folio(
                folio=folio,
                charge_code=charge_code,
                unit_price=data['unit_price'],
                quantity=data.get('quantity', 1),
                description=data.get('description'),
                posted_by=request.user
            )
        except FolioClosedError as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        
        return Response(FolioSerializer(folio).data)


def chosen_account(request, folio, raw):
    """The company account named in the request, only of the folio's hotel (else None)."""
    pk = parse_id(raw, 'company_account')
    if pk is None:
        return None
    account = CompanyAccount.objects.filter(pk=pk, property=folio_property(folio)).first()
    if account is None:
        raise ValidationError({'company_account': ['This company has no account at this hotel.']})
    return account


def check_may_use_method(user, method):
    """Paying with points spends the guest's points: that is a permission of its own."""
    if method == Payment.PaymentMethod.LOYALTY_POINTS and not has_perm(user, 'loyalty.redeem'):
        raise PermissionDenied('loyalty.redeem')


class PaymentOptionsView(APIView):
    """
    How this folio can be paid: every payment method with whether it can be used now
    (and if not, why), the guest's points and the company accounts.
    """
    permission_classes = [IsAuthenticated, HasPerm]

    def get(self, request, pk):
        folio = get_object_or_404(
            Folio.objects.filter(of_property(request.user)).select_related('guest', 'reservation__hotel'), pk=pk)
        prop = folio_property(folio)
        loyalty = points_info(folio)
        if loyalty['available'] and not has_perm(request.user, 'loyalty.redeem'):
            loyalty.update(available=False, reason='You may not redeem loyalty points.')
        accounts = []
        for account in with_balances(CompanyAccount.objects.filter(property=prop).select_related(
                'company', 'property')):
            if why_not(account):
                continue
            left = None if account.credit_limit is None else max(account.credit_limit - account.owed, Decimal('0'))
            accounts.append({'id': account.pk, 'name': account.company.name, 'owed': f'{account.owed:.2f}',
                             'credit_limit': None if account.credit_limit is None else f'{account.credit_limit:.2f}',
                             'credit_left': None if left is None else f'{left:.2f}'})
        blocked = {}
        if not loyalty['available']:
            blocked['LOYALTY'] = loyalty['reason']
        if not accounts:
            blocked['CITY_LEDGER'] = 'No company has an active account at this hotel.'
        return Response({
            'folio': folio.pk,
            'balance': f'{folio.balance:.2f}',
            'currency': currency_of(prop),
            'amount_due': f'{folio_due(folio):.2f}',
            # the other currency this hotel takes, with the rate to send back (null: none)
            'second_currency': second_currency(prop, balance=folio_due(folio)),
            'methods': [{
                'value': value, 'label': str(label), 'available': value not in blocked,
                'reason': blocked.get(value, ''), 'reference_required': value in Payment.REFERENCE_REQUIRED,
                'second_currency': value not in Payment.NOT_MONEY,
            } for value, label in Payment.PaymentMethod.choices],
            'loyalty': loyalty,
            'company_accounts': accounts,
        })


class AddPaymentView(APIView):
    permission_classes = [IsAuthenticated, IsAccountantOrAbove]
    
    def post(self, request, pk):
        prop = request.user.assigned_property
        try:
            folio_qs = Folio.objects.all()
            if prop:
                folio_qs = folio_qs.filter(
                    Q(reservation__hotel=prop) |
                    Q(reservation__isnull=True, guest__home_property=prop)
                )
            folio = folio_qs.get(pk=pk)
        except Folio.DoesNotExist:
            return Response({'error': 'Folio not found'}, status=status.HTTP_404_NOT_FOUND)
        
        serializer = AddPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        check_may_use_method(request.user, data['payment_method'])
        account = chosen_account(request, folio, data.get('company_account'))
        
        try:
            payment = take_payment(
                folio,
                amount=data['amount'],
                method=data['payment_method'],
                reference=data.get('reference_number', ''),
                card_last_four=data.get('card_last_four', ''),
                notes=data.get('notes', ''),
                user=request.user,
                key=idempotency_key(request),
                company_account=account,
                currency=data.get('currency', ''),
                rate_id=data.get('rate_id'),
            )
        except PaymentError as e:
            return Response(e.body(), status=e.status)
        except FolioClosedError as e:
            return Response({'error': str(e), 'code': 'FOLIO_CLOSED'}, status=status.HTTP_400_BAD_REQUEST)
        
        return Response({**FolioSerializer(folio).data, 'payment': PaymentSerializer(payment).data,
                         'replayed': getattr(payment, 'replayed', False)})


class FolioMoneyView(APIView):
    """
    Base of the corrections on a folio (void, refund, discount): finds the record in
    the user's hotel, does the change, writes the audit log and answers with the folio.
    """
    permission_classes = [IsAuthenticated, HasPerm]
    serializer_class = None
    model = None

    def change(self, request, obj, data):
        """Do it; returns (result, audit text, audit details)."""
        raise NotImplementedError

    def post(self, request, pk):
        prefix = '' if self.model is Folio else 'folio__'
        obj = get_object_or_404(self.model.objects.filter(of_property(request.user, prefix)), pk=pk)
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            result, text, extra = self.change(request, obj, serializer.validated_data)
        except PaymentError as e:
            return Response(e.body(), status=e.status)
        folio = obj if self.model is Folio else obj.folio
        replayed = getattr(result, 'replayed', False)
        if not replayed:
            audit(request, 'UPDATE', f'Folio {folio.folio_number}: {text}', target=result,
                  prop=folio_property(folio), extra={'folio': folio.pk, **extra})
        key = 'discount' if isinstance(result, FolioDiscount) else 'payment'
        one = FolioDiscountSerializer if key == 'discount' else PaymentSerializer
        return Response({**FolioSerializer(folio).data, key: one(result).data, 'replayed': replayed})


class VoidPaymentView(FolioMoneyView):
    """Mark a payment that was recorded by mistake as voided (it stays in the list)."""
    model = Payment
    serializer_class = ReasonSerializer

    def change(self, request, payment, data):
        void_payment(payment, reason=data['reason'], user=request.user)
        return payment, (f'payment {payment.payment_number} of {both_amounts(payment)} voided: {payment.void_reason}'), {
            **received_extra(payment), 'amount': payment.amount, 'method': payment.payment_method, 'reason': payment.void_reason}


class RefundPaymentView(FolioMoneyView):
    """Record money given back to the guest for a payment."""
    model = Payment
    serializer_class = RefundSerializer

    def change(self, request, payment, data):
        refund = refund_payment(
            payment, amount=data['amount'], reason=data['reason'], method=data.get('payment_method'),
            reference=data.get('reference_number', ''), user=request.user, key=idempotency_key(request),
            currency=data.get('currency', ''))
        return refund, (f'{both_amounts(refund)} of payment {payment.payment_number} refunded by '
                        f'{refund.get_payment_method_display()}: {refund.refund_reason}'), {
            'amount': -refund.amount, 'method': refund.payment_method, 'reason': refund.refund_reason,
            'refund_of': payment.pk, **received_extra(refund)}


class FolioDiscountView(FolioMoneyView):
    """Give a discount (percent or amount, before tax) on the charges of a folio."""
    model = Folio
    serializer_class = DiscountSerializer

    def change(self, request, folio, data):
        discount = apply_discount(
            folio, discount_type=data['discount_type'], value=data['value'], reason=data['reason'],
            user=request.user, key=idempotency_key(request))
        return discount, f'discount of {discount.amount} (tax {discount.tax_amount}): {discount.reason}', {
            'amount': discount.amount, 'tax': discount.tax_amount, 'reason': discount.reason}


class CancelDiscountView(FolioMoneyView):
    model = FolioDiscount
    serializer_class = ReasonSerializer

    def change(self, request, discount, data):
        cancel_discount(discount, reason=data['reason'], user=request.user)
        return discount, f'discount of {discount.amount} cancelled: {discount.cancel_reason}', {
            'amount': discount.amount, 'reason': discount.cancel_reason}


class CloseFolioView(APIView):
    """Close a folio (only when balance is zero)."""
    permission_classes = [IsAuthenticated, IsAccountantOrFrontDesk]

    def _close_folio(self, request, pk):
        prop = request.user.assigned_property
        if prop:
            folio_qs = Folio.objects.filter(
                Q(reservation__hotel=prop) |
                Q(reservation__isnull=True, guest__home_property=prop)
            )
        else:
            folio_qs = Folio.objects.all()
        folio = get_object_or_404(folio_qs, pk=pk)

        # Use service layer
        try:
            BillingService.close_folio(folio, closed_by=request.user)
        except (InsufficientBalanceError, FolioClosedError) as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(FolioSerializer(folio).data)

    def post(self, request, pk):
        return self._close_folio(request, pk)

    def patch(self, request, pk):
        return self._close_folio(request, pk)


class FolioExportView(APIView):
    """Export folio as PDF."""
    permission_classes = [IsAuthenticated, IsAccountantOrAbove]
    
    def get(self, request, pk):
        from django.http import HttpResponse
        import json
        
        prop = request.user.assigned_property
        folio_qs = Folio.objects.select_related(
            'reservation__guest',
            'reservation__hotel'
        ).prefetch_related(
            'charges__charge_code',
            'payments'
        )
        if prop:
            folio_qs = folio_qs.filter(
                Q(reservation__hotel=prop) |
                Q(reservation__isnull=True, guest__home_property=prop)
            )
        folio = get_object_or_404(folio_qs, pk=pk)
        
        # Generate PDF using service layer
        try:
            from io import BytesIO
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import letter
            from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
            from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
            from reportlab.lib.units import inch
            from reportlab.lib.enums import TA_CENTER
            
            buffer = BytesIO()
            doc = SimpleDocTemplate(buffer, pagesize=letter)
            elements = []
            styles = getSampleStyleSheet()
            
            # Title
            title_style = ParagraphStyle(
                'CustomTitle',
                parent=styles['Heading1'],
                fontSize=24,
                textColor=colors.HexColor('#1a1a1a'),
                spaceAfter=30,
                alignment=TA_CENTER
            )
            elements.append(Paragraph(f"Invoice - {folio.folio_number}", title_style))
            elements.append(Spacer(1, 0.3*inch))
            
            # Guest Info
            reservation = folio.reservation
            if reservation and reservation.guest:
                guest_data = [
                    ['Guest:', f"{reservation.guest.first_name} {reservation.guest.last_name}"],
                    ['Email:', reservation.guest.email or 'N/A'],
                    ['Check-in:', reservation.check_in_date.strftime('%Y-%m-%d')],
                    ['Check-out:', reservation.check_out_date.strftime('%Y-%m-%d')],
                ]
            else:
                g = folio.guest
                guest_data = [
                    ['Guest:', f"{g.first_name} {g.last_name}"],
                    ['Email:', g.email or 'N/A'],
                    ['Folio:', folio.folio_number],
                ]
            guest_table = Table(guest_data, colWidths=[1.5*inch, 4*inch])
            guest_table.setStyle(TableStyle([
                ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, -1), 10),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
            ]))
            elements.append(guest_table)
            elements.append(Spacer(1, 0.3*inch))
            
            # Charges Table
            charge_data = [['Date', 'Description', 'Quantity', 'Amount']]
            for charge in folio.charges.all():
                charge_data.append([
                    charge.charge_date.strftime('%Y-%m-%d'),
                    charge.description,
                    str(charge.quantity),
                    f"${charge.amount:.2f}"
                ])
            
            charge_table = Table(charge_data, colWidths=[1*inch, 3*inch, 1*inch, 1.5*inch])
            charge_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                ('ALIGN', (2, 0), (-1, -1), 'RIGHT'),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, -1), 9),
                ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                ('GRID', (0, 0), (-1, -1), 1, colors.black),
            ]))
            elements.append(charge_table)
            elements.append(Spacer(1, 0.2*inch))
            
            # Totals
            totals_data = [
                ['Subtotal:', f"${folio.total_charges:.2f}"],
                ['Taxes:', f"${folio.total_taxes:.2f}"],
                ['Total:', f"${folio.total_charges + folio.total_taxes:.2f}"],
                ['Paid:', f"${folio.total_payments:.2f}"],
                ['Balance:', f"${folio.balance:.2f}"]
            ]
            totals_table = Table(totals_data, colWidths=[4.5*inch, 1.5*inch])
            totals_table.setStyle(TableStyle([
                ('ALIGN', (0, 0), (-1, -1), 'RIGHT'),
                ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, -1), 10),
                ('LINEABOVE', (0, -1), (-1, -1), 2, colors.black),
                ('TOPPADDING', (0, -1), (-1, -1), 10),
            ]))
            elements.append(totals_table)
            
            # Build PDF
            doc.build(elements)
            buffer.seek(0)
            
            response = HttpResponse(buffer.getvalue(), content_type='application/pdf')
            response['Content-Disposition'] = f'attachment; filename="folio_{folio.folio_number}.pdf"'
            return response
            
        except ImportError:
            # Fallback if reportlab not installed
            response = HttpResponse(content_type='application/json')
            response['Content-Disposition'] = f'attachment; filename="folio_{folio.folio_number}.json"'
            data = FolioSerializer(folio).data
            response.write(json.dumps(data, indent=2))
            return response


class InvoiceDetailView(generics.RetrieveAPIView):
    """Get invoice detail."""
    permission_classes = [IsAuthenticated, IsAccountantOrAbove]
    
    def get_serializer_class(self):
        from .serializers import InvoiceSerializer
        return InvoiceSerializer
    
    def get_queryset(self):
        from apps.billing.models import Invoice
        # Return empty queryset for swagger schema generation
        if getattr(self, 'swagger_fake_view', False):
            return Invoice.objects.none()
        return Invoice.objects.all()
    
    def get(self, request, pk):
        from apps.billing.models import Invoice
        from .serializers import InvoiceSerializer
        prop = request.user.assigned_property
        invoice_qs = Invoice.objects.all()
        if prop:
            invoice_qs = invoice_qs.filter(
                Q(folio__reservation__hotel=prop) |
                Q(folio__reservation__isnull=True, folio__guest__home_property=prop)
            )
        try:
            invoice = invoice_qs.get(pk=pk)
        except Invoice.DoesNotExist:
            return Response({'error': 'Invoice not found'}, status=status.HTTP_404_NOT_FOUND)
        
        return Response(InvoiceSerializer(invoice).data)


class InvoicePayView(APIView):
    """Process invoice payment."""
    permission_classes = [IsAuthenticated, IsAccountantOrAbove]
    
    def post(self, request, pk):
        from apps.billing.models import Invoice
        prop = request.user.assigned_property
        invoice_qs = Invoice.objects.all()
        if prop:
            invoice_qs = invoice_qs.filter(
                Q(folio__reservation__hotel=prop) |
                Q(folio__reservation__isnull=True, folio__guest__home_property=prop)
            )
        try:
            invoice = invoice_qs.get(pk=pk)
        except Invoice.DoesNotExist:
            return Response({'error': 'Invoice not found'}, status=status.HTTP_404_NOT_FOUND)
        
        amount = request.data.get('amount')
        payment_method = request.data.get('payment_method', Payment.PaymentMethod.CASH)

        if amount in (None, ''):
            return Response({'error': 'Amount is required'}, status=status.HTTP_400_BAD_REQUEST)
        from rest_framework.exceptions import ValidationError as _VE
        from api.params import parse_decimal
        try:
            amount = parse_decimal(amount, 'amount')
        except _VE as exc:
            return Response({'error': exc.detail['amount'][0]}, status=status.HTTP_400_BAD_REQUEST)
        if amount <= 0:
            return Response({'error': 'Amount must be greater than zero'}, status=status.HTTP_400_BAD_REQUEST)
        if payment_method not in Payment.PaymentMethod.values:
            return Response(
                {'error': f'Invalid payment method. Choose one of: {", ".join(Payment.PaymentMethod.values)}'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        # A retry of a payment that was already recorded (it may have settled the
        # invoice or closed the folio) is answered with that payment.
        key = idempotency_key(request)
        retry = key and Payment.objects.filter(folio_id=invoice.folio_id, idempotency_key=key).exists()
        if invoice.status in ('PAID', 'CANCELLED') and not retry:
            return Response({'error': f'Invoice is already {invoice.status.lower()}'},
                            status=status.HTTP_400_BAD_REQUEST)
        if invoice.folio.status != 'OPEN' and not retry:
            return Response({'error': f'The folio of this invoice is {invoice.folio.status.lower()}; '
                                      'payments can only be added to an open folio.'},
                            status=status.HTTP_400_BAD_REQUEST)

        reference = request.data.get('reference_number') or request.data.get('reference') or ''
        if not isinstance(reference, (str, int)) or len(str(reference)) > 100:
            return Response({'error': 'The reference may have at most 100 characters.'},
                            status=status.HTTP_400_BAD_REQUEST)

        foreign = SecondCurrencySerializer(data=request.data)
        foreign.is_valid(raise_exception=True)
        check_may_use_method(request.user, payment_method)
        account = chosen_account(request, invoice.folio, request.data.get('company_account'))

        # Use service layer
        try:
            payment, invoice = InvoiceService.process_invoice_payment(
                invoice=invoice,
                amount=amount,
                payment_method=payment_method,
                reference_number=str(reference),
                received_by=request.user,
                key=key,
                company_account=account,
                currency=foreign.validated_data.get('currency', ''),
                rate_id=foreign.validated_data.get('rate_id'),
            )
        except PaymentError as e:
            return Response(e.body(), status=e.status)
        except (FolioClosedError, ValueError) as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        
        from .serializers import InvoiceSerializer
        return Response({**InvoiceSerializer(invoice).data, 'payment': PaymentSerializer(payment).data,
                         'replayed': getattr(payment, 'replayed', False)})


class PaymentDetailView(generics.RetrieveAPIView):
    """Get payment detail."""
    permission_classes = [IsAuthenticated, IsAccountantOrAbove]
    
    def get_queryset(self):
        qs = Payment.objects.all()
        if self.request.user.assigned_property:
            qs = qs.filter(
                Q(folio__reservation__hotel=self.request.user.assigned_property) |
                Q(folio__reservation__isnull=True, folio__guest__home_property=self.request.user.assigned_property)
            )
        return qs
    
    def get_serializer_class(self):
        from .serializers import PaymentSerializer
        return PaymentSerializer
    
    def get(self, request, pk):
        from .serializers import PaymentSerializer
        prop = request.user.assigned_property
        payment_qs = Payment.objects.all()
        if prop:
            payment_qs = payment_qs.filter(
                Q(folio__reservation__hotel=prop) |
                Q(folio__reservation__isnull=True, folio__guest__home_property=prop)
            )
        try:
            payment = payment_qs.get(pk=pk)
        except Payment.DoesNotExist:
            return Response({'error': 'Payment not found'}, status=status.HTTP_404_NOT_FOUND)
        
        return Response(PaymentSerializer(payment).data)


class InvoiceListView(generics.ListCreateAPIView):
    """List all invoices and create new ones."""
    permission_classes = [IsAuthenticated, IsAccountantOrAbove]
    
    def get_serializer_class(self):
        from .serializers import InvoiceSerializer
        return InvoiceSerializer
    
    def get(self, request):
        from apps.billing.models import Invoice
        from .serializers import InvoiceSerializer
        
        invoices = Invoice.objects.all().order_by('-created_at')
        if request.user.assigned_property:
            invoices = invoices.filter(
                Q(folio__reservation__hotel=request.user.assigned_property) |
                Q(folio__reservation__isnull=True, folio__guest__home_property=request.user.assigned_property)
            )
        
        # Apply filters
        status_filter = request.query_params.get('status')
        if status_filter:
            invoices = invoices.filter(status=status_filter)
        
        return Response(InvoiceSerializer(invoices, many=True).data)
    
    def post(self, request):
        from apps.billing.models import Folio
        from .serializers import InvoiceSerializer
        from django.db.models import Q
        
        prop = request.user.assigned_property
        folio_id = request.data.get('folio')
        if folio_id and prop:
            try:
                folio_qs = Folio.objects.filter(pk=int(folio_id)).filter(
                    Q(reservation__hotel=prop) |
                    Q(reservation__isnull=True, guest__home_property=prop)
                )
            except (TypeError, ValueError):
                return Response({'error': 'Invalid folio'}, status=status.HTTP_400_BAD_REQUEST)
            if not folio_qs.exists():
                return Response({'error': 'Folio not found'}, status=status.HTTP_404_NOT_FOUND)
        
        serializer = InvoiceSerializer(data=request.data)
        if serializer.is_valid():
            invoice = serializer.save()
            return Response(InvoiceSerializer(invoice).data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class PaymentListView(generics.ListAPIView):
    """List all payments."""
    permission_classes = [IsAuthenticated, IsAccountantOrAbove]
    
    def get_serializer_class(self):
        from .serializers import PaymentSerializer
        return PaymentSerializer
    
    def get_queryset(self):
        request = self.request
        payments = payments_with_details().order_by('-payment_date', '-id')
        
        # Filter by assigned property for multi-tenancy (cover both reservation and standalone folios)
        if request.user.assigned_property:
            payments = payments.filter(
                Q(folio__reservation__hotel=request.user.assigned_property) |
                Q(folio__reservation__isnull=True, folio__guest__home_property=request.user.assigned_property)
            )
        
        # Apply additional filters
        folio_id = request.query_params.get('folio')
        if folio_id:
            payments = payments.filter(folio_id=folio_id)
        
        return payments


class FolioChargeListView(generics.ListAPIView):
    """List all folio charges."""
    permission_classes = [IsAuthenticated, IsAccountantOrAbove]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['folio', 'charge_code', 'is_posted']
    search_fields = ['description', 'folio__folio_number']
    ordering_fields = ['charge_date', 'amount']
    ordering = ['-charge_date']
    
    def get_serializer_class(self):
        from .serializers import FolioChargeSerializer
        return FolioChargeSerializer
    
    def get_queryset(self):
        qs = FolioCharge.objects.select_related('folio', 'charge_code')
        if self.request.user.assigned_property:
            qs = qs.filter(
                Q(folio__reservation__hotel=self.request.user.assigned_property) |
                Q(folio__reservation__isnull=True, folio__guest__home_property=self.request.user.assigned_property)
            )
        return qs
