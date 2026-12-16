"""
Views for Rates Management
"""
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters
from django.shortcuts import get_object_or_404
from django.db.models import Avg, Min, Max, Q
from django.db import transaction
from datetime import timedelta
from decimal import Decimal

from apps.core.money import property_currency
from apps.rates.models import RatePlan, RoomRate, DateRate, YieldRule
from apps.rates.services import PricingService
from apps.rooms.models import RoomType
from .rate_plan_serializers import (
    RatePlanSerializer,
    RatePlanDetailSerializer,
    RoomRateSerializer,
    DateRateSerializer,
    YieldRuleSerializer,
    BulkRoomRateSerializer,
    DateRangeSerializer,
    room_rate_exists,
    RateCalculationSerializer
)
from api.permissions import IsAdminOrManager, IsFrontDeskOrAbove
from api.scoping import scope_serializer
from api.params import parse_date, parse_decimal, parse_id, to_id


# ===== Rate Plans =====

class RatePlanListCreateView(generics.ListCreateAPIView):
    """List all rate plans or create new rate plan."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = RatePlanSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['is_active', 'rate_type']
    search_fields = ['name', 'code', 'description']
    ordering_fields = ['name', 'created_at']
    ordering = ['name']
    
    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return RatePlan.objects.none()
       
        return RatePlan.objects.filter(
            property=self.request.user.assigned_property
        ).prefetch_related('room_rates')
    
    def perform_create(self, serializer):
        serializer.save(property=self.request.user.assigned_property)


class RatePlanDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a rate plan."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = RatePlanDetailSerializer
    
    def get_queryset(self):
        # Handle Swagger schema generation
        if getattr(self, 'swagger_fake_view', False):
            return RatePlan.objects.none()
        return RatePlan.objects.filter(
            property=self.request.user.assigned_property
        ).prefetch_related('room_rates__room_type')


class ActiveRatePlansView(generics.ListAPIView):
    """List only active rate plans."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = RatePlanSerializer
    
    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return RatePlan.objects.none()
       
        prop = self.request.user.assigned_property
        qs = RatePlan.objects.filter(is_active=True)
        if prop:
            qs = qs.filter(property=prop)
        return qs.order_by('name')


# ===== Room Rates =====

class RoomRateListCreateView(generics.ListCreateAPIView):
    """List all room rates or create new room rate."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = RoomRateSerializer
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['rate_plan', 'room_type', 'season', 'is_active']
    ordering_fields = ['single_rate', 'double_rate']
    ordering = ['room_type__name']
    
    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return RoomRate.objects.none()
        prop = self.request.user.assigned_property
        if prop:
            return RoomRate.objects.filter(
                rate_plan__property=prop
            ).select_related('rate_plan', 'room_type')
        return RoomRate.objects.all().select_related('rate_plan', 'room_type')
    
    @transaction.atomic
    def perform_create(self, serializer):
        data = serializer.validated_data
        # two people adding the same price: the second waits here and is told
        list(RatePlan.objects.select_for_update(no_key=True).filter(pk=data['rate_plan'].pk).values_list('pk', flat=True))
        if room_rate_exists(data['rate_plan'], data['room_type'], data.get('season')):
            raise ValidationError('This room type already has a price in this plan and season. Change that one.')
        serializer.save()


class RoomRateDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a room rate."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = RoomRateSerializer
    
    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return RoomRate.objects.none()
        prop = self.request.user.assigned_property
        if prop:
            return RoomRate.objects.filter(
                rate_plan__property=prop
            ).select_related('rate_plan', 'room_type')
        return RoomRate.objects.all().select_related('rate_plan', 'room_type')


class RoomRateByPlanView(generics.ListAPIView):
    """Get all room rates for a specific rate plan."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = RoomRateSerializer
    
    def get_queryset(self):
        rate_plan_id = self.kwargs.get('rate_plan_id')
        prop = self.request.user.assigned_property
        qs = RoomRate.objects.filter(rate_plan_id=rate_plan_id)
        if prop:
            qs = qs.filter(rate_plan__property=prop)
        return qs.select_related('rate_plan', 'room_type')


class BulkRoomRateCreateView(APIView):
    """Create room rates for multiple room types at once."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    
    def post(self, request):
        serializer = BulkRoomRateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
        data = serializer.validated_data
        rate_plan = data['rate_plan']
        room_types = data['room_types']

        # Rate plan and every room type must belong to the user's property and
        # to each other - otherwise another property's prices would be overwritten.
        prop = None if request.user.is_superuser else request.user.assigned_property
        if prop is not None and rate_plan.property_id != prop.id:
            return Response({'rate_plan': ['Invalid pk - object does not exist.']},
                            status=status.HTTP_400_BAD_REQUEST)
        foreign = [rt.id for rt in room_types if rt.hotel_id != rate_plan.property_id]
        if foreign:
            return Response({'room_types': [f'Room types {foreign} do not belong to this rate plan\'s property.']},
                            status=status.HTTP_400_BAD_REQUEST)
        
        created_rates = []
        with transaction.atomic():
            for room_type in room_types:
                weekend_rate = data.get('weekend_rate')
                room_rate, created = RoomRate.objects.update_or_create(
                    rate_plan=rate_plan,
                    room_type=room_type,
                    season=None,
                    defaults={
                        'single_rate': data['base_rate'],
                        'double_rate': data['base_rate'],
                        'extra_adult': data.get('extra_adult_rate', 0),
                        'extra_child': data.get('extra_child_rate', 0),
                        'friday_rate': weekend_rate,
                        'saturday_rate': weekend_rate,
                        'sunday_rate': weekend_rate,
                        'is_active': True
                    }
                )
                created_rates.append(room_rate)
        
        response_serializer = RoomRateSerializer(created_rates, many=True)
        return Response({
            'message': f'Created/updated {len(created_rates)} room rates',
            'room_rates': response_serializer.data
        }, status=status.HTTP_201_CREATED)


# ===== Date Rates =====

class DateRateListCreateView(generics.ListCreateAPIView):
    """List all date rates or create new date rate."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = DateRateSerializer
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['room_type', 'rate_plan', 'is_closed']
    ordering_fields = ['date', 'rate']
    ordering = ['date']
    
    def get_queryset(self):
        prop = self.request.user.assigned_property
        if prop:
            queryset = DateRate.objects.filter(
                room_type__hotel=prop
            ).select_related('room_type')
        else:
            queryset = DateRate.objects.all().select_related('room_type')
        
        # Filter by date range
        start_date = parse_date(self.request.query_params, 'start_date')
        end_date = parse_date(self.request.query_params, 'end_date')
        
        if start_date:
            queryset = queryset.filter(date__gte=start_date)
        if end_date:
            queryset = queryset.filter(date__lte=end_date)
        
        return queryset
    
    @transaction.atomic
    def create(self, request, *args, **kwargs):
        # one at a time per room type: a second tap finds the day of the first (DateRateSerializer)
        room_type = request.data.get('room_type') if hasattr(request.data, 'get') else None
        if str(room_type or '').isdigit():
            list(RoomType.objects.select_for_update(no_key=True).filter(pk=to_id(room_type) or 0).values_list('pk', flat=True))
        return super().create(request, *args, **kwargs)


class DateRateRangeView(APIView):
    """
    POST: one price, or "closed for sale", for every day of a range (weekdays only, if
    given); days that have their own price get the new one. ``clear`` takes them away.
    Sending it twice gives the same result.
    """
    permission_classes = [IsAuthenticated, IsAdminOrManager]

    @transaction.atomic
    def post(self, request):
        serializer = scope_serializer(DateRangeSerializer(data=request.data, context={'request': request}), request)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        room_types, plan = data['room_types'], data['rate_plan']
        prop = None if request.user.is_superuser and request.user.assigned_property is None \
            else request.user.assigned_property
        if any(rt.hotel_id != (prop.pk if prop else room_types[0].hotel_id) for rt in room_types) or (
                plan and plan.property_id != room_types[0].hotel_id):
            raise ValidationError({'room_types': 'Room type belongs to a different property.'})
        # one at a time per room type (no unique constraint for days of all plans)
        list(RoomType.objects.select_for_update(no_key=True).filter(
            pk__in=[rt.pk for rt in room_types]).order_by('pk').values_list('pk', flat=True))
        count = (data['end_date'] - data['start_date']).days + 1
        days = [data['start_date'] + timedelta(days=i) for i in range(count)]
        if data.get('weekdays'):
            days = [day for day in days if day.weekday() in data['weekdays']]
        existing = DateRate.objects.filter(room_type__in=room_types, rate_plan=plan, date__in=days)
        if data['clear']:
            deleted = existing.count()
            existing.delete()
            return Response({'days': deleted})
        existing.delete()
        DateRate.objects.bulk_create(
            DateRate(room_type=rt, rate_plan=plan, date=day, rate=data['rate'], is_closed=data['is_closed'])
            for rt in room_types for day in days)
        return Response({'days': len(days) * len(set(room_types))})


class PriceCalendarView(APIView):
    """
    GET ?room_type=&start_date=&end_date=&adults=&children=&rate_plan=: what a night costs
    on each day and which rule gave the price (before tax). At most 62 days.
    """
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]

    def get(self, request):
        prop = request.user.assigned_property
        query = request.query_params
        room_type = get_object_or_404(
            RoomType.objects.filter(**({'hotel': prop} if prop else {})).select_related('hotel'),
            pk=parse_id(query.get('room_type'), 'room_type', required=True))
        plan_id = parse_id(query.get('rate_plan'), 'rate_plan')
        plan = get_object_or_404(RatePlan, pk=plan_id, property=room_type.hotel) if plan_id else None
        start = parse_date(query, 'start_date', required=True)
        end = parse_date(query, 'end_date', required=True)
        if not 0 <= (end - start).days < 62:
            raise ValidationError({'end_date': 'Ask for 1 to 62 days.'})
        people = [int(parse_decimal(query.get(name, default), name, minimum=least, maximum=50, places=0))
                  for name, default, least in (('adults', '2', 1), ('children', '0', 0))]
        days = PricingService.price_calendar(room_type, start, end, *people, rate_plan=plan)
        return Response({'currency': property_currency(room_type.hotel), 'days': [
            {**day, 'rate': None if day['rate'] is None else f"{day['rate']:.2f}"} for day in days]})


class DateRateDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a date rate."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = DateRateSerializer
    
    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return DateRate.objects.none()
        prop = self.request.user.assigned_property
        if prop:
            return DateRate.objects.filter(
                room_type__hotel=prop
            ).select_related('room_type')
        return DateRate.objects.all().select_related('room_type')


class DateRateByDateView(generics.ListAPIView):
    """Get date rates for a specific date."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = DateRateSerializer
    
    def get_queryset(self):
        on_date = parse_date(self.kwargs, 'date', required=True)
        prop = self.request.user.assigned_property
        qs = DateRate.objects.filter(date=on_date)
        if prop:
            qs = qs.filter(room_type__hotel=prop)
        return qs.select_related('room_type', 'rate_plan')


# ===== Yield Rules =====

class YieldRuleListCreateView(generics.ListCreateAPIView):
    """List all yield rules or create new yield rule."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = YieldRuleSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['is_active', 'trigger_type']
    search_fields = ['name']
    ordering_fields = ['priority', 'name']
    ordering = ['priority', 'name']
    
    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return YieldRule.objects.none()
       
        return YieldRule.objects.filter(
            property=self.request.user.assigned_property
        )
    
    def perform_create(self, serializer):
        serializer.save(property=self.request.user.assigned_property)


class YieldRuleDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a yield rule."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = YieldRuleSerializer
    
    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return YieldRule.objects.none()
       
        return YieldRule.objects.filter(
            property=self.request.user.assigned_property
        )


class ActiveYieldRulesView(generics.ListAPIView):
    """List only active yield rules."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = YieldRuleSerializer
    
    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return YieldRule.objects.none()
       
        return YieldRule.objects.filter(
            property=self.request.user.assigned_property,
            is_active=True
        ).order_by('priority')


# ===== Rate Calculation =====

class CalculateRateView(APIView):
    """
    Price a stay. The same calculation as POST /reservations/calculate-price/
    (apps.rates.services.PricingService), and the price a booking gets: every night
    priced on its own (season priority, date rates, day-of-week rates, guests), yield
    rules and tax. Without rate_plan the property's default plan is used
    (PricingService.default_plan), else the room type's base rate.
    """
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]

    def post(self, request):
        serializer = scope_serializer(RateCalculationSerializer(data=request.data), request)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        room_type = data['room_type']
        check_in = data['check_in']
        check_out = data['check_out']
        rate_plan = data.get('rate_plan')
        pricing = PricingService.calculate_room_rate(
            room_type.pk, rate_plan.pk if rate_plan else None, check_in, check_out, data.get('adults', 1), data.get('children', 0))
        if 'error' in pricing:
            code = (status.HTTP_404_NOT_FOUND if pricing['error'].startswith(('No rate', 'Rate plan not found'))
                    else status.HTTP_400_BAD_REQUEST)
            return Response(pricing, status=code)

        return Response({
            **pricing,
            'room_type': room_type.name,
            'check_in': check_in,
            'check_out': check_out,
            'total': pricing['total_amount'],
            'currency': property_currency(room_type.hotel),
            'rate_plan': pricing['rate_plan_name'],
        })


class RateStatsView(APIView):
    """Get rate statistics."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    
    def get(self, request):
        property_obj = request.user.assigned_property
        
        stats = RoomRate.objects.filter(
            rate_plan__property=property_obj,
            is_active=True
        ).aggregate(
            avg_rate=Avg('single_rate'),
            min_rate=Min('single_rate'),
            max_rate=Max('single_rate')
        )
        
        total_rate_plans = RatePlan.objects.filter(
            property=property_obj,
            is_active=True
        ).count()
        
        total_room_rates = RoomRate.objects.filter(
            rate_plan__property=property_obj,
            is_active=True
        ).count()
        
        return Response({
            'average_rate': float(stats['avg_rate']) if stats['avg_rate'] else 0,
            'minimum_rate': float(stats['min_rate']) if stats['min_rate'] else 0,
            'maximum_rate': float(stats['max_rate']) if stats['max_rate'] else 0,
            'total_rate_plans': total_rate_plans,
            'total_room_rates': total_room_rates
        })
