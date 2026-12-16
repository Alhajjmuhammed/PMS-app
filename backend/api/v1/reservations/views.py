from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.exceptions import APIException, ValidationError as DRFValidationError
from rest_framework.filters import SearchFilter, OrderingFilter
from django_filters.rest_framework import DjangoFilterBackend
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.db import transaction
from django.utils.decorators import method_decorator
from django.core.exceptions import ValidationError
from django_ratelimit.decorators import ratelimit
from api.ratelimit import token_user_or_ip_key
from datetime import date, datetime, timedelta
import logging

from apps.reservations.bookings import BookingError, mark_cancelled
from apps.reservations.groups import cancel_group
from apps.reservations.models import Reservation, GroupBooking
from apps.reservations.pricing import book_room, change_dates
from apps.reservations.services import AvailabilityService
from apps.rates.services import PricingError, PricingService
from apps.rates.models import RatePlan
from apps.guests.models import Guest
from apps.rooms.models import RoomType
from apps.channels.models import Channel
from apps.frontdesk.models import CheckIn
from api.permissions import IsAdminOrManager, IsFrontDeskOrAbove
from .serializers import (
    ReservationSerializer, ReservationCreateSerializer, with_reservation_details,
    GroupBookingSerializer, GroupBookingCreateSerializer, GroupBookingUpdateSerializer,
    with_group_details,
)
from api.idempotency import send_once
from api.locking import LockedUpdateMixin
from api.params import MAX_AMOUNT, parse_date, parse_id

logger = logging.getLogger(__name__)


def _input_error(e):
    """Message for a bad availability / price request: a ValidationError's own text, else a
    plain message (never Python's internal error text, e.g. for missing or malformed dates)."""
    if isinstance(e, ValidationError):
        return '; '.join(e.messages)
    return 'Missing or invalid input: check the dates (YYYY-MM-DD) and numbers sent.'


@method_decorator(ratelimit(key=token_user_or_ip_key, rate='100/m', method='GET', block=False), name='dispatch')
class ReservationListView(generics.ListCreateAPIView):
    """
    List all reservations or create a new reservation.
    
    GET:
    Returns a paginated list of reservations with filtering, search, and ordering capabilities.
    
    Query Parameters:
    - status: Filter by reservation status (PENDING, CONFIRMED, CHECKED_IN, CHECKED_OUT, CANCELLED, NO_SHOW)
    - source: Filter by booking source (WALK_IN, PHONE, WEBSITE, OTA, CORPORATE)
    - check_in_date: Filter by check-in date
    - check_out_date: Filter by check-out date
    - start_date: Filter reservations checking in after this date
    - end_date: Filter reservations checking out before this date
    - search: Search by confirmation number, guest name, email, booking code, group name or code
    - booking, group: Only the rooms of this booking / group (ids)
    - ordering: Sort results (check_in_date, created_at, total_amount)
    - page: Page number for pagination
    - page_size: Number of results per page
    
    POST:
    Create a new reservation. Requires room type, dates, and guest information.
    
    Example GET:
    ```
    GET /api/v1/reservations/?status=CONFIRMED&start_date=2026-04-15&ordering=-check_in_date
    ```
    
    Example POST:
    ```
    POST /api/v1/reservations/
    {
      "guest_id": 1,
      "room_type_id": 2,
      "check_in_date": "2026-04-15",
      "check_out_date": "2026-04-20",
      "adults": 2,
      "children": 1,
      "room_rate": 150.00,
      "special_requests": "Late check-out if possible"
    }
    ```
    """
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = ReservationSerializer
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['status', 'source', 'check_in_date', 'check_out_date']
    search_fields = ['confirmation_number', 'guest__first_name', 'guest__last_name', 'guest__email',
                     'booking__code', 'group__name', 'group__code']
    ordering_fields = ['check_in_date', 'created_at', 'total_amount']
    ordering = ['-created_at']
    
    def get_serializer_class(self):
        if self.request.method == 'POST':
            return ReservationCreateSerializer
        return ReservationSerializer

    def create(self, request, *args, **kwargs):
        # Same rules as /reservations/create/ (availability lock, channel tagging)
        return ReservationCreateView().post(request)
    
    def get_queryset(self):
        qs = with_reservation_details(Reservation.objects.all())

        # Filter by property to enforce data isolation
        if self.request.user.assigned_property:
            qs = qs.filter(hotel=self.request.user.assigned_property)

        # Filter by guest id (used by new-folio reservation picker)
        guest_id = self.request.query_params.get('guest')
        if guest_id:
            qs = qs.filter(guest__id=guest_id)

        # The rooms of one booking / of one group
        for name in ('booking', 'group'):
            pk = parse_id(self.request.query_params.get(name), name)
            if pk is not None:
                qs = qs.filter(**{f'{name}_id': pk})

        # Date range filter
        start_date = parse_date(self.request.query_params, 'start_date')
        end_date = parse_date(self.request.query_params, 'end_date')
        
        if start_date:
            qs = qs.filter(check_in_date__gte=start_date)
        if end_date:
            qs = qs.filter(check_out_date__lte=end_date)

        # Calendar range (the web calendar sends the first and last day of the
        # month in these): every stay touching the window, inclusive - it ends
        # on/after the window start and starts on/before the window end.
        range_start = self._date_param('check_in_date__gte')
        range_end = self._date_param('check_out_date__lte')
        if range_start:
            qs = qs.filter(check_out_date__gte=range_start)
        if range_end:
            qs = qs.filter(check_in_date__lte=range_end)

        return qs

    def _date_param(self, name):
        return parse_date(self.request.query_params, name)


class NoAvailability(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = 'NO_AVAILABILITY'


def refuse_status_change(request, instance, actions):
    """
    ``status`` is server-controlled: it changes only through the workflow endpoints
    (which carry their own permissions). A PUT/PATCH that tries to change it is a 400
    instead of being silently ignored. Sending the current status is harmless.
    """
    data = request.data
    requested = data.get('status') if hasattr(data, 'get') else None
    if requested not in (None, '') and str(requested) != str(instance.status):
        raise DRFValidationError({'status': f'The status cannot be edited here; use {actions}.'})


class ReservationDetailView(LockedUpdateMixin, generics.RetrieveUpdateAPIView):
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    required_perms = {'GET': 'reservations.view', 'PUT': 'reservations.edit', 'PATCH': 'reservations.edit'}
    serializer_class = ReservationSerializer

    @transaction.atomic
    def perform_update(self, serializer):
        """
        Re-check availability when dates change (or a booking is re-activated),
        and keep the price in line with the new number of nights.
        """
        reservation = serializer.instance
        refuse_status_change(self.request, reservation, 'confirm, check-in, check-out, cancel or no-show')
        data = serializer.validated_data
        old_in, old_out = reservation.check_in_date, reservation.check_out_date
        new_in = data.get('check_in_date', old_in)
        new_out = data.get('check_out_date', old_out)
        new_status = data.get('status', reservation.status)
        dates_changed = (new_in, new_out) != (old_in, old_out)

        if new_out <= new_in:
            raise DRFValidationError({'check_out_date': 'Check-out date must be after check-in date.'})
        if dates_changed and (new_out - new_in).days > 365:
            raise DRFValidationError({'check_out_date': 'Maximum stay is 365 nights.'})
        if dates_changed and reservation.status == 'CHECKED_OUT':
            raise DRFValidationError({'check_out_date': 'The guest has left: the dates of this stay cannot be changed.'})
        if new_in != old_in and reservation.status == 'CHECKED_IN':
            raise DRFValidationError({'check_in_date': 'The guest is in the house: only the check-out date can be changed.'})

        holds_inventory = new_status in AvailabilityService.INVENTORY_STATUSES
        reactivated = holds_inventory and reservation.status not in AvailabilityService.INVENTORY_STATUSES
        if holds_inventory and (dates_changed or reactivated):
            needed = {}
            for rr in reservation.rooms.all():
                needed[rr.room_type_id] = needed.get(rr.room_type_id, 0) + 1
            # Lock the room types (same lock as new bookings) so a concurrent
            # booking can't take the room while this change is being checked.
            room_types = RoomType.objects.select_for_update(no_key=True).filter(id__in=needed).order_by('id')
            # The nights he has already are his, also where the type is sold out (he was moved
            # into it): only the others have to be free.
            nights = [(new_in, new_out)] if reactivated or new_out <= old_in or new_in >= old_out else [
                (first, last) for first, last in ((new_in, old_in), (old_out, new_out)) if first < last]
            for rt in room_types if nights else ():
                free = min(AvailabilityService.room_type_free_count(
                    reservation.hotel_id, rt.id, first, last, exclude_reservation_id=reservation.id,
                ) for first, last in nights)
                if free < needed[rt.id]:
                    raise NoAvailability({
                        'error': AvailabilityService.no_rooms_text(
                            reservation.hotel_id, rt, new_in, new_out, reservation.id),
                        'code': 'NO_AVAILABILITY',
                        'available': free,
                    })

        guests_before = (reservation.adults, reservation.children)
        reservation = serializer.save(modified_by=self.request.user)

        # Agreed nights keep their price, new ones get the hotel's price
        if dates_changed:
            change_dates(reservation)
            CheckIn.objects.filter(reservation=reservation).update(expected_check_out=new_out)

        # A tax per person on nights that are already on the bill: from tonight on, or
        # (guests_since 'arrival') for the whole stay when the number was wrong from the start
        if reservation.status == 'CHECKED_IN' and (reservation.adults, reservation.children) != guests_before:
            from apps.billing.taxes import follow_guests
            from apps.core.business_date import property_today
            first = property_today(reservation.hotel)
            if self.request.data.get('guests_since') == 'arrival':
                first = date.min
            follow_guests(reservation, first, self.request.user)

    def get_queryset(self):
        qs = Reservation.objects.select_related(
            'guest', 'hotel', 'created_by'
        ).prefetch_related(
            'rooms__room__room_type',
            'check_in__checked_in_by',
            'check_in__room',
            'check_in__check_out__checked_out_by',
        )
        if self.request.user.assigned_property:
            qs = qs.filter(hotel=self.request.user.assigned_property)
        return qs


def guest_of_booking(data, hotel, prop):
    """Get or create the guest named in a new booking (scoped to this property)."""
    if 'guest_id' in data:
        # Scope to guests belonging to this property (uses home_property isolation)
        guest_qs = Guest.objects.filter(home_property=prop) if prop else Guest.objects.all()
        return get_object_or_404(guest_qs, pk=data['guest_id'])
    email = (data.get('guest_email') or '').strip()
    guest = None
    if email:
        guest = Guest.objects.filter(email__iexact=email, home_property=hotel).first()
    if guest is None:
        guest = Guest.objects.create(
            first_name=data.get('guest_first_name', ''),
            last_name=data.get('guest_last_name', ''),
            email=email,
            phone=data.get('guest_phone', ''),
            home_property=hotel,
        )
    return guest


class ReservationCreateView(APIView):
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]

    # Field names an external connector may use for its own booking number
    EXTERNAL_ID_KEYS = ('external_id', 'external_reference', 'booking_reference', 'reference')

    def _external_id(self, request):
        for key in self.EXTERNAL_ID_KEYS:
            value = request.data.get(key)
            if value not in (None, ''):
                return str(value).strip()[:100]
        return ''

    def post(self, request):
        # A connector account repeats a booking with its own booking number (below), not with a key
        if Channel.objects.filter(connector_user=request.user, is_active=True).exists():
            return self._create(request)
        prop = request.user.assigned_property

        def again(pk):
            found = Reservation.objects.filter(pk=pk, **({'hotel': prop} if prop else {})).first()
            return found and ReservationSerializer(found).data

        return send_once(request, 'booking', prop, lambda: self._create(request), again)

    @transaction.atomic
    def _create(self, request):
        serializer = ReservationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        prop = request.user.assigned_property
        check_in = data['check_in_date']
        check_out = data['check_out_date']

        # Room type must belong to the user's property. select_for_update locks
        # the room type row so two bookings for the same type are processed one
        # at a time - this is what stops double-booking the last room.
        room_type_qs = RoomType.objects.select_for_update(no_key=True)
        if prop:
            room_type_qs = room_type_qs.filter(hotel=prop)
        room_type = get_object_or_404(room_type_qs, pk=data['room_type_id'])
        hotel = prop or room_type.hotel

        # Bookings made by a channel connector account (e.g. JamboGo) are
        # tagged with that channel automatically.
        channel = Channel.objects.filter(connector_user=request.user, is_active=True).first()
        external_id = self._external_id(request)

        # Idempotency: a connector retrying the same booking gets the existing one back
        if channel and external_id:
            existing = Reservation.objects.filter(
                hotel=hotel, channel=channel, external_id=external_id
            ).exclude(status=Reservation.Status.CANCELLED).first()
            if existing:
                return Response(ReservationSerializer(existing).data, status=status.HTTP_200_OK)

        free = AvailabilityService.room_type_free_count(hotel.id, room_type.id, check_in, check_out)
        if free < 1:
            return Response(
                {
                    'error': AvailabilityService.no_rooms_text(hotel.id, room_type, check_in, check_out),
                    'code': 'NO_AVAILABILITY',
                    'available': 0,
                },
                status=status.HTTP_409_CONFLICT,
            )

        # A rate typed by the desk (or sent by the channel) is the agreed rate for every
        # night; otherwise each night has the hotel's price, the same as in the quote.
        nightly_rate = data.get('room_rate')
        rate_plan = RatePlan.objects.filter(
            pk=data['rate_plan_id'], property=hotel, is_active=True).first() if data.get('rate_plan_id') else None
        if data.get('rate_plan_id') and rate_plan is None and nightly_rate is None and channel is None:
            return Response({'error': 'Rate plan not found', 'code': 'NO_RATE_PLAN'},
                            status=status.HTTP_400_BAD_REQUEST)
        if nightly_rate and nightly_rate * (check_out - check_in).days > MAX_AMOUNT:
            return Response({'error': 'This amount is too large.'}, status=status.HTTP_400_BAD_REQUEST)
        nightly = None
        if nightly_rate is None:
            try:
                nightly, rate_plan = PricingService.price_stay(
                    room_type, check_in, check_out, data.get('adults', 1), data.get('children', 0), rate_plan,
                    ignore_closed=channel is not None)
            except PricingError as e:
                if channel is None:
                    hint = '' if e.code == 'CLOSED' else ' Set a price for this room type first.'
                    return Response({'error': f'{e}.{hint}', 'code': e.code}, status=status.HTTP_400_BAD_REQUEST)
                nightly_rate = 0   # the channel has sold it already: keep the booking

        guest = guest_of_booking(data, hotel, prop)

        if channel:
            source = Reservation.Source.OTA
            internal_notes = f'Booked via {channel.name} connector'
            if external_id:
                internal_notes += f' (ref {external_id})'
        else:
            source = data.get('source', Reservation.Source.DIRECT)
            internal_notes = ''

        # Create reservation — always use the user's assigned property, never trust client-supplied hotel
        reservation = Reservation.objects.create(
            hotel=hotel,
            guest=guest,
            check_in_date=check_in,
            check_out_date=check_out,
            adults=data.get('adults', 1),
            children=data.get('children', 0),
            source=source,
            channel=channel,
            external_id=external_id,
            internal_notes=internal_notes,
            rate_plan=rate_plan,
            special_requests=data.get('special_requests', ''),
            created_by=request.user
        )
        book_room(reservation, room_type, nightly=nightly, rate=nightly_rate)
        
        return Response(
            ReservationSerializer(reservation).data,
            status=status.HTTP_201_CREATED
        )


@method_decorator(ratelimit(key=token_user_or_ip_key, rate='30/m', method='POST', block=False), name='dispatch')
class CancelReservationView(APIView):
    """
    Cancel an existing reservation.
    
    Cancels a reservation and updates its status. Cannot cancel reservations
    that are already checked in.
    
    POST Parameters:
    - reason (optional): Cancellation reason
    
    Returns:
    - Updated reservation with CANCELLED status
    
    Errors:
    - 404: Reservation not found
    - 400: Cannot cancel checked-in reservation
    - 429: Rate limit exceeded
    
    Example:
    ```
    POST /api/v1/reservations/123/cancel/
    {
      "reason": "Guest changed travel plans"
    }
    ```
    """
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    
    @transaction.atomic
    def post(self, request, pk):
        # Check if rate limited
        if getattr(request, 'limited', False):
            return Response(
                {'error': 'Rate limit exceeded. Please try again later.'},
                status=status.HTTP_429_TOO_MANY_REQUESTS
            )
        
        try:
            qs = Reservation.objects.select_for_update(no_key=True)   # he may be checked in right now
            if request.user.assigned_property:
                qs = qs.filter(hotel=request.user.assigned_property)
            reservation = qs.get(pk=pk)
        except Reservation.DoesNotExist:
            return Response({'error': 'Reservation not found'}, status=status.HTTP_404_NOT_FOUND)
        
        if reservation.status == 'CHECKED_IN':
            return Response(
                {'error': 'The guest is already checked in, so this reservation cannot be cancelled. '
                          'Check the guest out instead (an early departure if the stay ends now).',
                 'code': 'checked_in'},
                status=status.HTTP_400_BAD_REQUEST
            )
        # Finished / already-closed bookings can't be cancelled either (a
        # no-show has to be reinstated first).
        if reservation.status in ('CHECKED_OUT', 'NO_SHOW', 'CANCELLED'):
            return Response(
                {'error': f'A reservation that is {reservation.get_status_display().lower()} cannot be cancelled.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        mark_cancelled(reservation, request.user, request.data.get('reason', ''))
        
        return Response(ReservationSerializer(reservation).data)


class ConfirmReservationView(APIView):
    """Set reservation status to CONFIRMED. Only valid from PENDING."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]

    @transaction.atomic
    def post(self, request, pk):
        try:
            qs = Reservation.objects.select_for_update(no_key=True)   # he may be checked in right now
            if request.user.assigned_property:
                qs = qs.filter(hotel=request.user.assigned_property)
            reservation = qs.get(pk=pk)
        except Reservation.DoesNotExist:
            return Response({'error': 'Reservation not found'}, status=status.HTTP_404_NOT_FOUND)

        if reservation.status not in ('PENDING', 'WAITLIST'):
            return Response(
                {'error': f'Cannot confirm a reservation with status {reservation.status}'},
                status=status.HTTP_400_BAD_REQUEST
            )

        reservation.status = 'CONFIRMED'
        reservation.modified_by = request.user
        reservation.save(update_fields=['status', 'modified_by'])
        return Response(ReservationSerializer(reservation).data)


class NoShowView(APIView):
    """Mark a reservation as NO_SHOW. Only valid from CONFIRMED or PENDING."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]

    @transaction.atomic
    def post(self, request, pk):
        try:
            qs = Reservation.objects.select_for_update(no_key=True)   # he may be checked in right now
            if request.user.assigned_property:
                qs = qs.filter(hotel=request.user.assigned_property)
            reservation = qs.get(pk=pk)
        except Reservation.DoesNotExist:
            return Response({'error': 'Reservation not found'}, status=status.HTTP_404_NOT_FOUND)

        if reservation.status not in ('PENDING', 'CONFIRMED'):
            return Response(
                {'error': f'Cannot mark as no-show a reservation with status {reservation.status}'},
                status=status.HTTP_400_BAD_REQUEST
            )

        reservation.status = 'NO_SHOW'
        reservation.modified_by = request.user
        reservation.save(update_fields=['status', 'modified_by'])
        return Response(ReservationSerializer(reservation).data)


class ReinstateNoShowView(APIView):
    """
    Put a NO_SHOW reservation back to CONFIRMED (late arrival, or a no-show
    set by the night audit by mistake). Manager/Admin only. The room type
    inventory is re-checked under the same lock new bookings use; the stay
    must not be over yet.
    """
    permission_classes = [IsAuthenticated, IsAdminOrManager]

    @transaction.atomic
    def post(self, request, pk):
        from apps.core.business_date import property_today
        from apps.reservations.models import ReservationLog

        qs = Reservation.objects.select_for_update(no_key=True)
        if request.user.assigned_property:
            qs = qs.filter(hotel=request.user.assigned_property)
        reservation = qs.filter(pk=pk).first()
        if reservation is None:
            return Response({'error': 'Reservation not found'}, status=status.HTTP_404_NOT_FOUND)

        if reservation.status != Reservation.Status.NO_SHOW:
            return Response(
                {'error': f'Only no-show reservations can be reinstated (status is {reservation.status})'},
                status=status.HTTP_400_BAD_REQUEST
            )
        if reservation.check_out_date <= property_today(reservation.hotel):
            return Response(
                {'error': 'The stay dates are already over; create a new reservation instead.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        needed = {}
        for rr in reservation.rooms.all():
            needed[rr.room_type_id] = needed.get(rr.room_type_id, 0) + 1
        room_types = RoomType.objects.select_for_update(no_key=True).filter(id__in=needed).order_by('id')
        # The nights that are over need no room: his own may have been sold to somebody else then
        first = max(reservation.check_in_date, property_today(reservation.hotel))
        for rt in room_types:
            free = AvailabilityService.room_type_free_count(
                reservation.hotel_id, rt.id, first, reservation.check_out_date,
                exclude_reservation_id=reservation.id,
            )
            if free < needed[rt.id]:
                return Response(
                    {
                        'error': AvailabilityService.no_rooms_text(
                            reservation.hotel_id, rt, first, reservation.check_out_date, reservation.id),
                        'code': 'NO_AVAILABILITY',
                        'available': free,
                    },
                    status=status.HTTP_409_CONFLICT,
                )

        reservation.status = Reservation.Status.CONFIRMED
        reservation.modified_by = request.user
        reservation.save(update_fields=['status', 'modified_by', 'updated_at'])
        ReservationLog.objects.create(
            reservation=reservation,
            action='REINSTATED',
            old_value='NO_SHOW',
            new_value='CONFIRMED',
            notes=str(request.data.get('reason', '') or '')[:1000],
            user=request.user,
        )
        return Response(ReservationSerializer(reservation).data)


class ReservationCheckoutView(APIView):
    """
    GET: what the guest owes if he leaves now (nights not posted yet counted in, orders
    of the restaurant that are not on the bill, money the hotel owes him).
    POST: check the guest out. Refused (409, code UNPAID_BALANCE or OPEN_ORDERS, with
    the amount and the folio id) while money is open, unless ``allow_unpaid`` is sent
    with a ``reason`` by someone who may allow it. {"prepare": true} only puts the
    missing nights on the folio, so that the whole bill can be paid.
    """
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]

    def _reservation(self, request, pk):
        qs = Reservation.objects.select_related('hotel')
        if request.user.assigned_property:
            qs = qs.filter(hotel=request.user.assigned_property)
        return qs.filter(pk=pk).first()

    def get(self, request, pk):
        from api.v1.frontdesk.checkout import bill_response
        reservation = self._reservation(request, pk)
        if reservation is None:
            return Response({'error': 'Reservation not found'}, status=status.HTTP_404_NOT_FOUND)
        return bill_response(request, reservation)

    def post(self, request, pk):
        from api.v1.frontdesk.checkout import bill_response, check_out, refusal
        from apps.frontdesk.services import FrontDeskError

        reservation = self._reservation(request, pk)
        if reservation is None:
            return Response({'error': 'Reservation not found'}, status=status.HTTP_404_NOT_FOUND)
        if request.data.get('prepare') is True:
            return bill_response(request, reservation, prepare=True)
        try:
            _record, extra = check_out(request, reservation)
        except FrontDeskError as e:
            return refusal(e)
        reservation = with_reservation_details(Reservation.objects.filter(pk=pk)).get()
        return Response({**ReservationSerializer(reservation).data, **extra})


class ArrivalsView(generics.ListAPIView):
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = ReservationSerializer

    def get_queryset(self):
        arrival_date = parse_date(self.request.query_params, 'date', default=timezone.localdate())
        qs = Reservation.objects.filter(
            check_in_date=arrival_date,
            status__in=['CONFIRMED', 'PENDING']
        )
        if self.request.user.assigned_property:
            qs = qs.filter(hotel=self.request.user.assigned_property)
        return qs


class DeparturesView(generics.ListAPIView):
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = ReservationSerializer

    def get_queryset(self):
        departure_date = parse_date(self.request.query_params, 'date', default=timezone.localdate())
        qs = Reservation.objects.filter(
            check_out_date=departure_date,
            status='CHECKED_IN'
        )
        if self.request.user.assigned_property:
            qs = qs.filter(hotel=self.request.user.assigned_property)
        return qs


def _scoped_pricing_inputs(request):
    """
    For property-bound users: force the property to their own and make sure the
    requested room type / rate plan belong to it. Returns (property_id, error_response).
    """
    from apps.rates.models import RatePlan
    user = request.user
    # the system admin is limited only when working on one property (X-Property-Id)
    prop = user.assigned_property if (not user.is_superuser or getattr(user, '_acting_property_id', None)) else None
    property_id = request.data.get('hotel_id') or request.data.get('property_id')
    if prop is None:
        return property_id, None
    room_type_id = request.data.get('room_type_id')
    rate_plan_id = request.data.get('rate_plan_id')
    try:
        if room_type_id not in (None, '') and not RoomType.objects.filter(
                pk=int(room_type_id), hotel=prop).exists():
            return None, Response({'error': 'Room type not found.'}, status=status.HTTP_404_NOT_FOUND)
        if rate_plan_id not in (None, '') and not RatePlan.objects.filter(
                pk=int(rate_plan_id), property=prop).exists():
            return None, Response({'error': 'Rate plan not found.'}, status=status.HTTP_404_NOT_FOUND)
    except (TypeError, ValueError):
        return None, Response({'error': 'Invalid id.'}, status=status.HTTP_400_BAD_REQUEST)
    return prop.id, None


def _stay_price(hotel_id, room_type_id, check_in, check_out, request):
    """Price of the stay (before tax) as a new booking would get it; None: no price or no room type asked for."""
    room_type = RoomType.objects.filter(pk=room_type_id, hotel_id=hotel_id).first() if room_type_id else None
    if room_type is None:
        return None
    try:
        nightly, _plan = PricingService.price_stay(
            room_type, check_in, check_out, int(request.data.get('adults') or 1),
            int(request.data.get('children') or 0))
    except PricingError:
        return None
    total = sum(night['rate'] for night in nightly)
    return {'total': f'{total:.2f}', 'average_rate': f'{total / len(nightly):.2f}'}


class CheckAvailabilityView(APIView):
    """Check room availability for given dates."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    
    def post(self, request):
        hotel_id, error = _scoped_pricing_inputs(request)
        if error:
            return error
        try:
            room_type_id = request.data.get('room_type_id')
            check_in = datetime.fromisoformat(request.data.get('check_in_date')).date()
            check_out = datetime.fromisoformat(request.data.get('check_out_date')).date()
            count = request.data.get('count', 1)
            
            # Validate dates
            is_valid, error_msg = AvailabilityService.validate_booking_dates(check_in, check_out)
            if not is_valid:
                return Response({'error': error_msg}, status=status.HTTP_400_BAD_REQUEST)
            
            # Get available rooms
            available_rooms = AvailabilityService.get_available_rooms(
                hotel_id, room_type_id, check_in, check_out, count
            )
            
            result = {
                'price': _stay_price(hotel_id, room_type_id, check_in, check_out, request),
                'available': available_rooms.exists(),
                'count': available_rooms.count(),
                'rooms': list(available_rooms.values('id', 'room_number', 'room_type__name'))
            }
            
            # If not available, suggest alternatives
            if not available_rooms.exists() and room_type_id:
                result['alternatives'] = AvailabilityService.suggest_alternative_rooms(
                    hotel_id, room_type_id, check_in, check_out
                )
                for option in result['alternatives'].values():
                    option['price'] = _stay_price(hotel_id, option['room_type_id'], check_in, check_out, request)
            
            return Response(result)
            
        except (ValidationError, ValueError, TypeError) as e:
            logger.error(f"Availability check error: {str(e)}")
            return Response(
                {'error': _input_error(e)},
                status=status.HTTP_400_BAD_REQUEST
            )


class AvailabilityCalendarView(APIView):
    """Get availability calendar for a date range."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    
    def get(self, request):
        try:
            hotel_id = request.query_params.get('hotel_id') or request.query_params.get('property_id')
            # Property staff only ever see their own hotel's calendar.
            if not request.user.is_superuser and request.user.assigned_property_id:
                hotel_id = request.user.assigned_property_id
            elif not hotel_id and getattr(request.user, '_acting_property_id', None):
                hotel_id = request.user._acting_property_id   # system admin working on one property
            if not hotel_id:
                return Response({'error': 'hotel_id is required'}, status=status.HTTP_400_BAD_REQUEST)
            room_type_id = request.query_params.get('room_type_id')
            today = timezone.localdate()
            start_date = parse_date(request.query_params, 'start_date', default=today)
            end_date = parse_date(request.query_params, 'end_date', default=start_date + timedelta(days=30))
            if end_date < start_date:
                return Response({'error': 'end_date must be after start_date'}, status=status.HTTP_400_BAD_REQUEST)
            
            calendar = AvailabilityService.get_availability_calendar(
                hotel_id, room_type_id, start_date, end_date
            )
            
            return Response({
                'start_date': start_date.isoformat(),
                'end_date': end_date.isoformat(),
                'calendar': calendar
            })
            
        except (ValidationError, ValueError) as e:
            logger.error(f"Availability calendar error: {str(e)}")
            return Response(
                {'error': _input_error(e)},
                status=status.HTTP_400_BAD_REQUEST
            )


class CalculatePriceView(APIView):
    """Calculate pricing for a reservation."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    
    def post(self, request):
        _, error = _scoped_pricing_inputs(request)
        if error:
            return error
        try:
            room_type_id = request.data.get('room_type_id')
            rate_plan_id = request.data.get('rate_plan_id')
            check_in = datetime.fromisoformat(request.data.get('check_in_date')).date()
            check_out = datetime.fromisoformat(request.data.get('check_out_date')).date()
            adults = request.data.get('adults', 1)
            children = request.data.get('children', 0)
            
            pricing = PricingService.calculate_room_rate(
                room_type_id, rate_plan_id, check_in, check_out, adults, children
            )
            
            if 'error' in pricing:
                return Response(pricing, status=status.HTTP_400_BAD_REQUEST)
            
            return Response(pricing)
            
        except (ValidationError, ValueError, KeyError, TypeError) as e:
            logger.error(f"Pricing calculation error: {str(e)}")
            return Response(
                {'error': _input_error(e)},
                status=status.HTTP_400_BAD_REQUEST
            )


class CompareRatesView(APIView):
    """Compare rates across all rate plans."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    
    def post(self, request):
        property_id, error = _scoped_pricing_inputs(request)
        if error:
            return error
        try:
            room_type_id = request.data.get('room_type_id')
            check_in = datetime.fromisoformat(request.data.get('check_in_date')).date()
            check_out = datetime.fromisoformat(request.data.get('check_out_date')).date()
            
            comparisons = PricingService.get_rate_comparison(
                room_type_id, check_in, check_out, property_id
            )
            
            return Response({
                'room_type_id': room_type_id,
                'check_in_date': check_in.isoformat(),
                'check_out_date': check_out.isoformat(),
                'rate_plans': comparisons
            })
            
        except (ValidationError, ValueError, KeyError, TypeError) as e:
            logger.error(f"Rate plan comparison error: {str(e)}")
            return Response(
                {'error': _input_error(e)},
                status=status.HTTP_400_BAD_REQUEST
            )


# ============= Group Booking Views =============

class GroupBookingListCreateView(generics.ListCreateAPIView):
    """List all group bookings or create a new one."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['hotel', 'status', 'check_in_date', 'check_out_date']
    search_fields = ['name', 'code', 'contact_name', 'contact_email']
    ordering_fields = ['check_in_date', 'created_at', 'rooms_blocked']
    ordering = ['-created_at']
    
    def get_queryset(self):
        queryset = with_group_details(GroupBooking.objects.all())
        if self.request.user.assigned_property:
            queryset = queryset.filter(hotel=self.request.user.assigned_property)
        return queryset
    
    def get_serializer_class(self):
        if self.request.method == 'POST':
            return GroupBookingCreateSerializer
        return GroupBookingSerializer
    
    def get_serializer_context(self):
        return {**super().get_serializer_context(), 'hotel': self.request.user.assigned_property}

    def create(self, request, *args, **kwargs):
        """The answer has the whole group, with its id, code and what it keeps."""
        prop = request.user.assigned_property

        def make():
            serializer = self.get_serializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            if prop is None and serializer.validated_data.get('hotel') is None:
                raise DRFValidationError({'hotel': ['This field is required.']})
            with transaction.atomic():
                group = serializer.save(created_by=request.user, **({'hotel': prop} if prop else {}))
            return Response(self._shown(group.pk), status=status.HTTP_201_CREATED)

        def again(pk):
            return GroupBooking.objects.filter(pk=pk, **({'hotel': prop} if prop else {})).exists() and self._shown(pk) or None

        try:
            return send_once(request, 'group', prop, make, again)
        except BookingError as e:
            return Response(e.body(), status=e.status)

    def _shown(self, pk):
        return group_data(pk)


def group_data(pk):
    return GroupBookingSerializer(with_group_details(GroupBooking.objects.all()).get(pk=pk)).data


class GroupBookingDetailView(LockedUpdateMixin, generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a group booking."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    
    def get_queryset(self):
        queryset = with_group_details(GroupBooking.objects.all())
        if self.request.user.assigned_property:
            queryset = queryset.filter(hotel=self.request.user.assigned_property)
        return queryset
    
    def get_serializer_class(self):
        if self.request.method in ['PUT', 'PATCH']:
            return GroupBookingUpdateSerializer
        return GroupBookingSerializer

    def perform_update(self, serializer):
        refuse_status_change(self.request, serializer.instance, 'confirm or cancel')
        serializer.save()

    def update(self, request, *args, **kwargs):
        try:
            super().update(request, *args, **kwargs)
        except BookingError as e:
            return Response(e.body(), status=e.status)
        return Response(group_data(self.kwargs['pk']))

    def perform_destroy(self, instance):
        if instance.reservations.exists():
            raise DRFValidationError({'error': 'This group has bookings and cannot be deleted. Cancel it instead.'})
        instance.delete()


class GroupBookingRoomPickupView(APIView):
    """
    Rooms picked up, typed by hand: only for a group that has no room types. For every
    other group they are counted from its bookings (POST reservations/bookings/ with group_id).
    """
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    
    def post(self, request, pk):
        prop = request.user.assigned_property
        gb_qs = GroupBooking.objects.filter(hotel=prop) if prop else GroupBooking.objects.all()
        group_booking = get_object_or_404(gb_qs, pk=pk)
        
        if group_booking.holds.exists() or group_booking.reservations.exists():
            return Response(
                {'error': 'The rooms picked up are counted from the bookings of this group. Make a booking from '
                          'the group instead.', 'code': 'COUNTED'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Get pickup count from request
        pickup_count = request.data.get('rooms_picked_up')
        if pickup_count is None:
            return Response(
                {'error': 'rooms_picked_up is required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            pickup_count = int(pickup_count)
        except (ValueError, TypeError):
            return Response(
                {'error': 'rooms_picked_up must be a number'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Validate pickup count
        if pickup_count < 0:
            return Response(
                {'error': 'rooms_picked_up cannot be negative'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        if pickup_count > group_booking.rooms_blocked:
            return Response(
                {'error': 'rooms_picked_up cannot exceed rooms_blocked'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Update pickup
        group_booking.rooms_picked_up = pickup_count
        group_booking.save()
        
        return Response(GroupBookingSerializer(group_booking).data)


class GroupBookingConfirmView(APIView):
    """Confirm a tentative group booking."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    
    @transaction.atomic
    def post(self, request, pk):
        prop = request.user.assigned_property
        gb_qs = GroupBooking.objects.select_for_update(no_key=True)
        if prop:
            gb_qs = gb_qs.filter(hotel=prop)
        group_booking = get_object_or_404(gb_qs, pk=pk)
        
        # Check if already confirmed
        if group_booking.status == GroupBooking.Status.CONFIRMED:
            return Response(
                {'error': 'Group booking is already confirmed'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Check if cancelled
        if group_booking.status == GroupBooking.Status.CANCELLED:
            return Response(
                {'error': 'Cannot confirm cancelled group booking'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Confirm the booking
        group_booking.status = GroupBooking.Status.CONFIRMED
        group_booking.save()
        
        return Response(GroupBookingSerializer(group_booking).data)


class GroupBookingCancelView(APIView):
    """
    Cancel a group booking: the rooms it keeps are free again. Bookings already made for
    it stay unless {"cancel_bookings": true} is sent; ``kept`` in the answer are those
    that could not be cancelled (the guest is in the house or has left).
    """
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    
    def post(self, request, pk):
        prop = request.user.assigned_property
        gb_qs = GroupBooking.objects.filter(hotel=prop) if prop else GroupBooking.objects.all()
        group_booking = get_object_or_404(gb_qs, pk=pk)
        try:
            cancelled, kept = cancel_group(
                group_booking, request.user, cancel_bookings=request.data.get('cancel_bookings') is True,
                reason=str(request.data.get('reason') or '')[:1000])
        except BookingError as e:
            return Response(e.body(), status=e.status)
        return Response({**group_data(group_booking.pk), 'cancelled': len(cancelled),
                         'kept': [r.confirmation_number for r in kept]})
