from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters
from django.utils import timezone
from django.db.models import Q, Sum
from decimal import Decimal

from apps.billing.exchange import current_rate
from apps.billing.models import CashierShift, CompanySettlement, Payment
from apps.billing.reporting import count_by_currency, day_bounds
from apps.core.money import property_currency
from .cashier_shift_serializers import (
    CashierShiftSerializer,
    CashierShiftOpenSerializer,
    CashierShiftCloseSerializer,
    CashierShiftReconcileSerializer
)
from api.permissions import IsAccountantOrAbove, IsAccountantOrPOS
from api.perms import PermissionDenied, has_perm
from api.params import parse_date


def shift_payments(shift, end_time=None):
    """
    Completed payments taken by this shift's cashier during the shift, on
    folios of the shift's property (the reservation's hotel; for folios with
    no reservation, the guest's home property).
    """
    end_time = end_time or shift.shift_end or timezone.now()
    return Payment.objects.filter(
        Q(folio__reservation__hotel_id=shift.property_id)
        | Q(folio__reservation__isnull=True, folio__guest__home_property_id=shift.property_id),
        received_by_id=shift.user_id,
        status=Payment.Status.COMPLETED,
        payment_date__gte=shift.shift_start,
        payment_date__lte=end_time,
    )


def shift_settlements(shift, end_time=None):
    """What companies paid on their accounts to this cashier during the shift."""
    end_time = end_time or shift.shift_end or timezone.now()
    return CompanySettlement.objects.filter(
        account__property_id=shift.property_id, received_by_id=shift.user_id, status=Payment.Status.COMPLETED,
        payment_date__gte=shift.shift_start, payment_date__lte=end_time,
    )


def shift_by_currency(shift, end_time=None):
    """One row per currency received (apps/billing/reporting.count_by_currency), the hotel's own first."""
    return count_by_currency(property_currency(shift.property), shift_payments(shift, end_time),
                             shift_settlements(shift, end_time))


def set_shift_totals(shift, end_time=None):
    """
    Fill in what the shift received: the totals in the property's currency, and for
    every other currency the money itself. Returns the rows.
    """
    rows = shift_by_currency(shift, end_time)
    shift.total_cash_received, shift.total_card_received, shift.total_mobile_received = (
        sum((Decimal(row[f'{kind}_base']) for row in rows), Decimal('0')) for kind in ('cash', 'card', 'mobile'))
    keys = [f'{kind}{base}' for kind in ('cash', 'card', 'mobile') for base in ('', '_base')]
    others = {code: {**data, **dict.fromkeys(keys, '0.00')} for code, data in shift.other_currencies.items()}
    for row in rows[1:]:
        others.setdefault(row['currency'], {'opening': '0.00'}).update({k: row[k] for k in keys})
    shift.other_currencies = others
    return rows


def count_other_drawers(shift, counted):
    """
    The counted cash of every other currency in the drawer. Returns the currencies that
    were not counted although there must be money of them.
    """
    missing = []
    for code in sorted(set(shift.other_currencies) | set(counted)):
        data = shift.other_currencies.setdefault(code, {'opening': '0.00'})
        expected = Decimal(data['opening']) + Decimal(data.get('cash', '0'))
        if code not in counted:
            if expected:
                missing.append(code)
                continue
            counted = {**counted, code: Decimal('0')}
        data.update(closing=f'{counted[code]:.2f}', variance=f'{counted[code] - expected:.2f}')
    return missing


def accepted_currencies(prop):
    """Other currencies the hotel takes now."""
    rate = current_rate(prop)
    return {rate.second_currency} if rate else set()


class CashierShiftListView(generics.ListAPIView):
    """List all cashier shifts."""
    permission_classes = [IsAuthenticated, IsAccountantOrPOS]
    serializer_class = CashierShiftSerializer
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['user', 'is_balanced']
    ordering_fields = ['shift_start', 'shift_end']
    ordering = ['-shift_start']
    
    def get_queryset(self):
        queryset = CashierShift.objects.select_related(
            'user',
            'property'
        ).filter(property=self.request.user.assigned_property)
        
        # Filter by date range (the hotel's days, the last one included)
        prop = self.request.user.assigned_property
        start_date = parse_date(self.request.query_params, 'start_date')
        end_date = parse_date(self.request.query_params, 'end_date')
        
        if start_date:
            queryset = queryset.filter(shift_start__gte=day_bounds(prop, start_date, start_date)[0])
        if end_date:
            queryset = queryset.filter(shift_start__lt=day_bounds(prop, end_date, end_date)[1])
        
        # Filter open/closed
        is_open = self.request.query_params.get('is_open')
        if is_open == 'true':
            queryset = queryset.filter(shift_end__isnull=True)
        elif is_open == 'false':
            queryset = queryset.filter(shift_end__isnull=False)
        
        return queryset


class CashierShiftDetailView(generics.RetrieveAPIView):
    """Retrieve a cashier shift."""
    permission_classes = [IsAuthenticated, IsAccountantOrPOS]
    serializer_class = CashierShiftSerializer
    
    def get_queryset(self):
        return CashierShift.objects.select_related(
            'user',
            'property'
        ).filter(property=self.request.user.assigned_property)


class OpenCashierShiftView(APIView):
    """Open a new cashier shift."""
    permission_classes = [IsAuthenticated, IsAccountantOrPOS]
    
    def post(self, request):
        # Check if user already has an open shift
        open_shift = CashierShift.objects.filter(
            user=request.user,
            property=request.user.assigned_property,
            shift_end__isnull=True
        ).first()
        
        if open_shift:
            return Response(
                {'error': 'You already have an open shift.', 'shift_id': open_shift.id},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        serializer = CashierShiftOpenSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        shift = serializer.save()
        
        return Response(
            CashierShiftSerializer(shift).data,
            status=status.HTTP_201_CREATED
        )


class CloseCashierShiftView(APIView):
    """Close a cashier shift."""
    permission_classes = [IsAuthenticated, IsAccountantOrPOS]
    required_perms = {'POST': 'cashier.shift'}   # somebody else's shift: cashier.close_others
    
    def post(self, request, pk):
        try:
            shift = CashierShift.objects.get(
                pk=pk,
                property=request.user.assigned_property
            )
        except CashierShift.DoesNotExist:
            return Response(
                {'error': 'Shift not found'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        if shift.shift_end:
            return Response(
                {'error': 'Shift is already closed'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        if shift.user_id != request.user.pk and not has_perm(request.user, 'cashier.close_others'):
            raise PermissionDenied('cashier.close_others', 'You can only close your own shift.')
        
        serializer = CashierShiftCloseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        # Close the shift
        shift.shift_end = timezone.now()
        shift.closing_balance = serializer.validated_data['closing_balance']

        # Totals come from the cashier's own payments during the shift. Card
        # and mobile money never enters the drawer, so the counted cash is compared with
        # opening float + cash taken only. Every currency is counted on its own: the
        # second one is not part of what the drawer must hold in the hotel's currency.
        counted = serializer.validated_data.get('other_balances', {})
        set_shift_totals(shift)
        unknown = sorted(set(counted) - set(shift.other_currencies) - accepted_currencies(shift.property))
        if unknown:
            return Response({'error': f'No money was taken in {", ".join(unknown)}.', 'code': 'UNKNOWN_CURRENCY'},
                            status=status.HTTP_400_BAD_REQUEST)
        missing = count_other_drawers(shift, counted)
        if missing:
            return Response(
                {'error': f'Count the cash in {" and ".join(missing)} too, and enter it before closing the shift.',
                 'code': 'COUNT_REQUIRED', 'currencies': missing}, status=status.HTTP_400_BAD_REQUEST)
        shift.variance = shift.closing_balance - shift.expected_cash()
        variances = [shift.variance] + [Decimal(d['variance']) for d in shift.other_currencies.values()]
        shift.is_balanced = all(abs(v) < 1 for v in variances)  # within 1 of the currency
        
        if serializer.validated_data.get('notes'):
            shift.notes = serializer.validated_data['notes']
        
        shift.save()
        
        return Response(CashierShiftSerializer(shift).data)


class ReconcileCashierShiftView(APIView):
    """Reconcile cash and card transactions for a shift."""
    permission_classes = [IsAuthenticated, IsAccountantOrAbove]
    
    def post(self, request, pk):
        try:
            shift = CashierShift.objects.get(
                pk=pk,
                property=request.user.assigned_property
            )
        except CashierShift.DoesNotExist:
            return Response(
                {'error': 'Shift not found'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        serializer = CashierShiftReconcileSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        # Calculate actual totals from this cashier's payments in the shift
        rows = set_shift_totals(shift)
        # What must be there in the hotel's currency; the other currencies have their own lines.
        cash_payments, card_payments, mobile_payments = (Decimal(rows[0][k]) for k in ('cash', 'card', 'mobile'))
        
        # Compare with actual counts
        actual_cash = serializer.validated_data['actual_cash']
        actual_card = serializer.validated_data['actual_card']
        
        cash_variance = actual_cash - cash_payments
        card_variance = actual_card - card_payments
        total_variance = cash_variance + card_variance
        # Mobile money is compared only when the app sent a figure for it.
        actual_mobile = serializer.validated_data.get('actual_mobile')
        mobile_variance = actual_mobile - mobile_payments if actual_mobile is not None else None
        if mobile_variance is not None:
            total_variance += mobile_variance
        
        counted = serializer.validated_data.get('actual_other_cash', {})
        other_cash = {}
        for row in rows[1:]:
            actual = counted.get(row['currency'])
            other_cash[row['currency']] = {
                'expected_cash': float(row['cash']), 'actual_cash': None if actual is None else float(actual),
                'cash_variance': None if actual is None else float(actual - Decimal(row['cash'])),
            }
        
        if serializer.validated_data.get('notes'):
            shift.notes += f"\n\nReconciliation: {serializer.validated_data['notes']}"
        
        shift.save()
        
        return Response({
            'shift': CashierShiftSerializer(shift).data,
            'reconciliation': {
                'expected_cash': float(cash_payments),
                'actual_cash': float(actual_cash),
                'cash_variance': float(cash_variance),
                'expected_card': float(card_payments),
                'actual_card': float(actual_card),
                'card_variance': float(card_variance),
                'expected_mobile': float(mobile_payments),
                'actual_mobile': float(actual_mobile) if actual_mobile is not None else None,
                'mobile_variance': float(mobile_variance) if mobile_variance is not None else None,
                'total_variance': float(total_variance),
                'other_currencies': other_cash,
            }
        })


class CurrentShiftView(APIView):
    """Get the current user's open shift."""
    permission_classes = [IsAuthenticated, IsAccountantOrPOS]
    
    def get(self, request):
        shift = CashierShift.objects.filter(
            user=request.user,
            property=request.user.assigned_property,
            shift_end__isnull=True
        ).select_related('property').first()
        
        if not shift:
            return Response(
                {'message': 'No open shift'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        return Response(CashierShiftSerializer(shift).data)


class CashierShiftSummaryView(APIView):
    """Get cashier shift summary for a specific shift."""
    permission_classes = [IsAuthenticated, IsAccountantOrAbove]
    
    def get(self, request, pk):
        try:
            shift = CashierShift.objects.get(
                pk=pk,
                property=request.user.assigned_property
            )
        except CashierShift.DoesNotExist:
            return Response(
                {'error': 'Shift not found'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        # Get payments during shift
        end_time = shift.shift_end if shift.shift_end else timezone.now()
        
        payments = shift_payments(shift, end_time)
        settlements = shift_settlements(shift, end_time)
        
        total_payments = payments.count() + settlements.count()
        total_amount = sum(qs.aggregate(total=Sum('amount'))['total'] or 0 for qs in (payments, settlements))
        
        by_method = {}
        for method, label in Payment.PaymentMethod.choices:
            found = [qs.filter(payment_method=method) for qs in (payments, settlements)]
            by_method[method] = {
                'label': label,
                'count': sum(qs.count() for qs in found),
                'amount': float(sum(qs.aggregate(total=Sum('amount'))['total'] or 0 for qs in found))
            }
        
        return Response({
            'shift': CashierShiftSerializer(shift).data,
            'summary': {
                'total_payments': total_payments,
                'total_amount': float(total_amount),
                'by_method': by_method,
                'by_currency': shift_by_currency(shift, end_time),
            }
        })
