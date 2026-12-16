"""
Groups that keep rooms: so many of each room type on the group's dates, until the cut-off
date. How many are still kept on a night is worked out by AvailabilityService.nights; here
is what may be entered.
"""
from collections import Counter

from django.db import transaction

from apps.core.business_date import property_today

from .bookings import BookingError, cancel_rooms, lock_room_types, lock_rooms_of
from .models import GroupBooking, GroupRoomHold
from .services import AvailabilityService

Status = GroupBooking.Status


def hold_state(group, holds, today=None):
    """
    NO_ROOMS   no room types chosen: the group keeps nothing (all groups made before this existed)
    HOLDING    rooms are kept (until the cut-off date)
    RELEASED   the cut-off date has passed
    OVER       the group's dates are over
    CANCELLED
    """
    today = today or property_today(group.hotel)
    if group.status == Status.CANCELLED:
        return 'CANCELLED'
    if not any(hold.rooms for hold in holds):
        return 'NO_ROOMS'
    if group.check_out_date <= today:
        return 'OVER'
    if group.cutoff_date and group.cutoff_date < today:
        return 'RELEASED'
    return 'HOLDING'


def picked_up(group):
    """Counter {room type id: rooms booked by the group}; uses prefetched reservations."""
    return Counter(
        line.group_type_id or line.room_type_id for reservation in group.reservations.all()
        if reservation.status in AvailabilityService.GROUP_USED_STATUSES for line in reservation.rooms.all())


def _kept(group):
    """{room type id: {night: rooms kept now}}"""
    # read again: ``group`` may carry the list from before a change (prefetched)
    mine = set(GroupRoomHold.objects.filter(group=group).values_list('room_type_id', flat=True))
    args = group.hotel_id, group.check_in_date, group.check_out_date, mine
    everything, others = AvailabilityService.nights(*args), AvailabilityService.nights(*args, for_group_id=group.pk)
    return {rt: {day: held - others.get(rt, {}).get(day, (0, 0))[1] for day, (_booked, held) in days.items()}
            for rt, days in everything.items()}


def rooms_left(group):
    """{room type id: rooms still kept, in the night that has most}"""
    return {rt: max(days.values(), default=0) for rt, days in _kept(group).items()}


@transaction.atomic
def save_group(group, counts=None):
    """
    Store a group (locked by the caller when it exists) and, with ``counts``
    {room type id: rooms}, what it keeps. More rooms than are free cannot be kept: raises
    BookingError (409) and nothing is stored. Keeping fewer is always possible.
    """
    before = {}
    if group.pk:
        before = _kept(GroupBooking.objects.select_related('hotel').get(pk=group.pk))
        types = set(group.holds.values_list('room_type_id', flat=True))
    else:
        types = set()
    types |= set(counts or ())
    room_types = lock_room_types(group.hotel, types)
    if types - set(room_types):
        raise BookingError('Room type not found.', 'NOT_FOUND', 404)
    if counts is not None:
        group.rooms_blocked = sum(counts.values())
    group.save()
    if counts is not None:
        group.holds.exclude(room_type_id__in=[rt for rt, n in counts.items() if n]).delete()
        for room_type_id, rooms in counts.items():
            if rooms:
                GroupRoomHold.objects.update_or_create(
                    group=group, room_type_id=room_type_id, defaults={'rooms': rooms})

    holds = list(GroupRoomHold.objects.filter(group=group, rooms__gt=0))
    if holds and group.status == Status.TENTATIVE and not group.cutoff_date:
        raise BookingError('Enter the date until which the rooms are kept. A group that is not confirmed cannot '
                           'keep rooms without an end.', 'CUTOFF_REQUIRED', field='cutoff_date')

    after = _kept(group)
    args = group.hotel_id, group.check_in_date, group.check_out_date, set(room_types)
    taken = AvailabilityService.nights(*args, for_group_id=group.pk)   # without this group's own
    for hold in holds:
        rt = hold.room_type_id
        total = AvailabilityService.sellable_rooms(group.hotel_id, rt).count()
        short, possible = False, hold.rooms
        for day, kept in after.get(rt, {}).items():
            free = max(total - sum(taken.get(rt, {}).get(day, (0, 0))), 0)
            if kept > max(free, before.get(rt, {}).get(day, 0)):
                short = True
            possible = min(possible, hold.rooms - kept + free)
        if short:
            name = room_types[rt].name
            raise BookingError(
                f'{hold.rooms} {name} rooms cannot be kept from {group.check_in_date.isoformat()} to '
                f'{group.check_out_date.isoformat()}: at most {possible} are possible.',
                'NO_AVAILABILITY', 409, available=possible, room_type=rt, room_type_name=name)
    return group


@transaction.atomic
def cancel_group(group, user, cancel_bookings=False, reason=''):
    """
    The rooms kept are free again. Bookings already made stay, unless ``cancel_bookings``.
    Returns (cancelled, kept) reservations.
    """
    group = GroupBooking.objects.select_for_update(no_key=True).get(pk=group.pk)
    if group.status == Status.CANCELLED:
        raise BookingError('Group booking is already cancelled', 'ALREADY_CANCELLED')
    group.status = Status.CANCELLED
    group.save()
    if not cancel_bookings:
        return [], []
    return cancel_rooms(lock_rooms_of(group=group), user, reason)
