"""
Views for Guests Enhanced Module
"""
from decimal import Decimal

from rest_framework import generics, serializers, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.db import transaction
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters
from django.db.models import F, Q, Sum

from apps.billing.loyalty import paying_program, set_point_value
from apps.core.money import money, property_currency
from apps.guests.models import (
    GuestPreference, GuestDocument, Company,
    LoyaltyProgram, LoyaltyTier, LoyaltyTransaction, Guest
)
from api.audit import audit
from api.guest_id import GuestDocumentAccessMixin
from .guests_serializers import (
    GuestPreferenceSerializer,
    GuestDocumentSerializer,
    CompanySerializer,
    LoyaltyProgramSerializer,
    LoyaltyTierSerializer,
    LoyaltyTransactionSerializer,
    MAX_POINTS_PER_TRANSACTION,
)
from api.permissions import IsAdminOrManager, IsFrontDeskOrAbove
from api.perms import HasPerm


# ===== Guest Preferences =====

class GuestPreferenceListCreateView(generics.ListCreateAPIView):
    """List all guest preferences or create new preference."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = GuestPreferenceSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['guest', 'category']
    search_fields = ['preference', 'notes']
    
    def get_queryset(self):
        qs = GuestPreference.objects.all().select_related('guest')
        if self.request.user.assigned_property:
            qs = qs.filter(guest__home_property=self.request.user.assigned_property)
        return qs


class GuestPreferenceDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a guest preference."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = GuestPreferenceSerializer
    
    def get_queryset(self):
        qs = GuestPreference.objects.all().select_related('guest')
        if self.request.user.assigned_property:
            qs = qs.filter(guest__home_property=self.request.user.assigned_property)
        return qs


class GuestPreferencesByGuestView(generics.ListAPIView):
    """Get preferences for a specific guest."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = GuestPreferenceSerializer
    
    def get_queryset(self):
        guest_id = self.kwargs.get('guest_id')
        qs = GuestPreference.objects.filter(guest_id=guest_id)
        if self.request.user.assigned_property:
            qs = qs.filter(guest__home_property=self.request.user.assigned_property)
        return qs


# ===== Guest Documents =====

class GuestDocumentListCreateView(GuestDocumentAccessMixin, generics.ListCreateAPIView):
    """List all guest documents or create new document."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = GuestDocumentSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['guest', 'document_type']
    search_fields = ['document_number', 'issuing_country']
    ordering_fields = ['issue_date', 'expiry_date']
    ordering = ['-issue_date']
    
    def get_queryset(self):
        qs = GuestDocument.objects.all().select_related('guest')
        if self.request.user.assigned_property:
            qs = qs.filter(guest__home_property=self.request.user.assigned_property)
        return qs


class GuestDocumentDetailView(GuestDocumentAccessMixin, generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a guest document."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = GuestDocumentSerializer
    
    def get_queryset(self):
        qs = GuestDocument.objects.all().select_related('guest')
        if self.request.user.assigned_property:
            qs = qs.filter(guest__home_property=self.request.user.assigned_property)
        return qs


class GuestDocumentsByGuestView(GuestDocumentAccessMixin, generics.ListAPIView):
    """Get documents for a specific guest."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = GuestDocumentSerializer
    pagination_class = None
    
    def get_queryset(self):
        guest_id = self.kwargs.get('guest_id')
        qs = GuestDocument.objects.filter(guest_id=guest_id).order_by('-issue_date')
        if self.request.user.assigned_property:
            qs = qs.filter(guest__home_property=self.request.user.assigned_property)
        return qs


# ===== Companies =====

def company_of(prop):
    """Filter: companies this hotel knows - through a guest or an account it opened for them."""
    return Q(guests__home_property=prop) | Q(accounts__property=prop)


class CompanyListCreateView(generics.ListCreateAPIView):
    """List all companies or create new company."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = CompanySerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['company_type', 'is_active']
    search_fields = ['name', 'code', 'contact_person', 'email']
    ordering_fields = ['name', 'created_at']
    ordering = ['name']
    
    def get_queryset(self):
        qs = Company.objects.all().prefetch_related('guests')
        if self.request.user.assigned_property:
            qs = qs.filter(company_of(self.request.user.assigned_property)).distinct()
        return qs


def company_shared_with_other_property(company, prop):
    """
    True if anything linked to ``company`` (guests, reservations, folios, ...)
    belongs to a property other than ``prop`` (rows with no property count as
    not ours). Companies are global records, so a property may only change or
    delete one that is used exclusively by itself.
    """
    from api.scoping import property_path
    for rel in company._meta.related_objects:
        if not (rel.one_to_many or rel.one_to_one):
            continue
        path = property_path(rel.related_model)
        if path is None:
            continue
        linked = rel.related_model.objects.filter(**{rel.field.name: company})
        if linked.exclude(**{path: prop}).exists():
            return True
    return False


class CompanyDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a company."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = CompanySerializer
    
    def get_queryset(self):
        qs = Company.objects.all()
        if self.request.user.assigned_property:
            qs = qs.filter(company_of(self.request.user.assigned_property)).distinct()
        return qs

    def _check_exclusive(self, company):
        user = self.request.user
        prop = user.assigned_property
        if user.is_superuser or prop is None:
            return
        if company_shared_with_other_property(company, prop):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                'This company is also used by another property, so it can only be '
                'changed by a system administrator.'
            )

    def perform_update(self, serializer):
        self._check_exclusive(serializer.instance)
        serializer.save()

    def perform_destroy(self, instance):
        self._check_exclusive(instance)
        instance.delete()


class ActiveCompaniesView(generics.ListAPIView):
    """List active companies."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = CompanySerializer
    filter_backends = [filters.SearchFilter]
    search_fields = ['name', 'code']
    
    def get_queryset(self):
        qs = Company.objects.filter(is_active=True).order_by('name')
        if self.request.user.assigned_property:
            qs = qs.filter(company_of(self.request.user.assigned_property)).distinct()
        return qs


# ===== Loyalty Programs =====

class LoyaltyProgramListCreateView(generics.ListCreateAPIView):
    """List all loyalty programs or create new program."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = LoyaltyProgramSerializer
    filter_backends = [filters.SearchFilter]
    search_fields = ['name']
    
    def get_queryset(self):
        return LoyaltyProgram.objects.filter(
            property=self.request.user.assigned_property
        ).prefetch_related('tiers')
    
    def perform_create(self, serializer):
        serializer.save(property=self.request.user.assigned_property)


class LoyaltyProgramDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a loyalty program."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = LoyaltyProgramSerializer
    
    def get_queryset(self):
        return LoyaltyProgram.objects.filter(
            property=self.request.user.assigned_property
        )


class ActiveLoyaltyProgramsView(generics.ListAPIView):
    """List active loyalty programs."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = LoyaltyProgramSerializer
    
    def get_queryset(self):
        return LoyaltyProgram.objects.filter(
            property=self.request.user.assigned_property,
            is_active=True
        )


class PointValueSerializer(serializers.Serializer):
    # Empty (null): points cannot pay a bill
    point_value = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0.01'), allow_null=True)


class LoyaltyPointValueView(APIView):
    """What one loyalty point is worth when a guest pays a bill with points: GET and PUT {"point_value": "50" | null}."""
    permission_classes = [IsAuthenticated, HasPerm]

    def _answer(self, prop):
        program = paying_program(prop)
        return Response({'point_value': str(program.point_value) if program else None,
                         'currency': property_currency(prop)})

    def get(self, request):
        return self._answer(request.user.assigned_property)

    def put(self, request):
        prop = request.user.assigned_property
        if prop is None:
            return Response({'error': 'Choose a property first.'}, status=status.HTTP_400_BAD_REQUEST)
        serializer = PointValueSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        before, after = set_point_value(prop, serializer.validated_data['point_value'])
        if before != after:
            old, new = (money(v, prop) if v else 'not set' for v in (before, after))
            audit(request, 'UPDATE', f'Value of a loyalty point: {old} -> {new}', target=prop, prop=prop,
                  extra={'before': before, 'after': after})
        return self._answer(prop)


# ===== Loyalty Tiers =====

class LoyaltyTierListCreateView(generics.ListCreateAPIView):
    """List all loyalty tiers or create new tier."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = LoyaltyTierSerializer
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['program']
    ordering = ['min_points']
    
    def get_queryset(self):
        return LoyaltyTier.objects.filter(
            program__property=self.request.user.assigned_property
        ).select_related('program')


class LoyaltyTierDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a loyalty tier."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = LoyaltyTierSerializer
    
    def get_queryset(self):
        return LoyaltyTier.objects.filter(
            program__property=self.request.user.assigned_property
        ).select_related('program')


class LoyaltyTiersByProgramView(generics.ListAPIView):
    """Get tiers for a specific program."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = LoyaltyTierSerializer
    
    def get_queryset(self):
        program_id = self.kwargs.get('program_id')
        return LoyaltyTier.objects.filter(
            program_id=program_id,
            program__property=self.request.user.assigned_property
        ).order_by('min_points')


# ===== Loyalty Transactions =====

class LoyaltyTransactionListCreateView(generics.ListCreateAPIView):
    """List all loyalty transactions or create new transaction."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = LoyaltyTransactionSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['guest', 'transaction_type']
    search_fields = ['description', 'reference']
    ordering_fields = ['created_at', 'points']
    ordering = ['-created_at']
    
    def get_queryset(self):
        qs = LoyaltyTransaction.objects.all().select_related('guest')
        if self.request.user.assigned_property:
            qs = qs.filter(guest__home_property=self.request.user.assigned_property)
        return qs


class LoyaltyTransactionDetailView(generics.RetrieveAPIView):
    """Retrieve a loyalty transaction."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = LoyaltyTransactionSerializer
    
    def get_queryset(self):
        qs = LoyaltyTransaction.objects.all().select_related('guest')
        if self.request.user.assigned_property:
            qs = qs.filter(guest__home_property=self.request.user.assigned_property)
        return qs


class LoyaltyTransactionsByGuestView(generics.ListAPIView):
    """Get transactions for a specific guest."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = LoyaltyTransactionSerializer
    
    def get_queryset(self):
        guest_id = self.kwargs.get('guest_id')
        qs = LoyaltyTransaction.objects.filter(guest_id=guest_id).order_by('-created_at')
        if self.request.user.assigned_property:
            qs = qs.filter(guest__home_property=self.request.user.assigned_property)
        return qs


# ===== Loyalty Actions =====

def _positive_int(raw):
    """Parse a positive whole number of points; None if invalid."""
    if isinstance(raw, bool):
        return None
    try:
        value = int(str(raw).strip())  # rejects "12.5", "1e3", "abc", None
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


class EarnLoyaltyPointsView(APIView):
    """Earn loyalty points for a guest."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    
    def post(self, request, guest_id):
        prop = request.user.assigned_property
        try:
            guest_qs = Guest.objects.filter(home_property=prop) if prop else Guest.objects.all()
            guest = guest_qs.get(id=guest_id)
            
            points = _positive_int(request.data.get('points'))
            description = request.data.get('description', 'Points earned')
            reference = request.data.get('reference', '')
            
            if points is None:
                return Response(
                    {'error': 'Points must be a positive whole number'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            if points > MAX_POINTS_PER_TRANSACTION:
                return Response(
                    {'error': f'At most {MAX_POINTS_PER_TRANSACTION:,} points per transaction'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            
            # Create transaction and update balance atomically (select_for_update prevents double-earn)
            with transaction.atomic():
                guest = guest_qs.select_for_update(no_key=True).get(id=guest_id)
                tx = LoyaltyTransaction.objects.create(
                    guest=guest,
                    transaction_type='EARN',
                    points=points,
                    description=description,
                    reference=reference,
                    balance_after=guest.loyalty_points + points
                )
                guest.loyalty_points = F('loyalty_points') + points
                guest.save(update_fields=['loyalty_points'])
            
            serializer = LoyaltyTransactionSerializer(tx)
            return Response(serializer.data, status=status.HTTP_201_CREATED)
            
        except Guest.DoesNotExist:
            return Response(
                {'error': 'Guest not found'},
                status=status.HTTP_404_NOT_FOUND
            )


class RedeemLoyaltyPointsView(APIView):
    """Redeem loyalty points for a guest."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    
    def post(self, request, guest_id):
        prop = request.user.assigned_property
        try:
            guest_qs = Guest.objects.filter(home_property=prop) if prop else Guest.objects.all()
            guest = guest_qs.get(id=guest_id)
            
            points = _positive_int(request.data.get('points'))
            description = request.data.get('description', 'Points redeemed')
            reference = request.data.get('reference', '')
            
            if points is None:
                return Response(
                    {'error': 'Points must be a positive whole number'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            
            # Redeem atomically — select_for_update prevents double-spend race condition
            with transaction.atomic():
                guest = guest_qs.select_for_update(no_key=True).get(id=guest_id)
                if guest.loyalty_points < points:
                    return Response(
                        {'error': 'Insufficient loyalty points'},
                        status=status.HTTP_400_BAD_REQUEST
                    )
                tx = LoyaltyTransaction.objects.create(
                    guest=guest,
                    transaction_type='REDEEM',
                    points=-points,
                    description=description,
                    reference=reference,
                    balance_after=guest.loyalty_points - points
                )
                guest.loyalty_points = F('loyalty_points') - points
                guest.save(update_fields=['loyalty_points'])
            
            serializer = LoyaltyTransactionSerializer(tx)
            return Response(serializer.data, status=status.HTTP_201_CREATED)
            
        except Guest.DoesNotExist:
            return Response(
                {'error': 'Guest not found'},
                status=status.HTTP_404_NOT_FOUND
            )


class GuestLoyaltyDashboardView(APIView):
    """Get loyalty dashboard for a guest."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    
    def get(self, request, guest_id):
        prop = request.user.assigned_property
        try:
            guest_qs = Guest.objects.filter(home_property=prop) if prop else Guest.objects.all()
            guest = guest_qs.get(id=guest_id)
            
            # Calculate totals
            transactions = LoyaltyTransaction.objects.filter(guest=guest)
            earned = transactions.filter(transaction_type='EARN').aggregate(
                total=Sum('points')
            )['total'] or 0
            redeemed = transactions.filter(transaction_type='REDEEM').aggregate(
                total=Sum('points')
            )['total'] or 0
            
            # Get recent transactions
            recent = transactions.order_by('-created_at')[:10]
            
            data = {
                'guest_id': guest.id,
                'guest_name': guest.full_name,
                'loyalty_number': guest.loyalty_number or '',
                'loyalty_tier': guest.loyalty_tier or '',
                'loyalty_points': guest.loyalty_points,
                'total_earned': earned,
                'total_redeemed': abs(redeemed),
                'recent_transactions': LoyaltyTransactionSerializer(recent, many=True).data
            }
            
            return Response(data)
            
        except Guest.DoesNotExist:
            return Response(
                {'error': 'Guest not found'},
                status=status.HTTP_404_NOT_FOUND
            )
