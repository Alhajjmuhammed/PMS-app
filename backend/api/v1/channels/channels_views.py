"""
Views for Channels Module
"""
import secrets

from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.db import transaction
from django.utils import timezone
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters
from datetime import timedelta

from apps.channels.models import (
    PropertyChannel, RoomTypeMapping, RatePlanMapping,
    AvailabilityUpdate, RateUpdate, ChannelReservation, Channel, SyncLog
)
from apps.channels.webhook_utils import signature_header
from apps.channels.providers import AVAILABILITY, NOT_CONNECTED_TEXT, RATES, get_provider
from .channels_serializers import (
    PropertyChannelSerializer,
    RoomTypeMappingSerializer,
    RatePlanMappingSerializer,
    AvailabilityUpdateSerializer,
    RateUpdateSerializer,
    ChannelReservationSerializer,
    ChannelDashboardSerializer,
    BulkAvailabilityUpdateSerializer,
    BulkRateUpdateSerializer,
    ChannelSerializer,
    SyncLogSerializer,
)
from .views import _SendToChannelView
from api.permissions import IsAdminOrManager, IsFrontDeskOrAbove, IsAdminForWrite
from apps.rooms.models import RoomType
from apps.rates.models import RatePlan
from api.audit import audit
from api.params import parse_date

# ===== Property Channels =====

class PropertyChannelListCreateView(generics.ListCreateAPIView):
    """List all property channels or create new connection."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = PropertyChannelSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['channel', 'is_active']
    search_fields = ['property_code', 'channel__name']
    ordering_fields = ['last_sync', 'is_active']
    ordering = ['channel__name']
    
    def get_queryset(self):
        return PropertyChannel.objects.filter(
            property=self.request.user.assigned_property
        ).select_related('channel', 'rate_plan').prefetch_related('room_mappings', 'rate_mappings')
    
    def create(self, request, *args, **kwargs):
        # The connection is always made for the caller's property: whatever property the
        # client sends is replaced by it (also needed by the (property, channel) uniqueness
        # check, which reads the property from the data).
        prop = request.user.assigned_property
        if prop is not None and hasattr(request.data, 'copy'):
            data = request.data.copy()
            data['property'] = prop.pk
            serializer = self.get_serializer(data=data)
            serializer.is_valid(raise_exception=True)
            self.perform_create(serializer)
            return Response(serializer.data, status=status.HTTP_201_CREATED,
                            headers=self.get_success_headers(serializer.data))
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        serializer.save(property=self.request.user.assigned_property)


class PropertyChannelDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a property channel."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = PropertyChannelSerializer
    
    def get_queryset(self):
        return PropertyChannel.objects.filter(
            property=self.request.user.assigned_property
        ).select_related('channel', 'rate_plan')

    def perform_update(self, serializer):
        # A connection stays with its hotel, whatever property the client sends
        serializer.save(property=self.request.user.assigned_property)


class ActivePropertyChannelsView(generics.ListAPIView):
    """List active property channels."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = PropertyChannelSerializer
    
    def get_queryset(self):
        return PropertyChannel.objects.filter(
            property=self.request.user.assigned_property,
            is_active=True
        ).select_related('channel')


class LinkChoicesView(APIView):
    """
    Names of the room types and rate plans that can be linked to a booking site. Only names
    and codes, so linking needs no right to the rooms or the prices themselves.
    """
    permission_classes = [IsAuthenticated, IsAdminOrManager]

    def get(self, request):
        prop = request.user.assigned_property
        rows = {
            'room_types': RoomType.objects.filter(hotel=prop, is_active=True),
            'rate_plans': RatePlan.objects.filter(property=prop, is_active=True),
        }
        return Response({key: list(found.order_by('name', 'pk').values('id', 'name', 'code'))
                         for key, found in rows.items()})


class WebhookSecretView(APIView):
    """
    Make a new key for the bookings a site sends in. The key is in this one answer only: no
    other answer, log or audit entry holds it. The old key stops working at once.
    """
    permission_classes = [IsAuthenticated, IsAdminOrManager]

    def post(self, request, pk):
        site = generics.get_object_or_404(
            PropertyChannel.objects.select_related('channel'), pk=pk, property=request.user.assigned_property)
        renewed = bool(site.webhook_secret)
        site.webhook_secret = secrets.token_urlsafe(32)
        site.save(update_fields=['webhook_secret'])
        audit(request, 'UPDATE', f"{site.channel.name}: key for incoming bookings {'renewed' if renewed else 'made'}",
              target=site, prop=site.property)
        response = Response({
            'secret': site.webhook_secret,
            'renewed': renewed,
            'path': f'/api/v1/channels/webhook/{site.pk}/',
            'signature_header': signature_header(site.channel.code),
        }, status=status.HTTP_201_CREATED)
        response['Cache-Control'] = 'no-store'
        return response


class SyncPropertyChannelView(_SendToChannelView):
    """Send free rooms and prices of a property channel."""
    kinds = (AVAILABILITY, RATES)


class SyncLogListView(generics.ListAPIView):
    """What happened with the booking sites of this property, newest first."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = SyncLogSerializer
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['property_channel', 'type', 'status']

    def get_queryset(self):
        return SyncLog.objects.filter(
            property_channel__property=self.request.user.assigned_property
        ).select_related('channel').order_by('-created_at', '-id')


# ===== Room Type Mappings =====

class RoomTypeMappingListCreateView(generics.ListCreateAPIView):
    """List all room type mappings or create new mapping."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = RoomTypeMappingSerializer
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['property_channel', 'room_type', 'is_active']
    ordering = ['room_type__name']
    
    def get_queryset(self):
        return RoomTypeMapping.objects.filter(
            property_channel__property=self.request.user.assigned_property
        ).select_related('property_channel', 'property_channel__channel', 'room_type')


class RoomTypeMappingDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a room type mapping."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = RoomTypeMappingSerializer
    
    def get_queryset(self):
        return RoomTypeMapping.objects.filter(
            property_channel__property=self.request.user.assigned_property
        ).select_related('property_channel', 'room_type')


class RoomTypeMappingsByChannelView(generics.ListAPIView):
    """Get room type mappings for a specific channel."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = RoomTypeMappingSerializer
    
    def get_queryset(self):
        channel_id = self.kwargs.get('channel_id')
        return RoomTypeMapping.objects.filter(
            property_channel_id=channel_id,
            property_channel__property=self.request.user.assigned_property
        ).select_related('room_type')


# ===== Rate Plan Mappings =====

class RatePlanMappingListCreateView(generics.ListCreateAPIView):
    """List all rate plan mappings or create new mapping."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = RatePlanMappingSerializer
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['property_channel', 'rate_plan', 'is_active']
    ordering = ['rate_plan__name']
    
    def get_queryset(self):
        return RatePlanMapping.objects.filter(
            property_channel__property=self.request.user.assigned_property
        ).select_related('property_channel', 'property_channel__channel', 'rate_plan')


class RatePlanMappingDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a rate plan mapping."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = RatePlanMappingSerializer
    
    def get_queryset(self):
        return RatePlanMapping.objects.filter(
            property_channel__property=self.request.user.assigned_property
        ).select_related('property_channel', 'rate_plan')


class RatePlanMappingsByChannelView(generics.ListAPIView):
    """Get rate plan mappings for a specific channel."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = RatePlanMappingSerializer
    
    def get_queryset(self):
        channel_id = self.kwargs.get('channel_id')
        return RatePlanMapping.objects.filter(
            property_channel_id=channel_id,
            property_channel__property=self.request.user.assigned_property
        ).select_related('rate_plan')


# ===== Availability Updates =====

class AvailabilityUpdateListCreateView(generics.ListCreateAPIView):
    """List all availability updates or create new update."""
    serializer_class = AvailabilityUpdateSerializer

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), IsAdminOrManager()]
        return [IsAuthenticated(), IsFrontDeskOrAbove()]
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['property_channel', 'room_type', 'status']
    ordering_fields = ['date', 'created_at']
    ordering = ['-created_at']
    
    def get_queryset(self):
        queryset = AvailabilityUpdate.objects.filter(
            property_channel__property=self.request.user.assigned_property
        ).select_related('property_channel', 'property_channel__channel', 'room_type')
        
        # Filter by date range
        start_date = parse_date(self.request.query_params, 'start_date')
        end_date = parse_date(self.request.query_params, 'end_date')
        
        if start_date:
            queryset = queryset.filter(date__gte=start_date)
        if end_date:
            queryset = queryset.filter(date__lte=end_date)
        
        return queryset


class AvailabilityUpdateDetailView(generics.RetrieveAPIView):
    """Retrieve an availability update."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = AvailabilityUpdateSerializer
    
    def get_queryset(self):
        return AvailabilityUpdate.objects.filter(
            property_channel__property=self.request.user.assigned_property
        ).select_related('property_channel', 'room_type')


class BulkAvailabilityUpdateView(APIView):
    """Create bulk availability updates."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    
    def post(self, request):
        serializer = BulkAvailabilityUpdateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
        data = serializer.validated_data
        
        # Verify property channel belongs to user's property
        try:
            property_channel = PropertyChannel.objects.get(
                id=data['property_channel'],
                property=request.user.assigned_property
            )
        except PropertyChannel.DoesNotExist:
            return Response(
                {'error': 'Property channel not found'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        # Room type must belong to the channel's property
        if not RoomType.objects.filter(pk=data['room_type'], hotel_id=property_channel.property_id).exists():
            return Response({'error': 'Room type not found'}, status=status.HTTP_404_NOT_FOUND)

        # Create updates for date range
        updates = []
        current_date = data['start_date']
        with transaction.atomic():
            while current_date <= data['end_date']:
                update = AvailabilityUpdate.objects.create(
                    property_channel=property_channel,
                    room_type_id=data['room_type'],
                    date=current_date,
                    availability=data['availability'],
                    status='NOT_SENT',
                    error_message=NOT_CONNECTED_TEXT,
                )
                updates.append(update)
                current_date += timedelta(days=1)
        
        return Response({
            'message': f'{len(updates)} days noted. {NOT_CONNECTED_TEXT}',
            'count': len(updates),
            'sent': False,
        }, status=status.HTTP_201_CREATED)


# ===== Rate Updates =====

class RateUpdateListCreateView(generics.ListCreateAPIView):
    """List all rate updates or create new update."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = RateUpdateSerializer
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['property_channel', 'room_type', 'rate_plan', 'status']
    ordering_fields = ['date', 'created_at']
    ordering = ['-created_at']
    
    def get_queryset(self):
        queryset = RateUpdate.objects.filter(
            property_channel__property=self.request.user.assigned_property
        ).select_related('property_channel', 'property_channel__channel', 'room_type', 'rate_plan')
        
        # Filter by date range
        start_date = parse_date(self.request.query_params, 'start_date')
        end_date = parse_date(self.request.query_params, 'end_date')
        
        if start_date:
            queryset = queryset.filter(date__gte=start_date)
        if end_date:
            queryset = queryset.filter(date__lte=end_date)
        
        return queryset


class RateUpdateDetailView(generics.RetrieveAPIView):
    """Retrieve a rate update."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = RateUpdateSerializer
    
    def get_queryset(self):
        return RateUpdate.objects.filter(
            property_channel__property=self.request.user.assigned_property
        ).select_related('property_channel', 'room_type', 'rate_plan')


class BulkRateUpdateView(APIView):
    """Create bulk rate updates."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    
    def post(self, request):
        serializer = BulkRateUpdateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
        data = serializer.validated_data
        
        # Verify property channel belongs to user's property
        try:
            property_channel = PropertyChannel.objects.get(
                id=data['property_channel'],
                property=request.user.assigned_property
            )
        except PropertyChannel.DoesNotExist:
            return Response(
                {'error': 'Property channel not found'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        # Room type and rate plan must belong to the channel's property
        if not RoomType.objects.filter(pk=data['room_type'], hotel_id=property_channel.property_id).exists():
            return Response({'error': 'Room type not found'}, status=status.HTTP_404_NOT_FOUND)
        if not RatePlan.objects.filter(pk=data['rate_plan'], property_id=property_channel.property_id).exists():
            return Response({'error': 'Rate plan not found'}, status=status.HTTP_404_NOT_FOUND)

        # Create updates for date range
        updates = []
        current_date = data['start_date']
        with transaction.atomic():
            while current_date <= data['end_date']:
                update = RateUpdate.objects.create(
                    property_channel=property_channel,
                    room_type_id=data['room_type'],
                    rate_plan_id=data['rate_plan'],
                    date=current_date,
                    rate=data['rate'],
                    status='NOT_SENT',
                    error_message=NOT_CONNECTED_TEXT,
                )
                updates.append(update)
                current_date += timedelta(days=1)
        
        return Response({
            'message': f'{len(updates)} days noted. {NOT_CONNECTED_TEXT}',
            'count': len(updates),
            'sent': False,
        }, status=status.HTTP_201_CREATED)


# ===== Channel Reservations =====

class ChannelReservationListView(generics.ListAPIView):
    """List all channel reservations."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = ChannelReservationSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['property_channel', 'status']
    search_fields = ['channel_booking_id', 'guest_name']
    ordering_fields = ['received_at', 'check_in_date']
    ordering = ['-received_at']
    
    def get_queryset(self):
        queryset = ChannelReservation.objects.filter(
            property_channel__property=self.request.user.assigned_property
        ).select_related('property_channel', 'property_channel__channel', 'reservation')
        
        # Filter by date range
        start_date = parse_date(self.request.query_params, 'start_date')
        end_date = parse_date(self.request.query_params, 'end_date')
        
        if start_date:
            queryset = queryset.filter(check_in_date__gte=start_date)
        if end_date:
            queryset = queryset.filter(check_in_date__lte=end_date)
        
        return queryset


class ChannelReservationDetailView(generics.RetrieveAPIView):
    """Retrieve a channel reservation."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = ChannelReservationSerializer
    
    def get_queryset(self):
        return ChannelReservation.objects.filter(
            property_channel__property=self.request.user.assigned_property
        ).select_related('property_channel', 'reservation')


class UnprocessedChannelReservationsView(generics.ListAPIView):
    """List unprocessed channel reservations."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = ChannelReservationSerializer
    
    def get_queryset(self):
        return ChannelReservation.objects.filter(
            property_channel__property=self.request.user.assigned_property,
            status='RECEIVED'
        ).select_related('property_channel', 'property_channel__channel').order_by('received_at')


# ===== Dashboard & Stats =====

class ChannelDashboardView(APIView):
    """Get channel dashboard statistics."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    
    def get(self, request):
        from django.db import models
        today = timezone.localdate()
        property_obj = request.user.assigned_property
        
        # Channel statistics
        connections = list(PropertyChannel.objects.filter(
            property=property_obj,
            is_active=True
        ).select_related('channel', 'property'))
        active_channels = len(connections)
        
        # Mapping statistics
        total_mappings = (
            RoomTypeMapping.objects.filter(
                property_channel__property=property_obj
            ).count() +
            RatePlanMapping.objects.filter(
                property_channel__property=property_obj
            ).count()
        )
        
        # Update statistics
        pending_updates = (
            AvailabilityUpdate.objects.filter(
                property_channel__property=property_obj,
                status='PENDING'
            ).count() +
            RateUpdate.objects.filter(
                property_channel__property=property_obj,
                status='PENDING'
            ).count()
        )
        
        failed_updates = (
            AvailabilityUpdate.objects.filter(
                property_channel__property=property_obj,
                status='FAILED'
            ).count() +
            RateUpdate.objects.filter(
                property_channel__property=property_obj,
                status='FAILED'
            ).count()
        )
        
        # Reservation statistics
        unprocessed_reservations = ChannelReservation.objects.filter(
            property_channel__property=property_obj,
            status='RECEIVED'
        ).count()
        
        reservations_today = ChannelReservation.objects.filter(
            property_channel__property=property_obj,
            received_at__date=today
        ).count()
        
        # Last sync time
        last_sync = PropertyChannel.objects.filter(
            property=property_obj,
            last_sync__isnull=False
        ).aggregate(latest=models.Max('last_sync'))['latest']
        
        data = {
            'active_channels': active_channels,
            'total_mappings': total_mappings,
            'pending_updates': pending_updates,
            'failed_updates': failed_updates,
            'unprocessed_reservations': unprocessed_reservations,
            'reservations_today': reservations_today,
            'last_sync_time': last_sync,
            'sending_connected': any(get_provider(pc) is not None for pc in connections),
            'sending_message': NOT_CONNECTED_TEXT,
            'needs_attention': ChannelReservation.objects.filter(
                property_channel__property=property_obj, reservation__status='PENDING',
            ).exclude(error_message='').count(),
        }
        
        serializer = ChannelDashboardSerializer(data)
        return Response(serializer.data)


# ===== Channels (Global) =====

class ChannelListView(generics.ListCreateAPIView):
    """
    List all available channels (GET) or create a new channel (POST).
    
    NOTE: Intentionally GLOBAL - Channels like Booking.com, Expedia, Airbnb 
    are master data shared across all properties. Each property then links 
    to these channels via PropertyChannel model which IS property-scoped.
    Creating channels is therefore limited to ADMIN / superusers.
    """
    permission_classes = [IsAuthenticated, IsAdminOrManager, IsAdminForWrite]
    serializer_class = ChannelSerializer
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['name', 'code']
    ordering = ['name']
    
    def get_queryset(self):
        # Intentionally global - master channel list
        return Channel.objects.all()
