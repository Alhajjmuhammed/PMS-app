from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters
from django.utils import timezone
from django.db.models import Q, Sum
from decimal import Decimal

from apps.billing.models import CashierShift, CompanySettlement, Payment
from .cashier_shift_serializers import (
    CashierShiftSerializer,
    CashierShiftOpenSerializer,
    CashierShiftCloseSerializer,
    CashierShiftReconcileSerializer
)
from api.permissions import IsAccountantOrAbove, IsAccountantOrPOS
from api.perms import PermissionDenied, has_perm
from api.params import parse_date


CARD_METHODS = ['CREDIT_CARD', 'DEBIT_CARD']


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


def shift_totals(shift, end_time=None):
    """(cash received, card received, mobile money received) for the shift."""
    sources = (shift_payments(shift, end_time), shift_settlements(shift, end_time))

    def received(*methods):
        return sum((source.filter(payment_method__in=methods).aggregate(total=Sum('amount'))['total'] or Decimal('0')
                    for source in sources), Decimal('0'))

    cash, card, mobile = received('CASH'), received(*CARD_METHODS), received(*Payment.MOBILE_MONEY)
    return cash, card, mobile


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
        
        # Filter by date range
        start_date = parse_date(self.request.query_params, 'start_date')
        end_date = parse_date(self.request.query_params, 'end_date')
        
        if start_date:
            queryset = queryset.filter(shift_start__gte=start_date)
        if end_date:
            queryset = queryset.filter(shift_start__lte=end_date)
        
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
        # opening float + cash taken only. (Refunded payments are excluded;
        # there is no separate cash payout record.)
        (shift.total_cash_received, shift.total_card_received,
         shift.total_mobile_received) = shift_totals(shift)
        expected_closing = shift.opening_balance + shift.total_cash_received
        shift.variance = shift.closing_balance - expected_closing
        shift.is_balanced = abs(shift.variance) < 1  # Within $1 tolerance
        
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
        cash_payments, card_payments, mobile_payments = shift_totals(shift)
        
        shift.total_cash_received = cash_payments
        shift.total_card_received = card_payments
        shift.total_mobile_received = mobile_payments
        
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
                'total_variance': float(total_variance)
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
                'by_method': by_method
            }
        })
