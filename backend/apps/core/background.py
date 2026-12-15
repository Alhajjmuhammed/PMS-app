"""
Hand work to the background worker (Celery) from a web request.

``run_later`` never raises and never waits long: a broker that is down must not break
or slow down a booking. What must not get lost keeps its own "waiting" row in the
database, which a task of config/celery_beat_schedule.py picks up later.
"""
import logging
import threading
import time

from django.conf import settings
from django.db import transaction
from django.utils.module_loading import import_string

logger = logging.getLogger(__name__)

# The Redis client itself tries for 6-7 seconds before it gives up. A page waits at most
# this long, and after one failure nobody tries for a minute.
MAX_WAIT = 1.5
PAUSE_AFTER_FAILURE = 60
_broker_down_until = 0.0


def _hand_over(task, args):
    """Give the task to the broker. Late is harmless: every task can run twice."""
    # The web process does not load the Celery app by itself (config/__init__.py).
    from config.celery import app

    done = []

    def publish():
        try:
            app.send_task(task, args=args, ignore_result=True, retry=False)
            done.append(True)
        except Exception as exc:
            logger.error('Background task %s could not be handed over: %s', task, exc)

    thread = threading.Thread(target=publish, daemon=True)
    thread.start()
    thread.join(MAX_WAIT)
    return bool(done)


def run_later(task, *args):
    """
    Run ``task`` (dotted path of a Celery task) with plain arguments in the worker.
    False: it could not be handed over. With CELERY_TASK_ALWAYS_EAGER (development and
    tests, no worker) it runs here and now.
    """
    global _broker_down_until
    try:
        if getattr(settings, 'CELERY_TASK_ALWAYS_EAGER', False):
            import_string(task)(*args)
            return True
        if time.monotonic() < _broker_down_until:
            return False
        if _hand_over(task, args):
            return True
        _broker_down_until = time.monotonic() + PAUSE_AFTER_FAILURE
        return False
    except Exception:
        logger.exception('Background task %s could not be started', task)
        return False


def after_commit(function):
    """Call ``function`` once the booking (or whatever is being saved) is really stored."""
    transaction.on_commit(function, robust=True)
