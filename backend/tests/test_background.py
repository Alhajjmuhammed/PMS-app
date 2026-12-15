"""Handing work to the worker must not hold up or break a request."""
import time
from unittest import mock

import pytest
from django.test import override_settings

from apps.core import background

TASK = 'apps.notifications.tasks.deliver_email'


@pytest.fixture(autouse=True)
def fresh():
    background._broker_down_until = 0.0
    yield
    background._broker_down_until = 0.0


@override_settings(CELERY_TASK_ALWAYS_EAGER=False)
def test_handed_over():
    with mock.patch('celery.app.base.Celery.send_task') as send:
        assert background.run_later(TASK, 5) is True
    assert send.call_args.args == (TASK,) and send.call_args.kwargs['args'] == (5,)
    assert send.call_args.kwargs['ignore_result'] is True


@override_settings(CELERY_TASK_ALWAYS_EAGER=False)
def test_slow_broker_is_not_waited_for_and_not_asked_again_at_once():
    with mock.patch.object(background, 'MAX_WAIT', 0.1), \
            mock.patch('celery.app.base.Celery.send_task', side_effect=lambda *a, **k: time.sleep(1)) as send:
        started = time.monotonic()
        assert background.run_later(TASK, 1) is False
        assert background.run_later(TASK, 2) is False
        assert time.monotonic() - started < 0.8
    assert send.call_count == 1


def test_a_failing_task_does_not_raise():
    with mock.patch('apps.notifications.mailer.deliver', side_effect=RuntimeError):
        assert background.run_later(TASK, 1) is False


def test_every_scheduled_task_exists():
    from django.utils.module_loading import import_string
    from config.celery_beat_schedule import CELERY_BEAT_SCHEDULE
    for entry in CELERY_BEAT_SCHEDULE.values():
        assert callable(import_string(entry['task'])), entry['task']
