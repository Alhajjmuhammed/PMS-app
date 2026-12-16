from rest_framework import generics
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.filters import SearchFilter, OrderingFilter
from django_filters.rest_framework import DjangoFilterBackend
from django.db.models import Count, OuterRef, Q, Subquery, Sum
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from apps.guests.models import Guest, GuestDocument, GuestPreference, Company, LoyaltyProgram, LoyaltyTier, LoyaltyTransaction
from apps.guests.phone import with_phone
from apps.reservations.models import Reservation
from api.locking import LockedUpdateMixin
from api.permissions import IsFrontDeskOrAbove
from api.guest_id import GuestDocumentAccessMixin, may_see_guest_id
from .serializers import (
    STAYED, hotel_charges,
    GuestSerializer, GuestCreateSerializer, GuestDocumentSerializer,
    GuestPreferenceSerializer, GuestPreferenceCreateSerializer,
    CompanySerializer, CompanyListSerializer,
    LoyaltyProgramSerializer, LoyaltyProgramCreateSerializer,
    LoyaltyTierSerializer, LoyaltyTransactionSerializer,
    LoyaltyTransactionCreateSerializer
)


class GuestSearchFilter(SearchFilter):
    """?search= covers the ID number only for people who may see it (guests.documents):
    otherwise a hit would reveal the number."""

    def get_search_fields(self, view, request):
        fields = super().get_search_fields(view, request) or []
        if may_see_guest_id(request.user):
            return fields
        return [f for f in fields if f.lstrip('^=@$') != 'id_number']


def with_history(guests):
    """The stays and charges of every guest of a list, read at once."""
    stays = Reservation.objects.filter(guest=OuterRef('pk'), status__in=STAYED).order_by().values('guest').annotate(
        n=Count('pk')).values('n')
    charges = hotel_charges(folio__guest=OuterRef('pk')).order_by().values('folio__guest').annotate(
        x=Sum('amount')).values('x')
    return guests.annotate(stays_count=Coalesce(Subquery(stays), 0), charges_total=Subquery(charges))


class GuestListView(generics.ListCreateAPIView):
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = GuestSerializer
    queryset = Guest.objects.all()
    filter_backends = [DjangoFilterBackend, GuestSearchFilter, OrderingFilter]
    filterset_fields = ['nationality', 'is_blacklisted']
    search_fields = ['first_name', 'last_name', 'email', 'phone', 'id_number']
    ordering_fields = ['created_at', 'last_name', ('stays_count', 'total stays')]
    ordering = ['-created_at']

    def get_serializer_class(self):
        if self.request.method == 'POST':
            return GuestCreateSerializer
        return GuestSerializer

    def get_queryset(self):
        qs = Guest.objects.prefetch_related('preferences')
        prop = self.request.user.assigned_property
        if prop:
            qs = qs.filter(home_property=prop)

        vip_only = self.request.query_params.get('vip_only')
        if vip_only == 'true':
            qs = qs.filter(vip_level__gt=0)

        return with_history(qs)

    def perform_create(self, serializer):
        serializer.save(home_property=self.request.user.assigned_property)


class GuestDetailView(LockedUpdateMixin, generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = GuestSerializer

    def get_queryset(self):
        qs = Guest.objects.prefetch_related('reservations', 'documents', 'preferences')
        prop = self.request.user.assigned_property
        if prop:
            qs = qs.filter(home_property=prop)
        return qs

    def perform_destroy(self, instance):
        # The guest's history (reservations, stays, folios) is kept: such a guest cannot
        # be deleted (the database protects those rows) - say so instead of failing.
        from rest_framework.exceptions import ValidationError
        reservations = instance.reservations.count()
        if reservations:
            raise ValidationError({'detail': f'This guest has {reservations} reservation(s) and cannot be '
                                             'deleted. Their history is kept for the records.',
                                   'code': 'guest_in_use'})
        from django.db import transaction
        from django.db.models import ProtectedError
        from api.exceptions import in_use_message
        try:
            with transaction.atomic():
                instance.delete()
        except ProtectedError as exc:
            raise ValidationError({'detail': in_use_message(exc, 'This guest'), 'code': 'guest_in_use'})


class GuestCreateView(generics.CreateAPIView):
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = GuestCreateSerializer

    def perform_create(self, serializer):
        serializer.save(home_property=self.request.user.assigned_property)


class GuestSearchView(APIView):
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    
    def get(self, request):
        query = request.query_params.get('q', '')
        
        if len(query) < 2:
            return Response({'results': []})
        
        guests = Guest.objects.filter(
            Q(first_name__icontains=query) |
            Q(last_name__icontains=query) |
            Q(email__icontains=query) |
            Q(phone__icontains=query)
        )
        
        prop = request.user.assigned_property
        mine = Guest.objects.filter(home_property=prop) if prop else Guest.objects.all()
        # the same number written another way: 0712 345 678 finds +255712345678
        guests = mine.filter(Q(pk__in=guests.values('pk')) | Q(pk__in=with_phone(mine, query).values('pk')))[:20]
        
        return Response({
            'results': GuestSerializer(guests, many=True, context={'request': request}).data
        })


class GuestDocumentListView(GuestDocumentAccessMixin, generics.ListCreateAPIView):
    """List and upload guest documents."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = GuestDocumentSerializer
    
    def get_queryset(self):
        guest_id = self.kwargs.get('guest_id')
        qs = GuestDocument.objects.filter(guest_id=guest_id)
        if self.request.user.assigned_property:
            qs = qs.filter(guest__home_property=self.request.user.assigned_property)
        return qs
    
    def perform_create(self, serializer):
        guest_id = self.kwargs.get('guest_id')
        prop = self.request.user.assigned_property
        if prop:
            guest_qs = Guest.objects.filter(home_property=prop)
        else:
            guest_qs = Guest.objects.all()
        guest = get_object_or_404(guest_qs, pk=guest_id)
        serializer.save(guest=guest)


class GuestDocumentDetailView(GuestDocumentAccessMixin, generics.RetrieveDestroyAPIView):
    """Retrieve or delete a specific guest document."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = GuestDocumentSerializer
    lookup_url_kwarg = 'document_id'
    
    def get_queryset(self):
        qs = GuestDocument.objects.filter(guest_id=self.kwargs.get('guest_id'))
        if self.request.user.assigned_property:
            qs = qs.filter(guest__home_property=self.request.user.assigned_property)
        return qs


class CompanyListCreateView(generics.ListCreateAPIView):
    """List all companies or create a new company."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['company_type', 'is_active']
    search_fields = ['name', 'code', 'contact_person', 'email']
    ordering_fields = ['name', 'created_at', 'credit_limit']
    ordering = ['name']
    
    def get_queryset(self):
        qs = Company.objects.all()
        if self.request.user.assigned_property:
            qs = qs.filter(guests__home_property=self.request.user.assigned_property).distinct()
        return qs
    
    def get_serializer_class(self):
        if self.request.method == 'GET':
            return CompanyListSerializer
        return CompanySerializer


class CompanyDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a company."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = CompanySerializer
    lookup_url_kwarg = 'pk'
    
    def get_queryset(self):
        qs = Company.objects.all()
        if self.request.user.assigned_property:
            qs = qs.filter(guests__home_property=self.request.user.assigned_property).distinct()
        return qs


# ============= Loyalty Program Views =============

class LoyaltyProgramListCreateView(generics.ListCreateAPIView):
    """List all loyalty programs or create a new one."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['property', 'is_active']
    search_fields = ['name']
    ordering = ['-id']
    
    def get_queryset(self):
        queryset = LoyaltyProgram.objects.select_related('property').prefetch_related('tiers')
        if self.request.user.assigned_property:
            queryset = queryset.filter(property=self.request.user.assigned_property)
        return queryset
    
    def get_serializer_class(self):
        if self.request.method == 'POST':
            return LoyaltyProgramCreateSerializer
        return LoyaltyProgramSerializer


class LoyaltyProgramDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a loyalty program."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    
    def get_queryset(self):
        queryset = LoyaltyProgram.objects.select_related('property').prefetch_related('tiers')
        if self.request.user.assigned_property:
            queryset = queryset.filter(property=self.request.user.assigned_property)
        return queryset
    
    def get_serializer_class(self):
        if self.request.method in ['PUT', 'PATCH']:
            return LoyaltyProgramCreateSerializer
        return LoyaltyProgramSerializer


class LoyaltyTierListCreateView(generics.ListCreateAPIView):
    """List all loyalty tiers or create a new one."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = LoyaltyTierSerializer
    filter_backends = [DjangoFilterBackend, OrderingFilter]
    filterset_fields = ['program']
    ordering = ['min_points']
    
    def get_queryset(self):
        queryset = LoyaltyTier.objects.select_related('program')
        if self.request.user.assigned_property:
            queryset = queryset.filter(program__property=self.request.user.assigned_property)
        return queryset


class LoyaltyTierDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a loyalty tier."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = LoyaltyTierSerializer
    
    def get_queryset(self):
        queryset = LoyaltyTier.objects.select_related('program')
        if self.request.user.assigned_property:
            queryset = queryset.filter(program__property=self.request.user.assigned_property)
        return queryset


class LoyaltyTransactionListCreateView(generics.ListCreateAPIView):
    """List all loyalty transactions or create a new one."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['guest', 'transaction_type']
    search_fields = ['guest__first_name', 'guest__last_name', 'description', 'reference']
    ordering = ['-created_at']
    
    def get_queryset(self):
        qs = LoyaltyTransaction.objects.select_related('guest')
        # Multi-tenancy: filter by guest's property
        if self.request.user.assigned_property:
            qs = qs.filter(guest__home_property=self.request.user.assigned_property)
        return qs
    
    def get_serializer_class(self):
        if self.request.method == 'POST':
            return LoyaltyTransactionCreateSerializer
        return LoyaltyTransactionSerializer


class LoyaltyTransactionDetailView(generics.RetrieveAPIView):
    """Retrieve a loyalty transaction."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = LoyaltyTransactionSerializer
    
    def get_queryset(self):
        qs = LoyaltyTransaction.objects.select_related('guest')
        # Multi-tenancy: filter by guest's property
        if self.request.user.assigned_property:
            qs = qs.filter(guest__home_property=self.request.user.assigned_property)
        return qs


class GuestLoyaltyBalanceView(APIView):
    """Get guest's loyalty points balance."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    
    def get(self, request, guest_id):
        prop = request.user.assigned_property
        if prop:
            guest_qs = Guest.objects.filter(home_property=prop)
        else:
            guest_qs = Guest.objects.all()
        guest = get_object_or_404(guest_qs, pk=guest_id)
        
        # Get last transaction for current balance
        last_transaction = LoyaltyTransaction.objects.filter(
            guest=guest
        ).order_by('-created_at').first()
        
        balance = last_transaction.balance_after if last_transaction else 0
        
        # Get total earned and redeemed
        stats = LoyaltyTransaction.objects.filter(guest=guest).aggregate(
            total_earned=Sum('points', filter=Q(transaction_type='EARN')),
            total_redeemed=Sum('points', filter=Q(transaction_type='REDEEM'))
        )
        
        # Determine tier
        tier = None
        if balance > 0:
            tier_obj = LoyaltyTier.objects.filter(
                program__property=guest.home_property,
                min_points__lte=balance
            ).order_by('-min_points').first()
            
            if tier_obj:
                tier = {
                    'name': tier_obj.name,
                    'min_points': tier_obj.min_points,
                    'discount_percentage': float(tier_obj.discount_percentage),
                    'benefits': tier_obj.benefits
                }
        
        return Response({
            'guest_id': guest.id,
            'guest_name': guest.full_name,
            'current_balance': balance,
            'total_earned': stats['total_earned'] or 0,
            'total_redeemed': abs(stats['total_redeemed'] or 0),
            'current_tier': tier,
            'recent_transactions': LoyaltyTransactionSerializer(
                LoyaltyTransaction.objects.filter(guest=guest)[:10],
                many=True
            ).data
        })


# ============= Guest Preferences Views =============

class GuestPreferenceListCreateView(generics.ListCreateAPIView):
    """List all guest preferences or create a new one."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['guest', 'category']
    search_fields = ['preference']
    ordering = ['category', 'guest__last_name']
    
    def get_queryset(self):
        qs = GuestPreference.objects.select_related('guest')
        if self.request.user.assigned_property:
            qs = qs.filter(guest__home_property=self.request.user.assigned_property)
        return qs
    
    def get_serializer_class(self):
        if self.request.method == 'POST':
            return GuestPreferenceCreateSerializer
        return GuestPreferenceSerializer


class GuestPreferenceDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a guest preference."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]

    def get_queryset(self):
        qs = GuestPreference.objects.select_related('guest')
        if self.request.user.assigned_property:
            qs = qs.filter(guest__home_property=self.request.user.assigned_property)
        return qs

    def get_serializer_class(self):
        if self.request.method in ['PUT', 'PATCH']:
            return GuestPreferenceCreateSerializer
        return GuestPreferenceSerializer


class GuestPreferencesByGuestView(generics.ListAPIView):
    """List all preferences for a specific guest."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = GuestPreferenceSerializer
    
    def get_queryset(self):
        guest_id = self.kwargs.get('guest_id')
        qs = GuestPreference.objects.filter(guest_id=guest_id).select_related('guest')
        if self.request.user.assigned_property:
            qs = qs.filter(guest__home_property=self.request.user.assigned_property)
        return qs

