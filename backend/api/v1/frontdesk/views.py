from rest_framework import status, generics
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.filters import SearchFilter, OrderingFilter
from django_filters.rest_framework import DjangoFilterBackend
from django.shortcuts import get_object_or_404
from django.db.models import Count
from django.utils import timezone
from django.db import transaction
from django.core.exceptions import ValidationError
from datetime import date
import logging

from apps.reservations.models import Reservation, ReservationRoom
from apps.rooms.models import Room
from apps.frontdesk.models import CheckIn, RoomMove, WalkIn
from apps.frontdesk.services import FrontDeskError, check_in_guest, move_choices, move_guest
from apps.guests.models import Guest
from api.idempotency import send_once
from api.params import parse_id
from api.permissions import IsFrontDeskOrAbove
from .serializers import (
    CheckInSerializer, CheckOutSerializer, 
    CheckInRequestSerializer, CheckOutRequestSerializer, RoomMoveSerializer,
    WalkInSerializer, WalkInCreateSerializer, WalkInUpdateSerializer
)
from .checkout import check_out, refusal
from api.v1.reservations.serializers import ReservationSerializer, with_reservation_details

logger = logging.getLogger(__name__)


class DashboardView(APIView):
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    
    def get(self, request):
        today = timezone.localdate()
        property_obj = request.user.assigned_property
        
        # Room statistics
        rooms = Room.objects.filter(is_active=True)
        if property_obj:
            rooms = rooms.filter(hotel=property_obj)
        
        room_stats = rooms.values('status').annotate(count=Count('id'))
        room_stats_dict = {stat['status']: stat['count'] for stat in room_stats}
        
        # Reservation statistics
        reservations = Reservation.objects
        if property_obj:
            reservations = reservations.filter(hotel=property_obj)
        
        arrivals = reservations.filter(
            check_in_date=today,
            status__in=['CONFIRMED', 'PENDING']
        ).count()
        
        departures = reservations.filter(
            check_out_date=today,
            status='CHECKED_IN'
        ).count()
        
        in_house = reservations.filter(status='CHECKED_IN').count()
        
        return Response({
            'date': today,
            'rooms': {
                'total': rooms.count(),
                'vacant_clean': room_stats_dict.get('VC', 0),
                'vacant_dirty': room_stats_dict.get('VD', 0),
                'occupied_clean': room_stats_dict.get('OC', 0),
                'occupied_dirty': room_stats_dict.get('OD', 0),
                'out_of_order': room_stats_dict.get('OOO', 0),
            },
            'arrivals': arrivals,
            'departures': departures,
            'in_house': in_house,
        })


class CheckInView(APIView):
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]

    def post(self, request):
        return self.perform_check_in(request, request.data)

    def perform_check_in(self, request, payload):
        serializer = CheckInRequestSerializer(data=payload)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        prop = request.user.assigned_property
        mine = {'hotel': prop} if prop else {}
        if not Reservation.objects.filter(pk=data['reservation_id'], **mine).exists():
            return Response({'error': 'Reservation not found'}, status=status.HTTP_404_NOT_FOUND)
        if not Room.objects.filter(pk=data['room_id'], **mine).exists():
            return Response({'error': 'Room not found'}, status=status.HTTP_404_NOT_FOUND)
        try:
            check_in, folio = check_in_guest(data['reservation_id'], data['room_id'], request.user)
        except FrontDeskError as e:
            return Response(e.body(), status=e.status)

        response_data = CheckInSerializer(check_in).data
        response_data['folio_id'] = folio.id if folio else None
        response_data['folio_number'] = folio.folio_number if folio else None
        return Response(response_data, status=status.HTTP_201_CREATED)


class CheckOutView(APIView):
    """
    Check a guest out. 409 UNPAID_BALANCE / OPEN_ORDERS (with the amount and the folio)
    while money is open; ``allow_unpaid`` + ``reason`` for those who may allow it.
    """
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]

    def post(self, request):
        return self.perform_check_out(request, request.data)

    def perform_check_out(self, request, payload):
        serializer = CheckOutRequestSerializer(data=payload)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        prop = request.user.assigned_property
        check_in = CheckIn.objects.select_related('reservation__hotel').filter(
            pk=data['check_in_id'], **({'reservation__hotel': prop} if prop else {})).first()
        if check_in is None:
            return Response({'error': 'Check-in not found'}, status=status.HTTP_404_NOT_FOUND)
        try:
            record, extra = check_out(request, check_in.reservation,
                                      keys_returned=data.get('key_cards_returned', 0))
        except FrontDeskError as e:
            return refusal(e)
        return Response({**CheckOutSerializer(record).data, **extra}, status=status.HTTP_201_CREATED)


class RoomMoveView(APIView):
    """
    GET ?reservation=<id> or ?room=<id> (who is in it): the free rooms and what the move would cost (move_choices).
    POST: move the guest; with an idempotency key a second press answers with the same move.
    """
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]

    def get(self, request):
        prop = request.user.assigned_property
        mine = Reservation.objects.select_related('hotel').filter(**({'hotel': prop} if prop else {}))
        pk, room = (parse_id(request.query_params.get(name), name) for name in ('reservation', 'room'))
        if room:   # the guest who is in this room now
            reservation = mine.filter(status=Reservation.Status.CHECKED_IN, check_in__room_id=room,
                                      check_in__check_out__isnull=True).first()
            if reservation is None:
                return Response({'error': 'No guest is in this room.'}, status=status.HTTP_404_NOT_FOUND)
        else:
            reservation = mine.filter(pk=pk).first() if pk else None
        if reservation is None:
            return Response({'error': 'Reservation not found'}, status=status.HTTP_404_NOT_FOUND)
        try:
            return Response(move_choices(reservation))
        except FrontDeskError as e:
            return Response(e.body(), status=e.status)

    def post(self, request):
        serializer = RoomMoveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        prop = request.user.assigned_property
        if not CheckIn.objects.filter(pk=data['check_in_id'],
                                      **({'reservation__hotel': prop} if prop else {})).exists():
            return Response({'error': 'Check-in not found'}, status=status.HTTP_404_NOT_FOUND)
        if not Room.objects.filter(pk=data['new_room_id'], **({'hotel': prop} if prop else {})).exists():
            return Response({'error': 'Room not found'}, status=status.HTTP_404_NOT_FOUND)

        def answer(move):
            return {'id': move.pk, 'message': 'Room move completed', 'room_number': move.to_room.room_number}

        def make():
            try:
                move = move_guest(data['check_in_id'], data['new_room_id'], data['reason'], request.user,
                                  notes=data['notes'], new_price=data['new_price'],
                                  expected_total=data.get('expected_total'), sold_out_ok=data['sold_out_ok'])
            except FrontDeskError as e:
                return Response(e.body(), status=e.status)
            return Response(answer(move))

        def again(pk):
            move = RoomMove.objects.select_related('to_room').filter(pk=pk).first()
            return move and answer(move)

        return send_once(request, 'room_move', prop, make, again)


def _payload(request, **extra):
    """Copy the request body into a plain dict and add the given fields."""
    payload = {key: request.data.get(key) for key in request.data}
    payload.update(extra)
    return payload


class CheckInWithIDView(CheckInView):
    """Check-in with the reservation ID in the URL; same rules as CheckInView."""

    def post(self, request, pk):
        return self.perform_check_in(request, _payload(request, reservation_id=pk))


class CheckOutWithIDView(CheckOutView):
    """Check-out with the reservation ID in the URL; same rules as CheckOutView."""

    def post(self, request, pk):
        check_ins = CheckIn.objects.filter(reservation_id=pk)
        prop = request.user.assigned_property
        if prop:
            check_ins = check_ins.filter(reservation__hotel=prop)
        check_in = check_ins.order_by('-id').first()
        if not check_in:
            return Response({'error': 'Check-in record not found'}, status=status.HTTP_404_NOT_FOUND)
        return self.perform_check_out(request, _payload(request, check_in_id=check_in.id))


class ArrivalsView(APIView):
    """Get today's expected arrivals."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    
    def get(self, request):
        date_param = request.query_params.get('date')
        if date_param:
            try:
                target_date = date.fromisoformat(date_param)
            except (ValueError, TypeError):
                return Response(
                    {'error': 'Invalid date format. Use YYYY-MM-DD.'},
                    status=status.HTTP_400_BAD_REQUEST
                )
        else:
            target_date = timezone.localdate()
        
        property_obj = request.user.assigned_property
        reservations = with_reservation_details(Reservation.objects.filter(
            check_in_date=target_date,
            status__in=['CONFIRMED', 'PENDING']
        ))
        
        if property_obj:
            reservations = reservations.filter(hotel=property_obj)
        
        return Response(ReservationSerializer(reservations, many=True).data)


class DeparturesView(APIView):
    """Get today's expected departures."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    
    def get(self, request):
        date_param = request.query_params.get('date')
        if date_param:
            try:
                target_date = date.fromisoformat(date_param)
            except (ValueError, TypeError):
                return Response(
                    {'error': 'Invalid date format. Use YYYY-MM-DD.'},
                    status=status.HTTP_400_BAD_REQUEST
                )
        else:
            target_date = timezone.localdate()
        
        property_obj = request.user.assigned_property
        reservations = with_reservation_details(Reservation.objects.filter(
            check_out_date=target_date,
            status='CHECKED_IN'
        ))
        
        if property_obj:
            reservations = reservations.filter(hotel=property_obj)
        
        return Response(ReservationSerializer(reservations, many=True).data)


class InHouseView(APIView):
    """Get currently checked-in guests."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    
    def get(self, request):
        property_obj = request.user.assigned_property
        reservations = with_reservation_details(Reservation.objects.filter(
            status='CHECKED_IN'
        ))
        
        if property_obj:
            reservations = reservations.filter(hotel=property_obj)
        
        return Response(ReservationSerializer(reservations, many=True).data)


# ============= Walk-In Views =============

class WalkInListCreateView(generics.ListCreateAPIView):
    """List all walk-ins or create a new one."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['property', 'room_type', 'is_converted', 'check_in_date']
    search_fields = ['first_name', 'last_name', 'email', 'phone']
    ordering_fields = ['check_in_date', 'created_at']
    ordering = ['-created_at']
    
    def get_queryset(self):
        queryset = WalkIn.objects.select_related(
            'property', 'room_type', 'reservation', 'created_by'
        )
        if self.request.user.assigned_property:
            queryset = queryset.filter(property=self.request.user.assigned_property)
        return queryset
    
    def get_serializer_class(self):
        if self.request.method == 'POST':
            return WalkInCreateSerializer
        return WalkInSerializer
    
    def perform_create(self, serializer):
        prop = self.request.user.assigned_property
        if prop:
            serializer.save(created_by=self.request.user, property=prop)
        else:
            serializer.save(created_by=self.request.user)


class WalkInDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a walk-in."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    
    def get_queryset(self):
        queryset = WalkIn.objects.select_related(
            'property', 'room_type', 'reservation', 'created_by'
        )
        if self.request.user.assigned_property:
            queryset = queryset.filter(property=self.request.user.assigned_property)
        return queryset
    
    def get_serializer_class(self):
        if self.request.method in ['PUT', 'PATCH']:
            return WalkInUpdateSerializer
        return WalkInSerializer
    
    def perform_destroy(self, instance):
        # Prevent deletion if already converted
        if instance.is_converted:
            from rest_framework.exceptions import ValidationError
            raise ValidationError("Cannot delete walk-in that has been converted to reservation")
        instance.delete()


class ConvertWalkInView(APIView):
    """Convert a walk-in to a full reservation."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    
    @transaction.atomic
    def post(self, request, pk):
        prop = request.user.assigned_property
        walkin_qs = WalkIn.objects.filter(property=prop) if prop else WalkIn.objects.all()
        walk_in = get_object_or_404(walkin_qs, pk=pk)
        
        # Check if already converted
        if walk_in.is_converted:
            return Response(
                {'error': 'Walk-in has already been converted to reservation'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            # Create or find guest
            guest, created = Guest.objects.get_or_create(
                email=walk_in.email if walk_in.email else f"walkin_{walk_in.id}@temp.com",
                defaults={
                    'first_name': walk_in.first_name,
                    'last_name': walk_in.last_name,
                    'phone': walk_in.phone,
                }
            )
            
            # If guest exists, update info
            if not created:
                guest.first_name = walk_in.first_name
                guest.last_name = walk_in.last_name
                guest.phone = walk_in.phone
                guest.save()
            
            # Calculate total nights and amount
            nights = (walk_in.check_out_date - walk_in.check_in_date).days
            total_amount = walk_in.rate_per_night * nights
            
            # Create reservation (model auto-generates a unique confirmation_number via save())
            reservation = Reservation.objects.create(
                hotel=walk_in.property,
                guest=guest,
                check_in_date=walk_in.check_in_date,
                check_out_date=walk_in.check_out_date,
                adults=walk_in.adults,
                children=walk_in.children,
                status=Reservation.Status.CONFIRMED,
                source=Reservation.Source.WALK_IN,
                total_amount=total_amount,
                special_requests=walk_in.notes
            )
            
            # Create reservation room record
            ReservationRoom.objects.create(
                reservation=reservation,
                room_type=walk_in.room_type,
                rate_per_night=walk_in.rate_per_night,
                total_rate=total_amount,
                adults=walk_in.adults,
                children=walk_in.children,
                guest_name=f"{walk_in.first_name} {walk_in.last_name}",
            )

            # Link walk-in to reservation
            walk_in.is_converted = True
            walk_in.reservation = reservation
            walk_in.save()
            
            return Response({
                'message': 'Walk-in successfully converted to reservation',
                'reservation': ReservationSerializer(reservation).data,
                'walk_in': WalkInSerializer(walk_in).data
            })
            
        except ValidationError as e:
            logger.error(f"Validation error converting walk-in {pk}: {str(e)}")
            return Response(
                {'error': f'Failed to convert walk-in: {str(e)}'},
                status=status.HTTP_400_BAD_REQUEST
            )
        except (ValueError, TypeError) as e:
            logger.error(f"Data error converting walk-in {pk}: {str(e)}")
            return Response(
                {'error': f'Failed to convert walk-in: {str(e)}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
