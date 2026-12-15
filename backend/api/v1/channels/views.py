from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import SearchFilter, OrderingFilter
from django.shortcuts import get_object_or_404
from django.utils import timezone
from datetime import timedelta
import logging

from apps.channels.models import (
    Channel, PropertyChannel, RoomTypeMapping, RatePlanMapping,
    AvailabilityUpdate, RateUpdate, ChannelReservation
)
from apps.channels.providers import AVAILABILITY, RATES
from apps.channels.services import handle_channel_webhook, ChannelBookingRejected
from apps.channels.sync import sync
from apps.channels.webhook_utils import WebhookValidator, log_webhook_attempt
from api.params import parse_date
from api.permissions import IsAdminOrManager
from api.throttling import WebhookThrottle
from .serializers import (
    ChannelSerializer, PropertyChannelSerializer, RoomTypeMappingSerializer,
    RatePlanMappingSerializer, RatePlanMappingCreateSerializer,
    AvailabilityUpdateSerializer, AvailabilityUpdateCreateSerializer,
    RateUpdateSerializer, RateUpdateCreateSerializer,
    ChannelReservationSerializer, ChannelReservationCreateSerializer
)

logger = logging.getLogger(__name__)


class ChannelListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = ChannelSerializer
    queryset = Channel.objects.filter(is_active=True)


class ChannelDetailView(generics.RetrieveAPIView):
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = ChannelSerializer
    queryset = Channel.objects.all()


class PropertyChannelListView(generics.ListCreateAPIView):
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = PropertyChannelSerializer
    
    def get_queryset(self):
        queryset = PropertyChannel.objects.filter(is_active=True)
        if self.request.user.assigned_property:
            queryset = queryset.filter(property=self.request.user.assigned_property)
        return queryset
    
    def perform_create(self, serializer):
        prop = self.request.user.assigned_property
        if prop:
            serializer.save(property=prop)
        else:
            serializer.save()


class PropertyChannelDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = PropertyChannelSerializer
    
    def get_queryset(self):
        qs = PropertyChannel.objects.all()
        if self.request.user.assigned_property:
            qs = qs.filter(property=self.request.user.assigned_property)
        return qs


class RoomTypeMappingListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = RoomTypeMappingSerializer
    
    def get_queryset(self):
        queryset = RoomTypeMapping.objects.all()
        if self.request.user.assigned_property:
            queryset = queryset.filter(property_channel__property=self.request.user.assigned_property)
        return queryset


# ============= Rate Plan Mapping Views =============

class RatePlanMappingListCreateView(generics.ListCreateAPIView):
    """List all rate plan mappings or create a new one."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['property_channel', 'rate_plan', 'is_active']
    search_fields = ['channel_rate_code', 'channel_rate_name']
    ordering_fields = ['id', 'channel_rate_code']
    ordering = ['-id']
    
    def get_queryset(self):
        queryset = RatePlanMapping.objects.select_related(
            'property_channel', 'property_channel__channel',
            'property_channel__property', 'rate_plan'
        )
        if self.request.user.assigned_property:
            queryset = queryset.filter(property_channel__property=self.request.user.assigned_property)
        return queryset
    
    def get_serializer_class(self):
        if self.request.method == 'POST':
            return RatePlanMappingCreateSerializer
        return RatePlanMappingSerializer


class RatePlanMappingDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a rate plan mapping."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    
    def get_queryset(self):
        queryset = RatePlanMapping.objects.select_related(
            'property_channel', 'rate_plan'
        )
        if self.request.user.assigned_property:
            queryset = queryset.filter(property_channel__property=self.request.user.assigned_property)
        return queryset
    
    def get_serializer_class(self):
        if self.request.method in ['PUT', 'PATCH']:
            return RatePlanMappingCreateSerializer
        return RatePlanMappingSerializer


# ============= Availability Update Views =============

class AvailabilityUpdateListCreateView(generics.ListCreateAPIView):
    """List all availability updates or create a new one."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['property_channel', 'room_type', 'status', 'date']
    search_fields = ['room_type__name']
    ordering_fields = ['id', 'date', 'created_at']
    ordering = ['-created_at']
    
    def get_queryset(self):
        queryset = AvailabilityUpdate.objects.select_related(
            'property_channel', 'property_channel__channel',
            'property_channel__property', 'room_type'
        )
        if self.request.user.assigned_property:
            queryset = queryset.filter(property_channel__property=self.request.user.assigned_property)
        return queryset
    
    def get_serializer_class(self):
        if self.request.method == 'POST':
            return AvailabilityUpdateCreateSerializer
        return AvailabilityUpdateSerializer
    
    def perform_create(self, serializer):
        # Verify property_channel belongs to user's property before saving
        prop = self.request.user.assigned_property
        if prop:
            pc = serializer.validated_data.get('property_channel')
            if pc and pc.property != prop:
                from rest_framework.exceptions import PermissionDenied
                raise PermissionDenied('You do not have access to this property channel.')
        serializer.save()


class AvailabilityUpdateDetailView(generics.RetrieveUpdateAPIView):
    """Retrieve or update an availability update."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    
    def get_queryset(self):
        queryset = AvailabilityUpdate.objects.select_related(
            'property_channel', 'room_type'
        )
        if self.request.user.assigned_property:
            queryset = queryset.filter(property_channel__property=self.request.user.assigned_property)
        return queryset
    
    def get_serializer_class(self):
        if self.request.method in ['PUT', 'PATCH']:
            return AvailabilityUpdateCreateSerializer
        return AvailabilityUpdateSerializer


# ============= Rate Update Views =============

class RateUpdateListCreateView(generics.ListCreateAPIView):
    """List all rate updates or create a new one."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['property_channel', 'room_type', 'rate_plan', 'status', 'date']
    search_fields = ['room_type__name', 'rate_plan__name']
    ordering_fields = ['id', 'date', 'created_at']
    ordering = ['-created_at']
    
    def get_queryset(self):
        queryset = RateUpdate.objects.select_related(
            'property_channel', 'property_channel__channel',
            'property_channel__property', 'room_type', 'rate_plan'
        )
        if self.request.user.assigned_property:
            queryset = queryset.filter(property_channel__property=self.request.user.assigned_property)
        return queryset
    
    def get_serializer_class(self):
        if self.request.method == 'POST':
            return RateUpdateCreateSerializer
        return RateUpdateSerializer
    
    def perform_create(self, serializer):
        # Verify property_channel belongs to user's property before saving
        prop = self.request.user.assigned_property
        if prop:
            pc = serializer.validated_data.get('property_channel')
            if pc and pc.property != prop:
                from rest_framework.exceptions import PermissionDenied
                raise PermissionDenied('You do not have access to this property channel.')
        serializer.save()


class RateUpdateDetailView(generics.RetrieveUpdateAPIView):
    """Retrieve or update a rate update."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    
    def get_queryset(self):
        queryset = RateUpdate.objects.select_related(
            'property_channel', 'room_type', 'rate_plan'
        )
        if self.request.user.assigned_property:
            queryset = queryset.filter(property_channel__property=self.request.user.assigned_property)
        return queryset
    
    def get_serializer_class(self):
        if self.request.method in ['PUT', 'PATCH']:
            return RateUpdateCreateSerializer
        return RateUpdateSerializer


# ============= Channel Reservation Views =============

class ChannelReservationListCreateView(generics.ListCreateAPIView):
    """List all channel reservations or create a new one."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['property_channel', 'status', 'check_in_date', 'check_out_date']
    search_fields = ['channel_booking_id', 'guest_name']
    ordering_fields = ['id', 'check_in_date', 'received_at']
    ordering = ['-received_at']
    
    def get_queryset(self):
        queryset = ChannelReservation.objects.select_related(
            'property_channel', 'property_channel__channel',
            'property_channel__property', 'reservation'
        )
        if self.request.user.assigned_property:
            queryset = queryset.filter(property_channel__property=self.request.user.assigned_property)
        return queryset
    
    def get_serializer_class(self):
        if self.request.method == 'POST':
            return ChannelReservationCreateSerializer
        return ChannelReservationSerializer


class ChannelReservationDetailView(generics.RetrieveUpdateAPIView):
    """Retrieve or update a channel reservation."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    
    def get_queryset(self):
        queryset = ChannelReservation.objects.select_related(
            'property_channel', 'reservation'
        )
        if self.request.user.assigned_property:
            queryset = queryset.filter(property_channel__property=self.request.user.assigned_property)
        return queryset
    
    def get_serializer_class(self):
        if self.request.method in ['PUT', 'PATCH']:
            return ChannelReservationCreateSerializer
        return ChannelReservationSerializer


# ============= Sync Actions =============

class _SendToChannelView(APIView):
    """
    Send rooms or prices of one connection for start_date..end_date (default: today and the
    next 30 days). 200 only when the provider accepted the data; 409 with code and a plain
    message when it was not sent (NOT_CONNECTED: no channel manager company is set up).
    """
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    kinds = ()

    def post(self, request, pk):
        property_channel = get_object_or_404(
            PropertyChannel.objects.filter(property=request.user.assigned_property)
            .select_related('channel', 'property', 'rate_plan'), pk=pk)
        if not property_channel.is_active:
            return Response({'error': 'Channel is not active'}, status=status.HTTP_400_BAD_REQUEST)
        start = parse_date(request.data, 'start_date') or timezone.localdate()
        end = parse_date(request.data, 'end_date') or start + timedelta(days=30)
        if start < timezone.localdate() or end < start or (end - start).days > 500:
            return Response({'error': 'Choose dates from today on, at most 500 days.'},
                            status=status.HTTP_400_BAD_REQUEST)

        results = {kind: sync(property_channel, kind, start, end) for kind in self.kinds}
        failed = [result for result in results.values() if not result['success']]
        shown = failed or list(results.values())
        message = ' '.join(dict.fromkeys(result['message'] for result in shown))
        body = {
            'success': not failed,
            'connected': all(result['connected'] for result in results.values()),
            'code': shown[0]['code'],
            'message': message,
            'total_synced': sum(result['total_synced'] for result in results.values()),
            'errors': [error for result in results.values() for error in result['errors']],
            'results': results,
        }
        if failed:
            body['error'] = message
        return Response(body, status=status.HTTP_409_CONFLICT if failed else status.HTTP_200_OK)


class SyncChannelRatesView(_SendToChannelView):
    """Send the prices."""
    kinds = (RATES,)


class SyncChannelAvailabilityView(_SendToChannelView):
    """Send how many rooms are free."""
    kinds = (AVAILABILITY,)


class ChannelWebhookView(APIView):
    """
    Receive and process channel reservation webhooks.
    
    Security: Uses HMAC signature validation to verify webhook authenticity.
    Each OTA sends a signature in request headers that we validate against
    the webhook_secret configured for that PropertyChannel.
    
    Rate Limiting: 60 requests per minute per channel to prevent abuse.
    """
    permission_classes = []  # No session auth, but HMAC signature required
    authentication_classes = []
    throttle_classes = [WebhookThrottle]
    
    def post(self, request, property_channel_id):
        """
        Process incoming reservation webhook from OTA.
        
        Expected format varies by channel, but generally includes:
        - guest info
        - reservation dates
        - room type
        - rate info
        
        Security: Validates HMAC signature before processing.
        """
        try:
            # Get property channel and validate it exists
            property_channel = PropertyChannel.objects.select_related('channel', 'property').get(
                id=property_channel_id,
                is_active=True
            )
            
            # Validate webhook signature
            is_valid = WebhookValidator.validate_by_channel(
                request,
                property_channel.channel.code,
                property_channel.webhook_secret
            )
            
            # Log webhook attempt for security audit
            log_webhook_attempt(
                property_channel_id=property_channel_id,
                request_data={
                    'timestamp': timezone.now().isoformat(),
                    'source_ip': request.META.get('REMOTE_ADDR', 'unknown'),
                },
                is_valid=is_valid,
                error=None if is_valid else 'Invalid signature'
            )
            
            if not is_valid:
                logger.warning(
                    f"Webhook signature validation failed for PropertyChannel {property_channel_id} "
                    f"from IP {request.META.get('REMOTE_ADDR')}"
                )
                return Response(
                    {'error': 'Invalid webhook signature'},
                    status=status.HTTP_401_UNAUTHORIZED
                )
            
            # The system admin may switch the channel manager off for the property:
            # then no booking comes in through it (the OTA gets a clear refusal).
            from api.perms import disabled_modules
            if 'channels' in disabled_modules(property_channel.property):
                logger.warning(f"Webhook refused for PropertyChannel {property_channel_id}: "
                               "channels module switched off")
                return Response(
                    {'success': False, 'error': 'The channel manager is switched off for this property.',
                     'code': 'module_disabled'},
                    status=status.HTTP_403_FORBIDDEN,
                )

            # Process the webhook
            try:
                result, outcome = handle_channel_webhook(property_channel, request.data)
            except ChannelBookingRejected as e:
                # Bad payload / unknown room code / no room for a modification:
                # a client error, logged in SyncLog by the service.
                logger.warning(f"Webhook rejected for PropertyChannel {property_channel_id}: {e}")
                return Response(
                    {'success': False, 'error': str(e)},
                    status=e.status_code,
                )
            
            logger.info(
                f"Successfully processed webhook for PropertyChannel {property_channel_id}, "
                f"{outcome} reservation {result.id}"
            )
            
            return Response({
                'success': True,
                'reservation_id': result.id,
                'confirmation_number': result.confirmation_number,
                'status': result.status,
                'outcome': outcome,
            }, status=status.HTTP_201_CREATED if outcome in ('created', 'overbooked') else status.HTTP_200_OK)
            
        except PropertyChannel.DoesNotExist:
            logger.error(f"Webhook received for non-existent PropertyChannel {property_channel_id}")
            return Response(
                {'error': 'Property channel not found'},
                status=status.HTTP_404_NOT_FOUND
            )
        except ValueError as e:
            logger.error(f"Webhook validation error: {str(e)}")
            return Response(
                {'error': 'Invalid webhook data'},
                status=status.HTTP_400_BAD_REQUEST
            )
        except (KeyError, TypeError, AttributeError) as e:
            logger.exception(f"Webhook processing error - malformed data: {str(e)}")
            return Response(
                {'error': 'Failed to process webhook'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
