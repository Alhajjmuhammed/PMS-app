"""Background jobs of the restaurant connection (schedule: config/celery_beat_schedule.py)."""
from celery import shared_task

from . import services


@shared_task(ignore_result=True)
def tell_stay_closed(pk):
    services.tell_stay_closed(pk)


@shared_task(ignore_result=True)
def tell_waiting_stays():
    return services.tell_waiting()


@shared_task(ignore_result=True)
def tell_state(pk):
    services.tell_state(pk)
