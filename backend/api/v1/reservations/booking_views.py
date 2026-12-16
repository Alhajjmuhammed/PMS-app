"""Bookings of several rooms, and rooms booked from a group (apps/reservations/bookings.py)."""
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from api.idempotency import send_once
from api.params import MAX_AMOUNT
from api.perms import HasPerm
from apps.rates.models import RatePlan
from apps.reservations.bookings import BookingError, add_rooms, book_rooms, cancel_booking, confirm_booking
from apps.reservations.models import Booking, GroupBooking, Reservation
from apps.reservations.services import AvailabilityService

from .serializers import (
    AddRoomsSerializer, BookingCreateSerializer, ReservationSerializer, booking_data, with_reservation_details,
)
from .views import guest_of_booking


def mine(request, queryset):
    prop = request.user.assigned_property
    return queryset.filter(hotel=prop) if prop else queryset


def rooms_wanted(rooms, hotel, nights):
    """The validated rooms as book_rooms wants them."""
    wanted = []
    for room in rooms:
        rate, plan = room.get('room_rate'), None
        if rate is not None and rate * nights > MAX_AMOUNT:
            raise ValidationError({'error': 'This amount is too large.'})
        if room.get('rate_plan_id'):
            plan = RatePlan.objects.filter(pk=room['rate_plan_id'], property=hotel, is_active=True).first()
            if plan is None and rate is None:
                raise BookingError('Rate plan not found', 'NO_RATE_PLAN')
        wanted.append({**room, 'rate': rate, 'rate_plan': plan})
    return wanted


def answer(request, first_id, **extra):
    """The rooms booked with reservation ``first_id``; its id is remembered by send_once."""
    first = Reservation.objects.select_related('booking__hotel').get(pk=first_id)
    rooms = Reservation.objects.filter(booking=first.booking) if first.booking_id else Reservation.objects.filter(pk=first_id)
    return {
        'id': first_id,
        'booking': booking_data(first.booking, request.user) if first.booking_id else None,
        'reservations': ReservationSerializer(with_reservation_details(rooms).order_by('pk'), many=True).data,
        **extra,
    }


class RefusingView(APIView):
    permission_classes = [IsAuthenticated, HasPerm]

    def handle_exception(self, exc):
        if isinstance(exc, BookingError):
            return Response(exc.body(), status=exc.status)
        return super().handle_exception(exc)

    def booking(self, pk):
        return get_object_or_404(mine(self.request, Booking.objects.select_related('hotel', 'guest', 'created_by')), pk=pk)

    def send_once(self, kind, make):
        prop = self.request.user.assigned_property

        def again(pk):
            found = mine(self.request, Reservation.objects.filter(pk=pk)).exists()
            return answer(self.request, pk) if found else None
        return send_once(self.request, kind, prop, make, again)


class BookingCreateView(RefusingView):
    """
    Book one or more rooms in one go: all or none.

    {guest and dates as for one room, "rooms": [{"room_type_id", "adults", "children",
    "guest_name", "room_rate", "rate_plan_id"}], "group_id": optional}

    ``guest_name``: who sleeps in that room when it is not the person who books.
    ``group_id``: the rooms are taken from those kept for the group.
    """

    def post(self, request):
        return self.send_once('rooms', lambda: self._create(request))

    def _create(self, request):
        serializer = BookingCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        prop = request.user.assigned_property
        group = None
        if data.get('group_id'):
            group = get_object_or_404(
                mine(request, GroupBooking.objects.select_for_update(no_key=True)), pk=data['group_id'])
        hotel = prop or (group.hotel if group else self._hotel(data))
        if group is not None and group.hotel_id != hotel.pk:
            raise BookingError('Group not found.', 'NOT_FOUND', 404)
        check_in, check_out = data['check_in_date'], data['check_out_date']
        made = book_rooms(
            hotel, request.user, booker=guest_of_booking(data, hotel, prop or hotel),
            rooms=rooms_wanted(data['rooms'], hotel, (check_out - check_in).days),
            check_in=check_in, check_out=check_out, source=data.get('source', Reservation.Source.DIRECT),
            special_requests=data.get('special_requests', ''), group=group)
        return Response(answer(request, made[0].pk), status=status.HTTP_201_CREATED)

    @staticmethod
    def _hotel(data):
        """The system admin without a chosen hotel: the hotel of the room types."""
        from apps.rooms.models import RoomType
        return get_object_or_404(RoomType.objects.select_related('hotel'), pk=data['rooms'][0]['room_type_id']).hotel


class BookingDetailView(RefusingView):
    """A booking of several rooms: its rooms, what can be done with them, bills and totals."""

    def get(self, request, pk):
        return Response(booking_data(self.booking(pk), request.user))


class BookingConfirmView(RefusingView):
    """Confirm every room that is not confirmed yet."""

    def post(self, request, pk):
        booking = self.booking(pk)
        done = confirm_booking(booking, request.user)
        return Response({**booking_data(booking, request.user), 'confirmed': [r.pk for r in done]})


class BookingCancelView(RefusingView):
    """Cancel every room that can still be cancelled; ``kept`` are the others."""

    def post(self, request, pk):
        booking = self.booking(pk)
        done, kept = cancel_booking(booking, request.user, str(request.data.get('reason') or '')[:1000])
        return Response({**booking_data(booking, request.user), 'cancelled': [r.pk for r in done],
                         'kept': [{'id': r.pk, 'status': r.status} for r in kept]})


class MoreRoomsView(RefusingView):
    """Book more rooms with a reservation: {"rooms": [...]}, on the same dates."""

    def reservation(self, pk):
        return get_object_or_404(mine(self.request, Reservation.objects.select_related('hotel', 'booking')), pk=pk)

    def post(self, request, pk):
        def make():
            reservation = self.reservation(pk)
            serializer = AddRoomsSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            wanted = rooms_wanted(serializer.validated_data['rooms'], reservation.hotel, reservation.nights)
            _booking, made = add_rooms(reservation, request.user, rooms=wanted)
            return Response(answer(request, made[0].pk, added=[r.pk for r in made]), status=status.HTTP_201_CREATED)
        self.reservation(pk)
        return self.send_once('more_rooms', make)


class BookingRoomsView(MoreRoomsView):
    """The same for a booking: with its first room that is still on."""

    def reservation(self, pk):
        booking = self.booking(pk)
        rooms = booking.reservations.select_related('hotel', 'booking').order_by('pk')
        found = rooms.filter(status__in=AvailabilityService.INVENTORY_STATUSES).first() or rooms.first()
        if found is None:
            raise BookingError('This booking is over or cancelled. Make a new booking instead.', 'BOOKING_OVER')
        return found
