"""
Notices what happened to bookings, housekeeping tasks and maintenance requests, whoever
changed them (a page, the app, a booking site), and starts the emails and notifications
once the change is stored. Nothing here may fail the change itself.

QuerySet.update() and bulk_create() do not come by here. Set ``_told_together = True`` on
a task or request that is announced with others (see events.tasks_given).
"""
import threading
from contextlib import contextmanager
from functools import partial

from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from apps.core.background import after_commit
from apps.housekeeping.models import HousekeepingTask
from apps.maintenance.models import MaintenanceRequest
from apps.reservations.models import Reservation, ReservationRoom

from . import guest_email
from .events import tell_staff
from .models import EmailLog

Kind = EmailLog.Kind
_state = threading.local()


@contextmanager
def quiet():
    """Save without telling anybody (demo data, imports)."""
    before = getattr(_state, 'quiet', False)
    _state.quiet = True
    try:
        yield
    finally:
        _state.quiet = before


def _remember(instance, update_fields, *names):
    """Keep the stored values of these fields, to compare after saving."""
    instance._stored = None
    if instance.pk and (update_fields is None or set(names) & set(update_fields)):
        instance._stored = type(instance).objects.filter(pk=instance.pk).values(*names).first()


def _email(reservation_id, kind):
    if not getattr(_state, 'quiet', False):
        after_commit(partial(guest_email.booking_event, reservation_id, kind))


def _tell(event, *args):
    if not getattr(_state, 'quiet', False):
        after_commit(partial(tell_staff, event, *args))


@receiver(pre_save, sender=Reservation)
def remember_reservation(sender, instance, raw=False, update_fields=None, **kwargs):
    if not raw:
        _remember(instance, update_fields, 'status', 'check_in_date', 'check_out_date')


@receiver(post_save, sender=Reservation)
def reservation_saved(sender, instance, created, raw=False, **kwargs):
    if raw:
        return
    S = Reservation.Status
    if created:
        if instance.status == S.CONFIRMED:
            _email(instance.pk, Kind.BOOKING_CONFIRMED)
        if instance.status in (S.PENDING, S.CONFIRMED):   # a walk-in stands at the desk
            _tell('new_booking', instance.pk)
        return
    old = getattr(instance, '_stored', None)
    if not old:
        return
    if old['status'] != instance.status:
        if instance.status == S.CONFIRMED and old['status'] in (S.PENDING, S.WAITLIST, S.NO_SHOW):
            _email(instance.pk, Kind.BOOKING_CONFIRMED)
        elif instance.status == S.CANCELLED:
            _email(instance.pk, Kind.BOOKING_CANCELLED)
            _tell('booking_cancelled', instance.pk)
    elif instance.status == S.CONFIRMED and (old['check_in_date'], old['check_out_date']) != (
            instance.check_in_date, instance.check_out_date):
        _email(instance.pk, Kind.BOOKING_CHANGED)


@receiver(pre_save, sender=ReservationRoom)
def remember_reservation_room(sender, instance, raw=False, update_fields=None, **kwargs):
    if not raw:
        _remember(instance, update_fields, 'room_type_id')


@receiver(post_save, sender=ReservationRoom)
def reservation_room_saved(sender, instance, created, raw=False, **kwargs):
    if raw:
        return
    old = getattr(instance, '_stored', None)
    if created or (old and old['room_type_id'] != instance.room_type_id):
        # Only told when the booking is confirmed and the guest does not know it yet.
        _email(instance.reservation_id, Kind.BOOKING_CHANGED)


@receiver(pre_save, sender=HousekeepingTask)
def remember_task(sender, instance, raw=False, update_fields=None, **kwargs):
    if not raw:
        _remember(instance, update_fields, 'assigned_to_id')


@receiver(post_save, sender=HousekeepingTask)
def task_saved(sender, instance, created, raw=False, **kwargs):
    old = None if raw else getattr(instance, '_stored', None)
    given = old and instance.assigned_to_id and old['assigned_to_id'] != instance.assigned_to_id
    if raw or getattr(instance, '_told_together', False):
        return
    if (created or given) and instance.status == HousekeepingTask.Status.PENDING:
        _tell('task_changed', instance.pk, instance.assigned_to_id)


@receiver(pre_save, sender=MaintenanceRequest)
def remember_request(sender, instance, raw=False, update_fields=None, **kwargs):
    if not raw:
        _remember(instance, update_fields, 'assigned_to_id', 'status')


@receiver(post_save, sender=MaintenanceRequest)
def request_saved(sender, instance, created, raw=False, **kwargs):
    if raw or getattr(instance, '_told_together', False):
        return
    old = getattr(instance, '_stored', None)
    given = old and instance.assigned_to_id and old['assigned_to_id'] != instance.assigned_to_id
    if (created or given) and instance.status in ('PENDING', 'ASSIGNED'):
        _tell('maintenance_changed', instance.pk, instance.assigned_to_id, getattr(instance, '_taken_by_id', None))
    elif old and old['status'] != instance.status and instance.status == 'COMPLETED':
        _tell('maintenance_done', instance.pk)
