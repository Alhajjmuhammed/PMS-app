from django.utils import timezone
from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.filters import SearchFilter, OrderingFilter
from django_filters.rest_framework import DjangoFilterBackend
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.core.cache import cache
from django.utils.decorators import method_decorator
from django_ratelimit.decorators import ratelimit
from api.ratelimit import token_user_or_ip_key
from datetime import date, timedelta
from apps.rooms.models import Room, RoomType, RoomStatusLog, RoomImage, RoomAmenity, RoomTypeAmenity
from apps.reservations.models import Reservation, ReservationRoom
from api.permissions import IsHousekeepingStaff, IsAdminOrManager, IsFrontDeskOrAbove, IsFrontDeskOrHousekeeping
from api.object_perms import hk_limit_rooms
from api.params import parse_id
from api.perms import HasPerm, require_perm
from .serializers import (
    RoomSerializer, RoomTypeSerializer, RoomStatusUpdateSerializer, 
    RoomImageSerializer, RoomAmenitySerializer, RoomAmenityListSerializer,
    RoomTypeAmenitySerializer
)


class RoomListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated, IsFrontDeskOrHousekeeping]
    required_perms = {'GET': 'rooms.view'}
    serializer_class = RoomSerializer
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['status', 'room_type', 'floor']
    search_fields = ['room_number', 'room_type__name']
    ordering_fields = ['room_number', 'floor', 'status']
    ordering = ['room_number']
    
    def get_queryset(self):
        qs = Room.objects.select_related('room_type', 'floor__building').filter(is_active=True)

        if self.request.user.assigned_property:
            qs = qs.filter(hotel=self.request.user.assigned_property)

        # Housekeepers without "All housekeeping work" only see the rooms of their tasks
        qs = hk_limit_rooms(self.request.user, qs)

        floor = parse_id(self.request.query_params.get('floor'), 'floor')
        if floor:
            qs = qs.filter(floor_id=floor)

        return qs.order_by('room_number')


class RoomChoicesView(APIView):
    """
    GET /api/v1/rooms/choices/: every active room of the property as a light list
    [{id, room_number, floor, floor_number, room_type, room_type_id}] for choosing a room
    (creating a housekeeping task, reporting a maintenance problem). Unlike /rooms/ it is
    not limited to the rooms of one's own tasks, and shows no status or guest details.
    """
    permission_classes = [IsAuthenticated, HasPerm]
    required_perms = ('housekeeping.tasks', 'maintenance.report', 'rooms.view')

    def get(self, request):
        prop = request.user.assigned_property
        if prop is None:
            return Response([])
        rooms = Room.objects.filter(hotel=prop, is_active=True).select_related('room_type', 'floor') \
            .order_by('room_number')
        return Response([{
            'id': r.pk,
            'room_number': r.room_number,
            'floor': (r.floor.name or str(r.floor.number)) if r.floor_id else '',
            'floor_number': r.floor.number if r.floor_id else None,
            'room_type': r.room_type.name if r.room_type_id else '',
            'room_type_id': r.room_type_id,
        } for r in rooms])


class RoomDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]  # detail/edit: front desk+ only (not housekeeping)
    serializer_class = RoomSerializer
    
    def get_queryset(self):
        qs = Room.objects.all()
        if self.request.user.assigned_property:
            qs = qs.filter(hotel=self.request.user.assigned_property)
        return qs

    def get_permissions(self):
        # Deleting a room is a manager decision, not a front-desk one
        if self.request.method == 'DELETE':
            return [IsAuthenticated(), IsAdminOrManager()]
        return super().get_permissions()


class RoomCreateView(generics.CreateAPIView):
    """Create a new room."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = RoomSerializer
    
    def get_queryset(self):
        qs = Room.objects.all()
        if self.request.user.assigned_property:
            qs = qs.filter(hotel=self.request.user.assigned_property)
        return qs
    
    def perform_create(self, serializer):
        from rest_framework.exceptions import ValidationError as DRFValidationError
        prop = self.request.user.assigned_property
        try:
            if prop:
                serializer.save(hotel=prop)
            else:
                serializer.save()
        except IntegrityError:
            raise DRFValidationError({'room_number': 'A room with this number already exists in this property.'})


class UpdateRoomStatusView(APIView):
    permission_classes = [IsAuthenticated, IsHousekeepingStaff]
    required_perms = {'POST': 'rooms.status'}
    
    def post(self, request, pk):
        prop = request.user.assigned_property
        try:
            room_qs = Room.objects.all()
            if prop:
                room_qs = room_qs.filter(hotel=prop)
            room = room_qs.get(pk=pk)
        except Room.DoesNotExist:
            return Response({'error': 'Room not found'}, status=status.HTTP_404_NOT_FOUND)
        
        serializer = RoomStatusUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # Front-office status (occupied/vacant) is driven by check-in/check-out;
        # setting it by hand needs "Add and edit rooms" (housekeepers only set the
        # housekeeping status).
        if 'fo_status' in serializer.validated_data:
            require_perm(request, 'rooms.edit')
        
        old_status = room.status
        room.status = serializer.validated_data['status']
        
        if 'fo_status' in serializer.validated_data:
            room.fo_status = serializer.validated_data['fo_status']
        
        if 'notes' in serializer.validated_data:
            room.notes = serializer.validated_data['notes']
        
        # Log the status change — atomic so log entry always matches room state
        with transaction.atomic():
            room.save()
            RoomStatusLog.objects.create(
                room=room,
                previous_status=old_status,
                new_status=room.status,
                changed_by=request.user,
                notes=serializer.validated_data.get('notes', '')
            )
        
        return Response(RoomSerializer(room).data)


class RoomTypeListView(generics.ListCreateAPIView):
    """List all room types or create a new one."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = RoomTypeSerializer
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ['name', 'code']
    ordering_fields = ['name', 'base_rate']
    ordering = ['name']
    
    def get_queryset(self):
        qs = RoomType.objects.prefetch_related('amenities__amenity').filter(is_active=True)
        if self.request.user.assigned_property:
            qs = qs.filter(hotel=self.request.user.assigned_property)
        return qs
    
    def perform_create(self, serializer):
        prop = self.request.user.assigned_property
        if prop:
            serializer.save(hotel=prop)
        else:
            serializer.save()


class RoomTypeDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a room type."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = RoomTypeSerializer
    
    def get_queryset(self):
        qs = RoomType.objects.prefetch_related('amenities__amenity')
        if self.request.user.assigned_property:
            qs = qs.filter(hotel=self.request.user.assigned_property)
        return qs


@method_decorator(ratelimit(key=token_user_or_ip_key, rate='100/m', method='GET', block=False), name='dispatch')
class AvailabilityView(APIView):
    """
    Check room availability for a date range.
    
    Returns available rooms by room type for the specified date range.
    Results are cached for 10 minutes to improve performance.
    
    Query Parameters:
    - check_in (date): Check-in date in ISO format (default: today)
    - check_out (date): Check-out date in ISO format (default: tomorrow)
    
    Returns:
    - check_in: Check-in date
    - check_out: Check-out date 
    - availability: List of room types with availability info
      - room_type: Room type details
      - total: Total rooms of this type
      - occupied: Number of occupied rooms
      - available: Number of available rooms
    
    Example:
    ```
    GET /api/v1/rooms/availability/?check_in=2026-04-15&check_out=2026-04-20
    ```
    """
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    
    def get(self, request):
        # Check if rate limited
        if getattr(request, 'limited', False):
            return Response(
                {'error': 'Rate limit exceeded. Please try again later.'},
                status=status.HTTP_429_TOO_MANY_REQUESTS
            )
        
        check_in_str = request.query_params.get('check_in')
        check_out_str = request.query_params.get('check_out')
        
        # Set defaults if not provided
        if not check_in_str:
            check_in = timezone.localdate()
        else:
            try:
                check_in = date.fromisoformat(str(check_in_str))
            except (ValueError, AttributeError):
                return Response(
                    {'error': 'Invalid check_in date format. Use ISO format (YYYY-MM-DD)'},
                    status=status.HTTP_400_BAD_REQUEST
                )
        
        if not check_out_str:
            check_out = timezone.localdate() + timedelta(days=1)
        else:
            try:
                check_out = date.fromisoformat(str(check_out_str))
            except (ValueError, AttributeError):
                return Response(
                    {'error': 'Invalid check_out date format. Use ISO format (YYYY-MM-DD)'},
                    status=status.HTTP_400_BAD_REQUEST
                )
        
        if check_out <= check_in:
            return Response(
                {'error': 'Check-out date must be after check-in date'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        property_id = request.user.assigned_property.id if request.user.assigned_property else 'all'
        cache_key = f'availability_{property_id}_{check_in}_{check_out}'
        
        # Try to get from cache first
        cached_result = cache.get(cache_key)
        if cached_result:
            return Response(cached_result)
        
        # Get all room types
        room_types = RoomType.objects.filter(is_active=True)
        if request.user.assigned_property:
            room_types = room_types.filter(hotel=request.user.assigned_property)

        room_type_ids = list(room_types.values_list('id', flat=True))

        # Batch query: total available rooms per room_type
        from django.db.models import Count as _Count
        total_by_rt = {
            row['room_type_id']: row['cnt']
            for row in Room.objects.filter(
                room_type_id__in=room_type_ids,
                is_active=True,
                status__in=['VC', 'VD']
            ).values('room_type_id').annotate(cnt=_Count('id'))
        }

        # Batch query: occupied rooms per room_type for the date range
        occupied_by_rt = {
            row['rooms__room_type_id']: row['cnt']
            for row in Reservation.objects.filter(
                rooms__room_type_id__in=room_type_ids,
                check_in_date__lt=check_out,
                check_out_date__gt=check_in,
                status__in=['CONFIRMED', 'CHECKED_IN']
            ).values('rooms__room_type_id').annotate(cnt=_Count('id'))
        }

        # rooms kept for groups, and all rooms taken, in the busiest night: what is free is
        # counted as for a new booking
        from apps.reservations.services import AvailabilityService
        held_by_rt, taken_by_rt, sellable = {}, {}, {}
        for hotel_id in room_types.order_by().values_list('hotel_id', flat=True).distinct():
            for rt_id, nights in AvailabilityService.nights(hotel_id, check_in, check_out).items():
                held_by_rt[rt_id] = max(held for _booked, held in nights.values())
                taken_by_rt[rt_id] = max(booked + held for booked, held in nights.values())
            sellable.update(AvailabilityService.sellable_rooms(hotel_id).order_by().values_list(
                'room_type').annotate(_Count('id')))

        availability = []
        for room_type in room_types:
            total = total_by_rt.get(room_type.id, 0)
            occupied = occupied_by_rt.get(room_type.id, 0)
            availability.append({
                'room_type': RoomTypeSerializer(room_type).data,
                'total': total,
                'occupied': occupied,
                'held_for_groups': held_by_rt.get(room_type.id, 0),
                'available': max(0, sellable.get(room_type.id, 0) - taken_by_rt.get(room_type.id, 0))
            })
        
        result = {
            'check_in': check_in,
            'check_out': check_out,
            'availability': availability
        }
        
        # Cache result for 10 minutes
        cache.set(cache_key, result, 600)
        
        return Response(result)


class RoomImageListView(generics.ListCreateAPIView):
    """List and upload room images."""
    serializer_class = RoomImageSerializer
    pagination_class = None

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), IsAdminOrManager()]
        return [IsAuthenticated(), IsFrontDeskOrAbove()]
    
    def get_queryset(self):
        room_id = self.kwargs.get('room_id')
        qs = RoomImage.objects.filter(room_id=room_id)
        if self.request.user.assigned_property:
            qs = qs.filter(room__hotel=self.request.user.assigned_property)
        return qs
    
    def perform_create(self, serializer):
        room_id = self.kwargs.get('room_id')
        prop = self.request.user.assigned_property
        room_qs = Room.objects.filter(hotel=prop) if prop else Room.objects.all()
        room = get_object_or_404(room_qs, pk=room_id)
        serializer.save(room=room, uploaded_by=self.request.user)


class RoomImageDetailView(generics.RetrieveDestroyAPIView):
    """Retrieve or delete a specific room image."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = RoomImageSerializer
    lookup_url_kwarg = 'image_id'
    
    def get_queryset(self):
        qs = RoomImage.objects.all()
        if self.request.user.assigned_property:
            qs = qs.filter(room__hotel=self.request.user.assigned_property)
        return qs


class AvailableRoomsView(generics.ListAPIView):
    """Get available rooms for booking."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = RoomSerializer
    
    def get_queryset(self):
        check_in = self.request.query_params.get('check_in')
        check_out = self.request.query_params.get('check_out')

        qs = Room.objects.filter(is_active=True, status__in=['VC', 'VD']).select_related(
            'room_type', 'floor__building')
        if self.request.user.assigned_property:
            qs = qs.filter(hotel=self.request.user.assigned_property)

        if check_in and check_out:
            try:
                ci = date.fromisoformat(check_in)
                co = date.fromisoformat(check_out)
                booked_ids = ReservationRoom.objects.filter(
                    room__isnull=False,
                    reservation__check_in_date__lt=co,
                    reservation__check_out_date__gt=ci,
                    reservation__status__in=[
                        Reservation.Status.CONFIRMED,
                        Reservation.Status.CHECKED_IN,
                    ],
                ).values_list('room_id', flat=True)
                qs = qs.exclude(id__in=booked_ids)
            except (ValueError, TypeError):
                pass

        return qs


class RoomAmenityListCreateView(generics.ListCreateAPIView):
    """List all room amenities or create a new one."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    queryset = RoomAmenity.objects.all()
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['category']
    search_fields = ['name', 'code']
    ordering_fields = ['name', 'category']
    ordering = ['category', 'name']
    
    def get_serializer_class(self):
        if self.request.method == 'GET':
            return RoomAmenityListSerializer
        return RoomAmenitySerializer


class RoomAmenityDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a room amenity."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = RoomAmenitySerializer
    queryset = RoomAmenity.objects.all()


class RoomTypeAmenityListCreateView(generics.ListCreateAPIView):
    """List or assign amenities to a room type."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = RoomTypeAmenitySerializer
    
    def get_queryset(self):
        room_type_id = self.kwargs.get('room_type_id')
        qs = RoomTypeAmenity.objects.filter(room_type_id=room_type_id).select_related('amenity')
        if self.request.user.assigned_property:
            qs = qs.filter(room_type__hotel=self.request.user.assigned_property)
        return qs


class RoomTypeAmenityDetailView(generics.DestroyAPIView):
    """Remove an amenity from a room type."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = RoomTypeAmenitySerializer
    lookup_url_kwarg = 'amenity_assignment_id'
    
    def get_queryset(self):
        qs = RoomTypeAmenity.objects.all()
        if self.request.user.assigned_property:
            qs = qs.filter(room_type__hotel=self.request.user.assigned_property)
        return qs
