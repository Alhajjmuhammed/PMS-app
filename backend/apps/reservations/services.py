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
                             exclude_reservation_id=None, for_group_id=None):
        """
        Number of rooms of a type still free for EVERY night of the stay. Rooms kept for a
        group are not free, except for the group itself (see ``nights``).

        Counts bookings at room-type level, so reservations that have no room
        number assigned yet (all API/OTA bookings until check-in) still use up
        inventory. Result = sellable rooms - rooms taken in the busiest night.
        """
        total = AvailabilityService.sellable_rooms(hotel_id, room_type_id).count()
        if total == 0:
            return 0
        nights = AvailabilityService.nights(
            hotel_id, check_in_date, check_out_date, [int(room_type_id)], exclude_reservation_id, for_group_id)
        taken = nights.get(int(room_type_id), {}).values()
        return max(total - max((sum(night) for night in taken), default=0), 0)

    # Bookings of a group that used up one of its rooms: not given back to the group
    # when the guest did not come or has left.
    GROUP_USED_STATUSES = INVENTORY_STATUSES + ['CHECKED_OUT', 'NO_SHOW']

    @staticmethod
    def nights(hotel_id, start, end, room_type_ids=None, exclude_reservation_id=None, for_group_id=None):
        """
        {room type id: {night: (booked, held)}} for every night from start up to, not
        including, end. This is the one place that says how many rooms are taken:

          booked  rooms of bookings that hold a room (INVENTORY_STATUSES)
          held    rooms kept for groups that the groups did not book yet. A group keeps
                  rooms from the day it is entered until its cut-off date (the hotel's own
                  date, that day included), unless it is cancelled. Nothing has to run to
                  set them free.

        ``for_group_id``: the rooms kept for this group are not counted as held, because it
        is the group itself that books them. The same for the group of the booking
        ``exclude_reservation_id`` (whose own rooms are left out).
        Room types without any booking or group may be missing.
        """
        from apps.core.business_date import property_today
        from apps.reservations.models import GroupRoomHold, ReservationRoom

        # Bookings first, all in one query: a cancellation takes no lock, and one that comes
        # in between two queries could make a room look free that went back to its group.
        lines = ReservationRoom.objects.filter(
            Q(reservation__status__in=AvailabilityService.INVENTORY_STATUSES)
            | Q(reservation__status__in=AvailabilityService.GROUP_USED_STATUSES, reservation__group__isnull=False),
            reservation__hotel_id=hotel_id,
            reservation__check_in_date__lt=end, reservation__check_out_date__gt=start)
        holds = GroupRoomHold.objects.filter(
            group__hotel_id=hotel_id, rooms__gt=0, group__check_in_date__lt=end, group__check_out_date__gt=start,
        ).exclude(group__status='CANCELLED').select_related('group__hotel')
        if room_type_ids is not None:
            lines = lines.filter(Q(room_type_id__in=room_type_ids) | Q(group_type_id__in=room_type_ids))
            holds = holds.filter(room_type_id__in=room_type_ids)
        if exclude_reservation_id:
            lines = lines.exclude(reservation_id=exclude_reservation_id)
        lines = list(lines.values_list(
            'room_type_id', 'group_type_id', 'reservation__group_id', 'reservation__status',
            'reservation__check_in_date', 'reservation__check_out_date'))

        result = {}

        def add(room_type_id, first, last, booked=0, held=0):
            days = result.setdefault(room_type_id, {})
            day = max(first, start)
            while day < min(last, end):
                was = days.get(day, (0, 0))
                days[day] = (was[0] + booked, was[1] + held)
                day += timedelta(days=1)

        used = {}   # (group, room type) -> [(arrival, departure)]
        for room_type_id, group_type_id, group_id, status, first, last in lines:
            if status in AvailabilityService.INVENTORY_STATUSES and (
                    room_type_ids is None or room_type_id in room_type_ids):
                add(room_type_id, first, last, booked=1)
            if group_id:
                used.setdefault((group_id, group_type_id or room_type_id), []).append((first, last))

        holds = list(holds)
        if holds and for_group_id is None and exclude_reservation_id:
            for_group_id = Reservation.objects.filter(pk=exclude_reservation_id).values_list('group_id', flat=True).first()
        today = property_today(holds[0].group.hotel) if holds else None
        for hold in holds:
            group = hold.group
            if group.pk == for_group_id or (group.cutoff_date and group.cutoff_date < today):
                continue
            stays = used.get((group.pk, hold.room_type_id), ())
            day = max(group.check_in_date, start)
            while day < min(group.check_out_date, end):
                left = hold.rooms - sum(1 for first, last in stays if first <= day < last)
                if left > 0:
                    add(hold.room_type_id, day, day + timedelta(days=1), held=left)
                day += timedelta(days=1)
        return result

    @staticmethod
    def no_rooms_text(hotel_id, room_type, start, end, exclude_reservation_id=None):
        """Why a booking is refused: full, or the last rooms are kept for a group."""
        total = AvailabilityService.sellable_rooms(hotel_id, room_type.pk).count()
        nights = AvailabilityService.nights(hotel_id, start, end, [room_type.pk], exclude_reservation_id)
        kept = any(held and booked < total <= booked + held for booked, held in nights.get(room_type.pk, {}).values())
        dates = f'{start.isoformat()} to {end.isoformat()}'
        return (f'The last {room_type.name} rooms for {dates} are kept for a group.' if kept
                else f'No {room_type.name} rooms available for {dates}.')

    @staticmethod
    def night_totals(hotel_id, start, end, room_type_id=None):
        """{night: (booked, held)} for every night, of one room type or the whole hotel."""
        result, day = {}, start
        while day < end:
            result[day] = (0, 0)
            day += timedelta(days=1)
        for days in AvailabilityService.nights(
                hotel_id, start, end, [int(room_type_id)] if room_type_id else None).values():
            for day, (booked, held) in days.items():
                result[day] = (result[day][0] + booked, result[day][1] + held)
        return result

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

        # Per type not more rooms than can still be sold: bookings without a room number and
        # rooms kept for a group are not in the list above.
        limit = int(count) if count else None
        left, keep = {}, []
        for room in available:
            if room.room_type_id not in left:
                left[room.room_type_id] = AvailabilityService.room_type_free_count(
                    hotel_id, room.room_type_id, check_in_date, check_out_date)
            if left[room.room_type_id] > 0:
                left[room.room_type_id] -= 1
                keep.append(room.pk)
            if limit and len(keep) >= limit:
                break
        return rooms.filter(pk__in=keep).order_by('room_number')
    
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
        # The same rule as room_type_free_count: a booking without a room number yet
        # (every one until check-in) holds a room too.
        total_rooms = AvailabilityService.sellable_rooms(hotel_id, room_type_id).count()
        taken = AvailabilityService.night_totals(hotel_id, start_date, end_date, room_type_id)

        # Build calendar
        calendar = {}
        current_date = start_date

        while current_date < end_date:
            next_date = current_date + timedelta(days=1)

            occupied, held = taken[current_date]
            available = max(total_rooms - occupied - held, 0)
            occupancy_rate = (occupied / total_rooms * 100) if total_rooms > 0 else 0
            
            calendar[current_date.isoformat()] = {
                'date': current_date.isoformat(),
                'total_rooms': total_rooms,
                'occupied': occupied,
                'held_for_groups': held,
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
