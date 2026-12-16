"""
Room Availability Service
Handles availability checking, booking conflicts, and room allocation
"""

from django.utils import timezone
from datetime import timedelta
from django.db.models import Q
from apps.rooms.models import Room
from apps.reservations.models import Reservation


class AvailabilityService:
    """Service for checking room availability and managing bookings."""
    
    @staticmethod
    def check_availability(room_id, check_in_date, check_out_date, exclude_reservation_id=None):
        """
        Check if a room is available for given dates.
        
        Args:
            room_id: ID of the room to check
            check_in_date: Check-in date
            check_out_date: Check-out date
            exclude_reservation_id: Optional reservation ID to exclude (for updates)
            
        Returns:
            bool: True if available, False otherwise
        """
        from apps.reservations.models import ReservationRoom
        
        # Build query for conflicting reservation rooms
        query = Q(
            room_id=room_id,
            reservation__status__in=['CONFIRMED', 'CHECKED_IN']
        )
        
        # Check for date overlap
        date_overlap = Q(
            reservation__check_in_date__lt=check_out_date,
            reservation__check_out_date__gt=check_in_date
        )
        
        query &= date_overlap
        
        # Exclude specific reservation (for updates)
        if exclude_reservation_id:
            query &= ~Q(reservation_id=exclude_reservation_id)
        
        # Check if any conflicting reservation rooms exist
        conflicts = ReservationRoom.objects.filter(query).exists()
        
        return not conflicts
    
    # Reservation statuses that hold inventory. PENDING counts: a booking taken
    # but not yet confirmed must not be sold to someone else.
    INVENTORY_STATUSES = ['PENDING', 'CONFIRMED', 'CHECKED_IN']
    # Rooms in these housekeeping states cannot be sold.
    UNSELLABLE_ROOM_STATUSES = ['OOO', 'OOS']

    @staticmethod
    def sellable_rooms(hotel_id, room_type_id=None):
        """Active rooms that can be sold (not out of order / out of service)."""
        rooms = Room.objects.filter(hotel_id=hotel_id, is_active=True).exclude(
            status__in=AvailabilityService.UNSELLABLE_ROOM_STATUSES
        )
        if room_type_id:
            rooms = rooms.filter(room_type_id=room_type_id)
        return rooms

    @staticmethod
    def room_type_free_count(hotel_id, room_type_id, check_in_date, check_out_date,
                             exclude_reservation_id=None):
        """
        Number of rooms of a type still free for EVERY night of the stay.

        Counts bookings at room-type level, so reservations that have no room
        number assigned yet (all API/OTA bookings until check-in) still use up
        inventory. Result = sellable rooms - busiest night's bookings.
        """
        from apps.reservations.models import ReservationRoom

        total = AvailabilityService.sellable_rooms(hotel_id, room_type_id).count()
        if total == 0:
            return 0

        bookings = ReservationRoom.objects.filter(
            room_type_id=room_type_id,
            reservation__hotel_id=hotel_id,
            reservation__status__in=AvailabilityService.INVENTORY_STATUSES,
            reservation__check_in_date__lt=check_out_date,
            reservation__check_out_date__gt=check_in_date,
        )
        if exclude_reservation_id:
            bookings = bookings.exclude(reservation_id=exclude_reservation_id)
        stays = list(bookings.values_list(
            'reservation__check_in_date', 'reservation__check_out_date'
        ))

        peak = 0
        night = check_in_date
        while night < check_out_date:
            booked = sum(1 for ci, co in stays if ci <= night < co)
            peak = max(peak, booked)
            night += timedelta(days=1)

        return max(total - peak, 0)

    @staticmethod
    def get_available_rooms(hotel_id, room_type_id, check_in_date, check_out_date, count=1):
        """
        Get list of available rooms for given criteria.

        Rooms are not filtered by today's housekeeping state (a room that is
        dirty or occupied today can still be sold for future dates). When a
        room type is given, the list is capped by the room-type inventory so it
        agrees with what ReservationCreateView will accept.
        """
        from apps.reservations.models import ReservationRoom

        rooms = AvailabilityService.sellable_rooms(hotel_id, room_type_id)

        # Rooms already assigned to an overlapping booking
        booked_room_ids = set(
            ReservationRoom.objects.filter(
                room__in=rooms,
                reservation__status__in=AvailabilityService.INVENTORY_STATUSES,
                reservation__check_in_date__lt=check_out_date,
                reservation__check_out_date__gt=check_in_date,
            ).values_list('room_id', flat=True)
        )
        available = rooms.exclude(id__in=booked_room_ids).order_by('room_number')

        limit = int(count) if count else None
        if room_type_id:
            free = AvailabilityService.room_type_free_count(
                hotel_id, room_type_id, check_in_date, check_out_date
            )
            if free == 0:
                return available.none()
            limit = min(limit, free) if limit else free
        if limit:
            available = available[:limit]
        return available
    
    @staticmethod
    def get_availability_calendar(hotel_id, room_type_id, start_date, end_date):
        """
        Get availability calendar for a date range.
        
        Args:
            hotel_id: Hotel/Property ID
            room_type_id: Room type ID (optional)
            start_date: Start date
            end_date: End date
            
        Returns:
            dict: Availability data by date
        """
        # Get all rooms
        rooms = Room.objects.filter(
            hotel_id=hotel_id,
            is_active=True
        )
        
        if room_type_id:
            rooms = rooms.filter(room_type_id=room_type_id)
        
        total_rooms = rooms.count()
        
        # Get all reservation rooms in date range
        from apps.reservations.models import ReservationRoom
        
        reservation_rooms = ReservationRoom.objects.filter(
            room__in=rooms,
            reservation__status__in=['CONFIRMED', 'CHECKED_IN'],
            reservation__check_in_date__lt=end_date,
            reservation__check_out_date__gt=start_date
        ).values('room_id', 'reservation__check_in_date', 'reservation__check_out_date')

        # Evaluate once — avoids N queries (one per day) inside the loop below
        reservation_rooms_list = list(reservation_rooms)

        # Build calendar
        calendar = {}
        current_date = start_date

        while current_date < end_date:
            next_date = current_date + timedelta(days=1)

            # Count occupied rooms for this date using Python-level filtering
            occupied_room_ids = set(
                rr['room_id'] for rr in reservation_rooms_list
                if rr['reservation__check_in_date'] < next_date
                and rr['reservation__check_out_date'] > current_date
            )
            occupied = len(occupied_room_ids)
            
            available = total_rooms - occupied
            occupancy_rate = (occupied / total_rooms * 100) if total_rooms > 0 else 0
            
            calendar[current_date.isoformat()] = {
                'date': current_date.isoformat(),
                'total_rooms': total_rooms,
                'occupied': occupied,
                'available': available,
                'occupancy_rate': round(occupancy_rate, 2)
            }
            
            current_date = next_date
        
        return calendar
    
    @staticmethod
    def validate_booking_dates(check_in_date, check_out_date):
        """
        Validate booking dates.
        
        Args:
            check_in_date: Check-in date
            check_out_date: Check-out date
            
        Returns:
            tuple: (is_valid, error_message)
        """
        today = timezone.localdate()
        
        # Check-in must be in the future (or today for same-day bookings)
        if check_in_date < today:
            return False, "Check-in date cannot be in the past"
        
        # Check-out must be after check-in
        if check_out_date <= check_in_date:
            return False, "Check-out date must be after check-in date"
        
        # Maximum stay validation (optional, configure as needed)
        max_stay_days = 365
        nights = (check_out_date - check_in_date).days
        if nights > max_stay_days:
            return False, f"Maximum stay is {max_stay_days} nights"
        
        return True, None
    
    @staticmethod
    def get_overlapping_reservations(room_id, check_in_date, check_out_date):
        """
        Get all reservations that overlap with given dates.
        
        Args:
            room_id: Room ID
            check_in_date: Check-in date
            check_out_date: Check-out date
            
        Returns:
            QuerySet: Overlapping reservations
        """
        from apps.reservations.models import ReservationRoom
        
        reservation_rooms = ReservationRoom.objects.filter(
            room_id=room_id,
            reservation__status__in=['CONFIRMED', 'CHECKED_IN'],
            reservation__check_in_date__lt=check_out_date,
            reservation__check_out_date__gt=check_in_date
        ).select_related('reservation__guest', 'room')
        
        return Reservation.objects.filter(
            id__in=reservation_rooms.values_list('reservation_id', flat=True)
        ).select_related('guest')
    
    @staticmethod
    def suggest_alternative_rooms(hotel_id, room_type_id, check_in_date, check_out_date):
        """
        Suggest alternative rooms if requested room is not available.
        
        Args:
            hotel_id: Hotel/Property ID
            room_type_id: Requested room type ID
            check_in_date: Check-in date
            check_out_date: Check-out date
            
        Returns:
            dict: Suggested rooms by room type
        """
        from apps.rooms.models import RoomType
        
        suggestions = {}
        
        # Get all room types for the property
        room_types = RoomType.objects.filter(
            hotel_id=hotel_id,
            is_active=True
        ).exclude(id=room_type_id)
        
        for room_type in room_types:
            available = AvailabilityService.get_available_rooms(
                hotel_id, room_type.id, check_in_date, check_out_date, count=3
            )
            
            if available.exists():
                suggestions[room_type.name] = {
                    'room_type_id': room_type.id,
                    'room_type_name': room_type.name,
                    'base_rate': str(room_type.base_rate),
                    'available_count': available.count(),
                    'rooms': list(available.values('id', 'room_number'))
                }
        
        return suggestions


def mark_no_shows(hotel, day, user=None):
    """
    The no-show step of both night audits. Arrivals due on or before ``day`` that never
    checked in, unconfirmed (PENDING) bookings too, become no-shows as long as their stay
    is not over: they would otherwise keep holding a room. A manager can put a late
    arrival back (POST /reservations/<id>/reinstate/). Returns how many there were.

    A hotel that set ``no_show_percent`` charges that share of the room price, on the
    bill of those bookings that have one (nobody else has anywhere to put it).
    """
    from api.perms import module_on
    from apps.billing.models import Folio
    from apps.billing.services import post_no_show

    charging = hotel.no_show_percent > 0 and module_on(hotel, 'billing')
    count = 0
    # locked: somebody may be checking a late guest in right now
    for reservation in Reservation.objects.select_for_update(no_key=True).filter(
            hotel=hotel, check_in_date__lte=day, check_out_date__gt=day,
            status__in=[Reservation.Status.PENDING, Reservation.Status.CONFIRMED]).order_by('pk'):
        reservation.status = Reservation.Status.NO_SHOW
        reservation.save(update_fields=['status', 'updated_at'])
        count += 1
        if charging:
            folio = Folio.objects.select_for_update(no_key=True).filter(reservation=reservation).first()
            if folio is not None and folio.status == Folio.Status.OPEN:
                post_no_show(folio, reservation, hotel.no_show_percent, day, posted_by=user)
    return count
