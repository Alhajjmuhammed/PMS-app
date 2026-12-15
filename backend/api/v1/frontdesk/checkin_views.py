"""
Views for Front Desk operations
"""
from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters
from django.utils import timezone
from django.db import transaction
from django.db.models import Q, Count, Sum
from django.core.exceptions import ObjectDoesNotExist
from datetime import date
import logging

from apps.frontdesk.models import CheckIn, CheckOut, RoomMove, WalkIn
from apps.rooms.models import Room
from apps.reservations.models import Reservation, ReservationRoom
from apps.guests.models import Guest
from apps.billing.models import Folio, FolioCharge, ChargeCode
from decimal import Decimal
import uuid
from .checkin_serializers import (
    CheckInSerializer,
    CheckOutSerializer,
    RoomMoveSerializer,
    WalkInSerializer,
    CheckInDashboardSerializer
)

logger = logging.getLogger(__name__)

from api.permissions import IsAdminOrManager, IsFrontDeskOrAbove
from api.params import parse_date
from api.v1.reports.financial import FinancialRedactionMixin


class CheckInListCreateView(generics.ListCreateAPIView):
    """List all check-ins or create new check-in."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = CheckInSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['room', 'guest', 'reservation']
    search_fields = ['guest__first_name', 'guest__last_name', 'registration_number', 'room__room_number']
    ordering_fields = ['check_in_time', 'created_at']
    ordering = ['-check_in_time']
    
    def get_queryset(self):
        queryset = CheckIn.objects.select_related(
            'reservation', 'room', 'guest', 'checked_in_by'
        ).filter(
            room__hotel=self.request.user.assigned_property
        )
        
        # Filter by date range
        start_date = parse_date(self.request.query_params, 'start_date')
        end_date = parse_date(self.request.query_params, 'end_date')
        if start_date:
            queryset = queryset.filter(check_in_time__date__gte=start_date)
        if end_date:
            queryset = queryset.filter(check_in_time__date__lte=end_date)
        
        return queryset
    
    @transaction.atomic
    def perform_create(self, serializer):
        import uuid as _uuid
        from rest_framework.exceptions import ValidationError as DRFValidationError
        from .checkin_serializers import room_unavailable_reason

        # Validation ran without locks: lock the room and the reservation now
        # and re-check, so two desks can't put guests in the same room (or
        # check the same booking in twice) at the same moment.
        room = serializer.validated_data.get('room')
        if room is not None:
            locked_room = Room.objects.select_for_update().get(pk=room.pk)
            reason = room_unavailable_reason(locked_room)
            if reason:
                raise DRFValidationError(reason)
            serializer.validated_data['room'] = locked_room
        reservation = serializer.validated_data.get('reservation')
        if reservation is not None:
            locked_res = Reservation.objects.select_for_update().get(pk=reservation.pk)
            if locked_res.status not in ('CONFIRMED', 'PENDING') or \
                    CheckIn.objects.filter(reservation=locked_res).exists():
                raise DRFValidationError("This reservation is already checked in.")
            serializer.validated_data['reservation'] = locked_res

        check_in = serializer.save(
            checked_in_by=self.request.user,
            registration_number=f"REG-{_uuid.uuid4().hex[:10].upper()}",
        )
        
        # Update room status to occupied clean
        check_in.room.status = 'OC'
        check_in.room.fo_status = 'OCCUPIED'
        check_in.room.save()
        
        # Update reservation status if exists
        if check_in.reservation:
            check_in.reservation.status = 'CHECKED_IN'
            check_in.reservation.save()

            # Assign the checked-in room to the first unassigned ReservationRoom so that
            # the billing folio list can display the correct room number.
            unassigned_rr = check_in.reservation.rooms.filter(room__isnull=True).first()
            if unassigned_rr:
                unassigned_rr.room = check_in.room
                unassigned_rr.save(update_fields=['room'])
            elif not check_in.reservation.rooms.exists():
                # No ReservationRoom at all (e.g. legacy/seed data) — create one now
                room_type = check_in.room.room_type
                rate = room_type.base_rate if room_type else Decimal('0')
                nights = (check_in.reservation.check_out_date - check_in.reservation.check_in_date).days or 1
                ReservationRoom.objects.create(
                    reservation=check_in.reservation,
                    room=check_in.room,
                    room_type=room_type,
                    rate_per_night=rate,
                    total_rate=rate * nights,
                    adults=check_in.reservation.adults,
                    children=check_in.reservation.children,
                )

        # Auto-create a guest folio if one doesn't exist for the reservation (only with the
        # billing module on: a hotel that switched billing off checks guests in without folios)
        from api.perms import module_on
        billing_on = module_on(check_in.room.hotel, 'billing')
        folio_exists = (not billing_on) or (
            check_in.reservation
            and hasattr(check_in.reservation, 'folio')
            and check_in.reservation.folio is not None
        )
        if not folio_exists:
            folio_number = f"F-{uuid.uuid4().hex[:8].upper()}"
            folio = Folio.objects.create(
                folio_number=folio_number,
                folio_type=Folio.FolioType.GUEST,
                reservation=check_in.reservation if check_in.reservation else None,
                guest=check_in.guest,
            )
        elif billing_on:
            folio = getattr(check_in.reservation, 'folio', None) if check_in.reservation else None
        else:
            folio = None

        # Post first night's room rate charge immediately at check-in
        # (International standard: Opera, Mews, Cloudbeds all do this)
        if folio and check_in.reservation:
            from apps.billing.services import get_room_charge_code, post_room_night
            from apps.core.business_date import property_now
            hotel = check_in.reservation.hotel
            charge_date = (
                property_now(hotel, check_in.check_in_time).date()
                if check_in.check_in_time else property_now(hotel).date()
            )
            charge_code = get_room_charge_code()
            for res_room in check_in.reservation.rooms.all():
                # Once per booked room per night (shared with the night audit)
                post_room_night(folio, res_room, charge_date,
                                posted_by=check_in.checked_in_by, charge_code=charge_code)


class CheckInDetailView(generics.RetrieveUpdateAPIView):
    """Retrieve or update a check-in (no delete: it would leave room/reservation states wrong)."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = CheckInSerializer
    
    def get_queryset(self):
        return CheckIn.objects.select_related(
            'reservation', 'room', 'guest', 'checked_in_by'
        ).filter(
            room__hotel=self.request.user.assigned_property
        )


class TodayCheckInsView(generics.ListAPIView):
    """List today's check-ins."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = CheckInSerializer
    
    def get_queryset(self):
        today = timezone.now().date()
        return CheckIn.objects.select_related(
            'reservation', 'room', 'guest', 'checked_in_by'
        ).filter(
            room__hotel=self.request.user.assigned_property,
            check_in_time__date=today
        ).order_by('-check_in_time')


class CheckOutListCreateView(generics.ListCreateAPIView):
    """List all check-outs or create new check-out."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = CheckOutSerializer
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['check_in__room', 'check_in__guest']
    ordering_fields = ['check_out_time', 'created_at']
    ordering = ['-check_out_time']
    
    def get_queryset(self):
        queryset = CheckOut.objects.select_related(
            'check_in__reservation',
            'check_in__room',
            'check_in__guest',
            'checked_out_by'
        ).filter(
            check_in__room__hotel=self.request.user.assigned_property
        )
        
        # Filter by date range
        start_date = parse_date(self.request.query_params, 'start_date')
        end_date = parse_date(self.request.query_params, 'end_date')
        if start_date:
            queryset = queryset.filter(check_out_time__date__gte=start_date)
        if end_date:
            queryset = queryset.filter(check_out_time__date__lte=end_date)
        
        return queryset
    
    @transaction.atomic
    def perform_create(self, serializer):
        # Money figures come from the guest's folio, never from the client
        check_in = serializer.validated_data['check_in']
        totals = {'total_charges': Decimal('0'), 'total_payments': Decimal('0'), 'balance': Decimal('0')}
        folio = Folio.objects.filter(reservation_id=check_in.reservation_id).first() \
            if check_in.reservation_id else None
        if folio:
            folio.recalculate_totals()
            totals = {
                'total_charges': folio.total_charges + folio.total_taxes,
                'total_payments': folio.total_payments,
                'balance': folio.balance,
            }
        check_out = serializer.save(
            checked_out_by=self.request.user,
            check_out_time=timezone.now(),
            **totals,
        )
        
        # Update room status to vacant dirty
        check_out.check_in.room.status = 'VD'
        check_out.check_in.room.fo_status = 'VACANT'
        check_out.check_in.room.save()
        
        # Update reservation status if exists
        if check_out.check_in.reservation:
            check_out.check_in.reservation.status = 'CHECKED_OUT'
            check_out.check_in.reservation.save()

        # Close the folio (only if balance is zero) and auto-create invoice - not when the
        # billing module is switched off (folios and invoices are then left alone)
        from api.perms import module_on
        if not module_on(check_out.check_in.room.hotel, 'billing'):
            return
        try:
            folio = check_out.check_in.reservation.folio
            if folio.status == 'OPEN':
                if folio.balance == 0:
                    # Use service layer — enforces balance check properly
                    from apps.billing.services import BillingService
                    BillingService.close_folio(folio, closed_by=self.request.user)
                else:
                    logger.warning(
                        f"Folio {folio.folio_number} not closed at checkout — "
                        f"outstanding balance {folio.balance}"
                    )

            # Auto-create a DRAFT invoice from the folio if none exists
            from apps.billing.models import Invoice
            from apps.billing.services import next_invoice_number
            if not folio.invoices.exists():
                invoice_number = next_invoice_number(folio.hotel)
                Invoice.objects.create(
                    invoice_number=invoice_number,
                    folio=folio,
                    status=Invoice.Status.DRAFT,
                    subtotal=folio.total_charges,
                    tax_amount=folio.total_taxes,
                    total=folio.total_charges + folio.total_taxes,
                    bill_to_name=check_out.check_in.guest.full_name,
                )
        except (ObjectDoesNotExist, AttributeError) as e:
            # No folio or no reservation - non-fatal but log for monitoring
            logger.info(f"Could not process folio/invoice during checkout: {str(e)}")


class CheckOutDetailView(generics.RetrieveUpdateAPIView):
    """Retrieve or update a check-out (no delete: it would not restore room/reservation)."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = CheckOutSerializer
    
    def get_queryset(self):
        return CheckOut.objects.select_related(
            'check_in__reservation',
            'check_in__room',
            'check_in__guest',
            'checked_out_by'
        ).filter(
            check_in__room__hotel=self.request.user.assigned_property
        )


class TodayCheckOutsView(generics.ListAPIView):
    """List today's check-outs."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = CheckOutSerializer
    
    def get_queryset(self):
        today = timezone.now().date()
        return CheckOut.objects.select_related(
            'check_in__reservation',
            'check_in__room',
            'check_in__guest',
            'checked_out_by'
        ).filter(
            check_in__room__hotel=self.request.user.assigned_property,
            check_out_time__date=today
        ).order_by('-check_out_time')


class RoomMoveListCreateView(generics.ListCreateAPIView):
    """List all room moves or create new room move."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = RoomMoveSerializer
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['check_in', 'from_room', 'to_room', 'reason']
    ordering_fields = ['move_time']
    ordering = ['-move_time']
    
    def get_queryset(self):
        return RoomMove.objects.select_related(
            'check_in__guest',
            'from_room',
            'to_room',
            'moved_by'
        ).filter(
            from_room__hotel=self.request.user.assigned_property
        )
    
    @transaction.atomic
    def perform_create(self, serializer):
        room_move = serializer.save(moved_by=self.request.user)
        
        # Update room statuses
        room_move.from_room.status = 'VD'
        room_move.from_room.fo_status = 'VACANT'
        room_move.from_room.save()

        room_move.to_room.status = 'OC'
        room_move.to_room.fo_status = 'OCCUPIED'
        room_move.to_room.save()
        
        # Update check-in room
        room_move.check_in.room = room_move.to_room
        room_move.check_in.save()


class RoomMoveDetailView(generics.RetrieveUpdateAPIView):
    """Retrieve or update a room move (no delete: room statuses were already applied)."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = RoomMoveSerializer
    
    def get_queryset(self):
        return RoomMove.objects.select_related(
            'check_in__guest',
            'from_room',
            'to_room',
            'moved_by'
        ).filter(
            from_room__hotel=self.request.user.assigned_property
        )


class WalkInListCreateView(generics.ListCreateAPIView):
    """List all walk-ins or create new walk-in."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = WalkInSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['is_converted']
    search_fields = ['first_name', 'last_name', 'phone']
    ordering_fields = ['check_in_date', 'created_at']
    ordering = ['-created_at']

    def get_queryset(self):
        prop = self.request.user.assigned_property
        qs = WalkIn.objects.select_related('room_type', 'property', 'created_by')
        if prop:
            qs = qs.filter(property=prop)
        return qs

    def perform_create(self, serializer):
        prop = self.request.user.assigned_property
        if prop:
            serializer.save(property=prop, created_by=self.request.user)
        else:
            serializer.save(created_by=self.request.user)


class WalkInDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a walk-in."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = WalkInSerializer

    def get_queryset(self):
        prop = self.request.user.assigned_property
        qs = WalkIn.objects.select_related('room_type', 'property', 'created_by')
        if prop:
            qs = qs.filter(property=prop)
        return qs


class ConvertWalkInView(APIView):
    """Convert walk-in to reservation."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    
    @transaction.atomic
    def post(self, request, pk):
        try:
            walk_in = WalkIn.objects.select_for_update().get(
                pk=pk,
                property=request.user.assigned_property
            )
            
            if walk_in.is_converted:
                return Response(
                    {'error': 'Walk-in already converted to reservation'},
                    status=status.HTTP_400_BAD_REQUEST
                )

            if walk_in.room_type_id and walk_in.room_type.hotel_id != walk_in.property_id:
                return Response(
                    {'error': 'Walk-in room type belongs to a different property'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            if not walk_in.room_type_id:
                return Response(
                    {'error': 'Walk-in has no room type'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            check_in_date = walk_in.check_in_date
            check_out_date = walk_in.check_out_date
            if check_out_date <= check_in_date:
                return Response(
                    {'error': 'Check-out date must be after check-in date'},
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Same availability rule and lock as ReservationCreateView: the room
            # type row is locked so two bookings can't take the last room.
            from apps.rooms.models import RoomType
            from apps.reservations.services import AvailabilityService
            room_type = RoomType.objects.select_for_update().get(pk=walk_in.room_type_id)
            free = AvailabilityService.room_type_free_count(
                walk_in.property_id, room_type.id, check_in_date, check_out_date
            )
            if free < 1:
                return Response(
                    {
                        'error': f'No {room_type.name} rooms available for '
                                 f'{check_in_date.isoformat()} to {check_out_date.isoformat()}.',
                        'code': 'NO_AVAILABILITY',
                        'available': 0,
                    },
                    status=status.HTTP_409_CONFLICT,
                )

            # Pricing as for normal reservations: the agreed walk-in rate, else
            # the property's active rate for the room type, else its base rate.
            nights = (check_out_date - check_in_date).days
            nightly_rate = walk_in.rate_per_night
            if not nightly_rate:
                from apps.rates.models import RoomRate
                room_rate = RoomRate.objects.filter(
                    room_type=room_type,
                    is_active=True,
                    rate_plan__property=walk_in.property,
                    rate_plan__is_active=True,
                ).order_by('rate_plan__rate_type').first()
                nightly_rate = room_rate.single_rate if room_rate else room_type.base_rate
            nightly_rate = nightly_rate or Decimal('0')
            total = nightly_rate * nights

            # Get or create a Guest record from the walk-in contact info,
            # only ever matching guests of this property.
            property_guests = Guest.objects.filter(home_property=walk_in.property)
            guest = None
            if walk_in.email:
                guest = property_guests.filter(email__iexact=walk_in.email).first()
            if guest is None:
                guest = property_guests.filter(
                    phone=walk_in.phone,
                    first_name=walk_in.first_name,
                    last_name=walk_in.last_name,
                ).first()
            if guest is None:
                guest = Guest.objects.create(
                    first_name=walk_in.first_name,
                    last_name=walk_in.last_name,
                    email=walk_in.email or '',
                    phone=walk_in.phone,
                    home_property=walk_in.property,
                )

            # Create reservation from walk-in
            reservation = Reservation.objects.create(
                hotel=walk_in.property,
                guest=guest,
                check_in_date=walk_in.check_in_date,
                check_out_date=walk_in.check_out_date,
                adults=walk_in.adults,
                children=walk_in.children,
                status='CONFIRMED',
                source='WALK_IN',
                internal_notes=walk_in.notes,
                total_amount=total,
                created_by=request.user,
            )

            # Link the requested room type to the reservation
            ReservationRoom.objects.create(
                reservation=reservation,
                room_type=room_type,
                rate_per_night=nightly_rate,
                total_rate=total,
                adults=walk_in.adults,
                children=walk_in.children,
            )

            # Mark walk-in as converted
            walk_in.is_converted = True
            walk_in.reservation = reservation
            walk_in.save()
            
            return Response({
                'message': 'Walk-in converted to reservation successfully',
                'reservation_id': reservation.id,
                'confirmation_number': reservation.confirmation_number
            }, status=status.HTTP_200_OK)
            
        except WalkIn.DoesNotExist:
            return Response(
                {'error': 'Walk-in not found'},
                status=status.HTTP_404_NOT_FOUND
            )


class FrontDeskDashboardView(FinancialRedactionMixin, APIView):
    """Front desk dashboard statistics (revenue_today is null without reports.financial)."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    
    def get(self, request):
        today = date.today()
        property_obj = request.user.assigned_property
        
        # Get statistics
        total_check_ins_today = CheckIn.objects.filter(
            room__hotel=property_obj,
            check_in_time__date=today
        ).count()
        
        total_check_outs_today = CheckOut.objects.filter(
            check_in__room__hotel=property_obj,
            check_out_time__date=today
        ).count()
        
        # Expected arrivals (reservations with check-in today, not yet checked in)
        expected_arrivals = Reservation.objects.filter(
            hotel=property_obj,
            check_in_date=today,
            status='CONFIRMED'
        ).exclude(
            check_in__isnull=False
        ).count()
        
        # Expected departures (check-ins with expected checkout today, not yet checked out)
        expected_departures = CheckIn.objects.filter(
            room__hotel=property_obj,
            expected_check_out=today
        ).exclude(
            check_out__isnull=False
        ).count()
        
        # In-house guests (checked in, not checked out)
        in_house_guests = CheckIn.objects.filter(
            room__hotel=property_obj
        ).exclude(
            check_out__isnull=False
        ).count()
        
        # Room statistics
        room_stats = Room.objects.filter(
            hotel=property_obj
        ).aggregate(
            available=Count('id', filter=Q(status='VC')),
            occupied=Count('id', filter=Q(fo_status='OCCUPIED')),
            dirty=Count('id', filter=Q(status__in=['VD', 'OD']))
        )
        
        walk_ins_today = WalkIn.objects.filter(
            property=property_obj,
            created_at__date=today
        ).count()
        
        room_moves_today = RoomMove.objects.filter(
            from_room__hotel=property_obj,
            move_time__date=today
        ).count()

        # Additional fields needed by dashboard frontend
        total_rooms = Room.objects.filter(hotel=property_obj).count()
        occupied_rooms = room_stats['occupied'] or 0
        occupancy_rate = round((occupied_rooms / total_rooms * 100), 1) if total_rooms > 0 else 0
        total_reservations_today = Reservation.objects.filter(
            hotel=property_obj,
            check_in_date=today,
            status__in=['CONFIRMED', 'CHECKED_IN', 'PENDING']
        ).count()

        # Revenue today = payments received today (property local date) on
        # this property's folios, net of refunded/failed ones.
        from apps.billing.models import Payment
        from apps.core.business_date import property_tz
        from datetime import datetime, time as _time, timedelta as _td
        revenue_today = Decimal('0')
        if property_obj is not None:
            tz = property_tz(property_obj)
            local_today = timezone.localtime(timezone.now(), tz).date()
            day_start = datetime.combine(local_today, _time.min, tzinfo=tz)
            revenue_today = Payment.objects.filter(
                Q(folio__reservation__hotel=property_obj)
                | Q(folio__reservation__isnull=True, folio__guest__home_property=property_obj),
                status=Payment.Status.COMPLETED,
                payment_date__gte=day_start,
                payment_date__lt=day_start + _td(days=1),
            ).aggregate(total=Sum('amount'))['total'] or Decimal('0')

        data = {
            'total_check_ins_today': total_check_ins_today,
            'total_check_outs_today': total_check_outs_today,
            'expected_arrivals': expected_arrivals,
            'expected_departures': expected_departures,
            'in_house_guests': in_house_guests,
            'available_rooms': room_stats['available'] or 0,
            'occupied_rooms': occupied_rooms,
            'dirty_rooms': room_stats['dirty'] or 0,
            'walk_ins_today': walk_ins_today,
            'room_moves_today': room_moves_today,
            # Alias fields for frontend DashboardStats compatibility
            'total_rooms': total_rooms,
            'check_ins_today': total_check_ins_today,
            'check_outs_today': total_check_outs_today,
            'total_reservations_today': total_reservations_today,
            'occupancy_rate': occupancy_rate,
            # Integer (whole currency units) - the field has always been an int
            'revenue_today': int(revenue_today.quantize(Decimal('1'))),
            'pending_maintenance': 0,
            'housekeeping_pending': 0,
        }
        
        serializer = CheckInDashboardSerializer(data)
        return Response(serializer.data)
