from django.db import transaction
from rest_framework import generics
from rest_framework.permissions import IsAuthenticated
from rest_framework.filters import SearchFilter, OrderingFilter
from django_filters.rest_framework import DjangoFilterBackend
from apps.rates.models import RatePlan, Season, RoomRate, DateRate, Package, Discount, YieldRule
from apps.properties.models import Property
from api.permissions import IsAdminOrManager
from .serializers import (
    RatePlanSerializer, SeasonSerializer, 
    RoomRateSerializer, DateRateSerializer,
    PackageSerializer, PackageCreateSerializer,
    DiscountSerializer, DiscountCreateSerializer,
    YieldRuleSerializer, YieldRuleCreateSerializer
)
from api.params import parse_date


class RatePlanListView(generics.ListCreateAPIView):
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = RatePlanSerializer
    
    def get_queryset(self):
        queryset = RatePlan.objects.filter(is_active=True)
        if hasattr(self.request.user, 'assigned_property') and self.request.user.assigned_property:
            queryset = queryset.filter(property=self.request.user.assigned_property)
        return queryset
    
    def perform_create(self, serializer):
        prop = self.request.user.assigned_property
        if prop:
            serializer.save(property=prop)
        else:
            serializer.save()


class RatePlanDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = RatePlanSerializer
    
    def get_queryset(self):
        qs = RatePlan.objects.all()
        if self.request.user.assigned_property:
            qs = qs.filter(property=self.request.user.assigned_property)
        return qs


class SeasonListView(generics.ListCreateAPIView):
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = SeasonSerializer
    
    def get_queryset(self):
        queryset = Season.objects.all()
        if self.request.query_params.get('all') != '1':   # the rates page shows the switched-off ones too
            queryset = queryset.filter(is_active=True)
        if hasattr(self.request.user, 'assigned_property') and self.request.user.assigned_property:
            queryset = queryset.filter(property=self.request.user.assigned_property)
        return queryset.order_by('start_date')
    
    @transaction.atomic
    def create(self, request, *args, **kwargs):
        # one at a time: a second tap finds the season of the first (SeasonSerializer)
        list(Property.objects.select_for_update(no_key=True).filter(
            pk=request.user.assigned_property_id).values_list('pk', flat=True))
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        prop = self.request.user.assigned_property
        if prop:
            serializer.save(property=prop)
        else:
            serializer.save()


class RoomRateListCreateView(generics.ListCreateAPIView):
    """List all room rates or create a new one."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = RoomRateSerializer
    
    def get_queryset(self):
        queryset = RoomRate.objects.select_related(
            'rate_plan', 'room_type', 'season'
        ).filter(is_active=True)
        
        if self.request.user.assigned_property:
            queryset = queryset.filter(rate_plan__property=self.request.user.assigned_property)
        
        rate_plan_id = self.request.query_params.get('rate_plan')
        room_type_id = self.request.query_params.get('room_type')
        season_id = self.request.query_params.get('season')
        
        if rate_plan_id:
            queryset = queryset.filter(rate_plan_id=rate_plan_id)
        if room_type_id:
            queryset = queryset.filter(room_type_id=room_type_id)
        if season_id:
            queryset = queryset.filter(season_id=season_id)
        
        return queryset.order_by('rate_plan__name', 'room_type__name')


class RoomRateDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a room rate."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = RoomRateSerializer
    
    def get_queryset(self):
        qs = RoomRate.objects.select_related('rate_plan', 'room_type', 'season')
        if self.request.user.assigned_property:
            qs = qs.filter(rate_plan__property=self.request.user.assigned_property)
        return qs


class DateRateListCreateView(generics.ListCreateAPIView):
    """List or create date-specific rate overrides."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = DateRateSerializer
    
    def get_queryset(self):
        queryset = DateRate.objects.select_related('room_type', 'rate_plan')
        if self.request.user.assigned_property:
            queryset = queryset.filter(rate_plan__property=self.request.user.assigned_property)
        
        room_type_id = self.request.query_params.get('room_type')
        date_from = parse_date(self.request.query_params, 'date_from')
        date_to = parse_date(self.request.query_params, 'date_to')
        
        if room_type_id:
            queryset = queryset.filter(room_type_id=room_type_id)
        if date_from:
            queryset = queryset.filter(date__gte=date_from)
        if date_to:
            queryset = queryset.filter(date__lte=date_to)
        
        return queryset.order_by('date')


class DateRateDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a date rate."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = DateRateSerializer
    
    def get_queryset(self):
        qs = DateRate.objects.select_related('room_type', 'rate_plan')
        if self.request.user.assigned_property:
            qs = qs.filter(rate_plan__property=self.request.user.assigned_property)
        return qs


class SeasonDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = SeasonSerializer
    
    def get_queryset(self):
        qs = Season.objects.all()
        if self.request.user.assigned_property:
            qs = qs.filter(property=self.request.user.assigned_property)
        return qs


# ============= Revenue Management Views =============

class PackageListCreateView(generics.ListCreateAPIView):
    """List all packages or create a new one."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['property', 'rate_plan', 'is_active']
    search_fields = ['name', 'code', 'description']
    ordering = ['-valid_from']
    
    def get_queryset(self):
        queryset = Package.objects.select_related('property', 'rate_plan')
        if hasattr(self.request.user, 'assigned_property') and self.request.user.assigned_property:
            queryset = queryset.filter(property=self.request.user.assigned_property)
        return queryset
    
    def get_serializer_class(self):
        if self.request.method == 'POST':
            return PackageCreateSerializer
        return PackageSerializer

    def perform_create(self, serializer):
        prop = self.request.user.assigned_property
        if prop is not None:
            serializer.save(property=prop)
        else:
            serializer.save()


class PackageDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a package."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    
    def get_queryset(self):
        queryset = Package.objects.select_related('property', 'rate_plan')
        if hasattr(self.request.user, 'assigned_property') and self.request.user.assigned_property:
            queryset = queryset.filter(property=self.request.user.assigned_property)
        return queryset
    
    def get_serializer_class(self):
        if self.request.method in ['PUT', 'PATCH']:
            return PackageCreateSerializer
        return PackageSerializer


class DiscountListCreateView(generics.ListCreateAPIView):
    """List all discounts or create a new one."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['property', 'discount_type', 'is_active']
    search_fields = ['name', 'code']
    ordering = ['-valid_from']
    
    def get_queryset(self):
        queryset = Discount.objects.select_related('property')
        if hasattr(self.request.user, 'assigned_property') and self.request.user.assigned_property:
            queryset = queryset.filter(property=self.request.user.assigned_property)
        return queryset
    
    def get_serializer_class(self):
        if self.request.method == 'POST':
            return DiscountCreateSerializer
        return DiscountSerializer

    def perform_create(self, serializer):
        prop = self.request.user.assigned_property
        if prop is not None:
            serializer.save(property=prop)
        else:
            serializer.save()


class DiscountDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a discount."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    
    def get_queryset(self):
        queryset = Discount.objects.select_related('property')
        if hasattr(self.request.user, 'assigned_property') and self.request.user.assigned_property:
            queryset = queryset.filter(property=self.request.user.assigned_property)
        return queryset
    
    def get_serializer_class(self):
        if self.request.method in ['PUT', 'PATCH']:
            return DiscountCreateSerializer
        return DiscountSerializer


class YieldRuleListCreateView(generics.ListCreateAPIView):
    """List all yield rules or create a new one."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['property', 'trigger_type', 'is_active']
    search_fields = ['name']
    ordering = ['-priority']
    
    def get_queryset(self):
        queryset = YieldRule.objects.select_related('property')
        if hasattr(self.request.user, 'assigned_property') and self.request.user.assigned_property:
            queryset = queryset.filter(property=self.request.user.assigned_property)
        return queryset
    
    def get_serializer_class(self):
        if self.request.method == 'POST':
            return YieldRuleCreateSerializer
        return YieldRuleSerializer


class YieldRuleDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a yield rule."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    
    def get_queryset(self):
        queryset = YieldRule.objects.select_related('property')
        if hasattr(self.request.user, 'assigned_property') and self.request.user.assigned_property:
            queryset = queryset.filter(property=self.request.user.assigned_property)
        return queryset
    
    def get_serializer_class(self):
        if self.request.method in ['PUT', 'PATCH']:
            return YieldRuleCreateSerializer
        return YieldRuleSerializer
