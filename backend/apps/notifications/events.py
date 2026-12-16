"""
What staff are told about: the list in the app / on the website, and their phone.

signals.py calls the functions here after something was stored. Who is told depends on
permissions, never on role names, and always on the hotel: only active people of the
hotel itself, minus whoever did it and whoever switched that kind off.

Nothing here names a guest. What goes to a phone (``push``) can be read on a locked
screen by anybody, so it says only what kind of thing happened.
"""
import logging

from apps.core.background import run_later

from .models import Notification, NotificationPreference

logger = logging.getLogger(__name__)

NOTIFY_TASK = 'apps.notifications.tasks.notify_staff'
PUSH_TASK = 'apps.notifications.tasks.send_waiting_pushes'

# kind -> (name, explanation, permissions of those who can get it, text on the phone)
KINDS = {
    'NEW_BOOKING': (
        'New booking', 'A booking was made by a colleague or came in from a booking site.',
        ('reservations.create',), 'New booking'),
    'BOOKING_CANCELLED': (
        'Booking cancelled', 'A booking was cancelled.',
        ('reservations.create',), 'A booking was cancelled'),
    'BOOKING_PROBLEM': (
        'Booking needs attention', 'A booking from a booking site does not fit: no free room, unknown room type, '
        'other currency.', ('reservations.edit',), 'A booking needs attention'),
    'TASK_ASSIGNED': (
        'Housekeeping task for you', 'A room was given to you for cleaning or another task.',
        ('housekeeping.work',), 'New housekeeping task for you'),
    'TASK_WAITING': (
        'Room waiting for cleaning', 'A housekeeping task was added that nobody has yet.',
        ('housekeeping.supervise',), 'A room is waiting for cleaning'),
    'MAINTENANCE_NEW': (
        'New maintenance request', 'A problem was reported and nobody has it yet.',
        ('maintenance.work',), 'New maintenance request'),
    'MAINTENANCE_ASSIGNED': (
        'Maintenance request for you', 'A maintenance request was given to you.',
        ('maintenance.work',), 'New maintenance request for you'),
    'MAINTENANCE_DONE': (
        'Maintenance finished', 'A problem you reported was fixed.',
        ('maintenance.report',), 'A maintenance request was finished'),
}
PUSH_MESSAGE = 'New message from your hotel'
PUSH_BODY = 'Open the app to see it.'
# The texts on the phone for people who chose Swahili (User.language)
PUSH_SW = {
    'New booking': 'Nafasi mpya imewekwa',
    'A booking was cancelled': 'Nafasi imeghairiwa',
    'A booking needs attention': 'Nafasi inahitaji kushughulikiwa',
    'New housekeeping task for you': 'Una kazi mpya ya usafi',
    'A room is waiting for cleaning': 'Chumba kinasubiri usafi',
    'New maintenance request': 'Ombi jipya la matengenezo',
    'New maintenance request for you': 'Una ombi jipya la matengenezo',
    'A maintenance request was finished': 'Ombi la matengenezo limekamilika',
    PUSH_MESSAGE: 'Ujumbe mpya kutoka hotelini kwako',
    PUSH_BODY: 'Fungua programu uone.',
}


def push_text(notification):
    """
    (title, body) for the phone, in the language of the person it goes to. Messages typed
    by a manager stay in the app too.
    """
    kind = KINDS.get(notification.kind)
    texts = (kind[3] if kind else PUSH_MESSAGE), PUSH_BODY
    if notification.user.language == 'sw':
        return tuple(PUSH_SW.get(text, text) for text in texts)
    return texts


def recipients(prop, kind, only=None, exclude=()):
    """Active people of this hotel who may get this kind and did not switch it off."""
    from api.perms import has_any, module_on
    from apps.accounts.models import User

    codes = KINDS[kind][2]
    if not module_on(prop, 'notifications'):
        return []
    users = User.objects.filter(assigned_property=prop, is_active=True, is_superuser=False).exclude(
        pk__in=[pk for pk in exclude if pk]).select_related('assigned_property', 'custom_role')
    if only is not None:
        users = users.filter(pk__in=only)
    users = [user for user in users if has_any(user, *codes)]
    muted = {row.user_id for row in NotificationPreference.objects.filter(user__in=users) if kind in row.muted}
    return [user for user in users if user.pk not in muted]


def notify(prop, kind, *, title, message, link='', key, priority='NORMAL', only=None, exclude=()):
    """Write the notifications (once per person and ``key``) and start sending them."""
    people = recipients(prop, kind, only, exclude)
    Notification.objects.bulk_create([
        Notification(user=user, property=prop, kind=kind, title=title[:255], message=message, link=link[:255],
                     priority=priority, push_status='PENDING', dedupe_key=f'{kind}:{key}'[:120])
        for user in people], ignore_conflicts=True)
    if people:
        run_later(PUSH_TASK)
    return len(people)


def tell_staff(event, *args):
    """
    From a request: work out the people and write the notifications in the worker. When
    the worker cannot be reached it is done here (database only, the phones follow later).
    """
    if not run_later(NOTIFY_TASK, event, *args):
        run_event(event, *args)


def run_event(event, *args):
    try:
        return EVENTS[event](*args)
    except Exception:
        logger.exception('Staff could not be told about %s %s', event, args)
        return 0


# ── the events ────────────────────────────────────────────────────────────────

def _stay(reservation):
    rooms = ', '.join(sorted({room.room_type.name for room in reservation.rooms.select_related('room_type')}))
    dates = f'{reservation.check_in_date:%d %b %Y} - {reservation.check_out_date:%d %b %Y}'
    return f'{dates}, {rooms}' if rooms else dates


def _reservation(pk):
    from apps.reservations.models import Reservation
    return Reservation.objects.select_related('hotel', 'channel', 'booking').filter(pk=pk).first()


def _whole_booking(reservation, kind, title, by):
    """
    The same notification (and key) whichever of the rooms it comes from. The number of rooms
    is part of the key: a room added later is told again.
    """
    booking = reservation.booking
    rooms = list(booking.reservations.order_by('pk'))
    key = f'booking {booking.pk} {len(rooms)}'
    if kind == 'NEW_BOOKING':
        rooms = [r for r in rooms if r.status != 'CANCELLED'] or rooms
    dates = f'{min(r.check_in_date for r in rooms):%d %b %Y} - {max(r.check_out_date for r in rooms):%d %b %Y}'
    return notify(reservation.hotel, kind, title=title, message=f'Booking {booking.code}: {dates}, {len(rooms)} rooms.',
                  link=f'/reservations/bookings/{booking.pk}', key=key, exclude=[by])


def new_booking(pk):
    reservation = _reservation(pk)
    if reservation is None:
        return 0
    if reservation.booking:   # its rooms tell this one after the other: one notification
        return _whole_booking(reservation, 'NEW_BOOKING', 'New booking', reservation.created_by_id)
    source = f' from {reservation.channel.name}' if reservation.channel else ''
    return notify(
        reservation.hotel, 'NEW_BOOKING', title=f'New booking{source}',
        message=f'{reservation.confirmation_number}: {_stay(reservation)}.',
        link=f'/reservations/{pk}', key=pk, exclude=[reservation.created_by_id])


def booking_cancelled(pk):
    reservation = _reservation(pk)
    if reservation is None:
        return 0
    if reservation.booking and not reservation.booking.reservations.exclude(status='CANCELLED').exists():
        return _whole_booking(reservation, 'BOOKING_CANCELLED', 'Booking cancelled', reservation.cancelled_by_id)
    return notify(
        reservation.hotel, 'BOOKING_CANCELLED', title='Booking cancelled',
        message=f'{reservation.confirmation_number}: {_stay(reservation)}.',
        link=f'/reservations/{pk}', key=pk, exclude=[reservation.cancelled_by_id])


def booking_problem(property_id, message, link, key):
    from apps.properties.models import Property
    return notify(
        Property.objects.get(pk=property_id), 'BOOKING_PROBLEM', title='Booking needs attention',
        message=message, link=link, key=key, priority='HIGH')


def task_changed(pk, assignee_id):
    """A housekeeping task was added or given to somebody."""
    from apps.housekeeping.models import HousekeepingTask
    task = HousekeepingTask.objects.select_related('room__hotel').filter(pk=pk).first()
    if task is None or task.status != task.Status.PENDING or task.assigned_to_id != assignee_id:
        return 0   # changed again meanwhile: that change has its own notification
    what = dict(title=f'Room {task.room.room_number}: {task.get_task_type_display()}',
                message=f'{task.get_task_type_display()}, {task.scheduled_date:%d %b %Y}.',
                link=f'/housekeeping/{pk}',
                priority=task.priority if task.priority in ('HIGH', 'URGENT') else 'NORMAL')
    if assignee_id is None:
        return notify(task.room.hotel, 'TASK_WAITING', key=pk, exclude=[task.created_by_id], **what)
    exclude = [task.created_by_id] if task.created_by_id == assignee_id else []
    return notify(task.room.hotel, 'TASK_ASSIGNED', key=f'{pk}:{assignee_id}:{_stamp(task.updated_at)}',
                  only=[assignee_id], exclude=exclude, **what)


def tasks_given(pks, assignee_id, actor_id):
    """Many tasks given to one person at once: told once, not once per room."""
    from apps.housekeeping.models import HousekeepingTask
    tasks = list(HousekeepingTask.objects.filter(
        pk__in=pks, assigned_to_id=assignee_id).select_related('room__hotel').order_by('room__room_number'))
    if not tasks:
        return 0
    if len(tasks) == 1:
        return task_changed(tasks[0].pk, assignee_id)
    return notify(
        tasks[0].room.hotel, 'TASK_ASSIGNED', title=f'{len(tasks)} housekeeping tasks for you',
        message=f"Rooms {', '.join(task.room.room_number for task in tasks)}, {tasks[0].scheduled_date:%d %b %Y}.",
        link='/housekeeping', key=f'{min(pks)}-{max(pks)}:{assignee_id}', only=[assignee_id], exclude=[actor_id])


def requests_given(pks, assignee_id, actor_id):
    from apps.maintenance.models import MaintenanceRequest
    requests = list(MaintenanceRequest.objects.filter(
        pk__in=pks, assigned_to_id=assignee_id).select_related('property').order_by('pk'))
    if not requests:
        return 0
    if len(requests) == 1:
        return maintenance_changed(requests[0].pk, assignee_id, actor_id)
    return notify(
        requests[0].property, 'MAINTENANCE_ASSIGNED', title=f'{len(requests)} maintenance requests for you',
        message=', '.join(request.request_number for request in requests) + '.', link='/maintenance',
        key=f'{min(pks)}-{max(pks)}:{assignee_id}:{_stamp(requests[0].updated_at)}',
        only=[assignee_id], exclude=[actor_id])


def maintenance_changed(pk, assignee_id, actor_id=None):
    """A maintenance request was reported or given to somebody."""
    from apps.maintenance.models import MaintenanceRequest
    request = MaintenanceRequest.objects.select_related('property', 'room').filter(pk=pk).first()
    if request is None or request.status not in ('PENDING', 'ASSIGNED') or request.assigned_to_id != assignee_id:
        return 0
    place = f'Room {request.room.room_number}' if request.room else (request.location or 'Hotel')
    what = dict(title=f'{place}: {request.get_request_type_display()}',
                message=f'{request.request_number}: {request.title}', link=f'/maintenance/{pk}',
                priority={'EMERGENCY': 'URGENT', 'HIGH': 'HIGH'}.get(request.priority, 'NORMAL'))
    if assignee_id is None:
        return notify(request.property, 'MAINTENANCE_NEW', key=pk, exclude=[request.reported_by_id], **what)
    return notify(request.property, 'MAINTENANCE_ASSIGNED', key=f'{pk}:{assignee_id}:{_stamp(request.updated_at)}',
                  only=[assignee_id], exclude=[actor_id], **what)


def maintenance_done(pk):
    from apps.maintenance.models import MaintenanceRequest
    request = MaintenanceRequest.objects.select_related('property').filter(pk=pk).first()
    if request is None or request.status != 'COMPLETED' or not request.reported_by_id:
        return 0
    return notify(request.property, 'MAINTENANCE_DONE', title='Maintenance finished',
                  message=f'{request.request_number}: {request.title}', link=f'/maintenance/{pk}',
                  key=f'{pk}:{_stamp(request.completed_at)}', only=[request.reported_by_id],
                  exclude=[request.assigned_to_id])


def _stamp(moment):
    return int(moment.timestamp()) if moment else 0


EVENTS = {f.__name__: f for f in (
    new_booking, booking_cancelled, booking_problem, task_changed, tasks_given, maintenance_changed,
    requests_given, maintenance_done)}
