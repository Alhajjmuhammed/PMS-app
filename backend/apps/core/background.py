"""
Hand work to the background worker (Celery) from a web request.

``run_later`` never raises and never waits long: a broker that is down must not break
or slow down a booking. What must not get lost keeps its own "waiting" row in the
database, which a task of config/celery_beat_schedule.py picks up later.
"""
import logging

from django.conf import settings
from django.db import transaction
from django.utils.module_loading import import_string

logger = logging.getLogger(__name__)


def run_later(task, *args):
    """
    Run ``task`` (dotted path of a Celery task) with plain arguments in the worker.
    False: it could not be handed over. With CELERY_TASK_ALWAYS_EAGER (development and
    tests, no worker) it runs here and now.
    """
    try:
        if getattr(settings, 'CELERY_TASK_ALWAYS_EAGER', False):
            import_string(task)(*args)
        else:
            # The web process does not load the Celery app by itself (config/__init__.py).
            from config.celery import app
            app.send_task(task, args=args, ignore_result=True, retry=False)
        return True
    except Exception:
        logger.exception('Background task %s could not be started', task)
        return False


def after_commit(function):
    """Call ``function`` once the booking (or whatever is being saved) is really stored."""
    transaction.on_commit(function, robust=True)
