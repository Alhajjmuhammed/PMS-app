"""Background jobs of the notifications app (schedule: config/celery_beat_schedule.py)."""
from celery import shared_task

from . import events, guest_email, mailer, push


@shared_task(ignore_result=True)
def deliver_email(log_id):
    mailer.deliver(log_id)


@shared_task(ignore_result=True)
def send_waiting_emails():
    return mailer.deliver_waiting()


@shared_task(ignore_result=True)
def send_arrival_reminders():
    return guest_email.send_reminders()


@shared_task(ignore_result=True)
def notify_staff(event, *args):
    return events.run_event(event, *args)


@shared_task(ignore_result=True)
def send_waiting_pushes():
    return push.send_waiting()


@shared_task(ignore_result=True)
def check_push_receipts():
    return push.check_receipts()
