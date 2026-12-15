"""Notifications for staff: who is told about what, and how it reaches the phone."""
from datetime import date, timedelta
from unittest import mock

import pytest
import requests
from django.test import override_settings
from django.utils import timezone

from apps.accounts.models import CustomRole
from apps.housekeeping.models import HousekeepingTask
from apps.maintenance.models import MaintenanceRequest
from apps.notifications import push
from apps.notifications.models import Notification, NotificationPreference, PushDeviceToken, PushTicket
from apps.reservations.models import Reservation

from .notify_helpers import client_of, make_booking, make_hotel, person

API = '/api/v1/notifications'


@pytest.fixture
def h():
    hotel, room_type = make_hotel('AAA')
    other, other_type = make_hotel('BBB')
    people = {
        'owner': person(hotel, 'owner@aaa.test', 'ADMIN'),
        'manager': person(hotel, 'manager@aaa.test', 'MANAGER'),
        'desk': person(hotel, 'desk@aaa.test', 'FRONT_DESK'),
        'hk': person(hotel, 'hk@aaa.test', 'HOUSEKEEPING'),
        'mt': person(hotel, 'mt@aaa.test', 'MAINTENANCE'),
        'acc': person(hotel, 'acc@aaa.test', 'ACCOUNTANT'),
        'left': person(hotel, 'left@aaa.test', 'MANAGER', is_active=False),
        'foreign': person(other, 'manager@bbb.test', 'MANAGER'),
    }
    return {'hotel': hotel, 'rt': room_type, 'other': other, 'room': hotel.rooms.first(), **people}


@pytest.fixture
def commit(django_capture_on_commit_callbacks, monkeypatch):
    monkeypatch.setattr("apps.core.background._broker_down_until", 0.0)
    return lambda: django_capture_on_commit_callbacks(execute=True)


def told(kind=None):
    rows = Notification.objects.select_related('user')
    return sorted(n.user.email.split('@')[0] for n in (rows.filter(kind=kind) if kind else rows))


# ── who is told ──────────────────────────────────────────────────────────────

def test_new_booking_goes_to_people_who_take_bookings_but_not_its_maker(h, commit):
    payload = {'room_type_id': h['rt'].pk, 'check_in_date': str(date.today() + timedelta(days=5)),
               'check_out_date': str(date.today() + timedelta(days=7)), 'guest_first_name': 'Asha',
               'guest_last_name': 'Juma', 'guest_email': 'asha@mail.test', 'guest_phone': '1', 'adults': 1}
    with commit():
        response = client_of(h['desk']).post('/api/v1/reservations/', payload, format='json')
    assert response.status_code == 201, response.data
    assert told('NEW_BOOKING') == ['manager', 'owner']
    note = Notification.objects.first()
    assert note.link == f"/reservations/{response.data['id']}" and 'Deluxe' in note.message
    assert 'Asha' not in note.title + note.message and 'Juma' not in note.title + note.message


def test_a_permission_decides_not_the_role(h, commit):
    role = CustomRole.objects.create(property=h['hotel'], name='Bookings', base_role='ACCOUNTANT',
                                     permissions=['reservations.create'])
    h['acc'].custom_role = role
    h['acc'].save()
    with commit():
        make_booking(h['hotel'], h['rt'])
    assert told('NEW_BOOKING') == ['acc', 'desk', 'manager', 'owner']


def test_cancelled_booking(h, commit):
    booking = make_booking(h['hotel'], h['rt'])
    with commit():
        client_of(h['manager']).post(f'/api/v1/reservations/{booking.pk}/cancel/')
    assert told('BOOKING_CANCELLED') == ['desk', 'owner']


def test_preferences(h, commit):
    client = client_of(h['owner'])
    data = client.get(f'{API}/preferences/').data
    assert all(k['on'] for k in data['kinds']) and data['push_ready'] is False
    hk_kinds = {k['kind'] for k in client_of(h['hk']).get(f'{API}/preferences/').data['kinds']}
    assert hk_kinds == {'TASK_ASSIGNED'}
    data = client.patch(f'{API}/preferences/', {'kinds': {'NEW_BOOKING': False}}, format='json').data
    assert [k['on'] for k in data['kinds'] if k['kind'] == 'NEW_BOOKING'] == [False]
    for bad in ({'kinds': {'NOPE': True}}, {'kinds': {'NEW_BOOKING': 'no'}}, {'kinds': 3}, [1]):
        assert client.patch(f'{API}/preferences/', bad, format='json').status_code == 400
    with commit():
        make_booking(h['hotel'], h['rt'])
    assert told('NEW_BOOKING') == ['desk', 'manager']


def test_module_switched_off(h, commit):
    h['hotel'].disabled_modules = ['notifications']
    h['hotel'].save()
    with commit():
        make_booking(h['hotel'], h['rt'])
    assert told() == []


def test_housekeeping_task_goes_to_whoever_got_it(h, commit):
    with commit():
        response = client_of(h['manager']).post('/api/v1/housekeeping/tasks/', {
            'room': h['room'].pk, 'task_type': 'CLEANING', 'assigned_to': h['hk'].pk,
            'scheduled_date': str(date.today())}, format='json')
    assert response.status_code == 201, response.data
    assert told() == ['hk']
    note = Notification.objects.get()
    assert note.kind == 'TASK_ASSIGNED' and note.link == f"/housekeeping/{response.data['id']}"
    task = HousekeepingTask.objects.get()
    with commit():   # starting and finishing it is no news for him
        client_of(h['hk']).post(f'/api/v1/housekeeping/tasks/{task.pk}/start/')
        client_of(h['hk']).post(f'/api/v1/housekeeping/tasks/{task.pk}/complete/')
    assert told() == ['hk']


def test_task_of_nobody_goes_to_supervisors(h, commit):
    with commit():
        HousekeepingTask.objects.create(room=h['room'], notes='Asha Juma checked out')
    assert told('TASK_WAITING') == ['manager', 'owner']
    assert 'Asha' not in Notification.objects.first().message


def test_many_tasks_at_once_are_one_notification(h, commit):
    rooms = list(h['hotel'].rooms.values_list('pk', flat=True))
    with commit():
        response = client_of(h['manager']).post('/api/v1/housekeeping/tasks/bulk-assign/', {
            'rooms': rooms, 'assigned_to': h['hk'].pk, 'task_type': 'CLEANING',
            'scheduled_date': str(date.today()), 'priority': 'NORMAL'}, format='json')
    assert response.status_code == 201, response.data
    assert told() == ['hk'] and Notification.objects.get().title.startswith('2 ')


def test_maintenance(h, commit):
    with commit():
        request = MaintenanceRequest.objects.create(
            property=h['hotel'], request_number='MR-1', room=h['room'], title='Tap', description='d',
            reported_by=h['desk'], priority='EMERGENCY')
    assert told('MAINTENANCE_NEW') == ['manager', 'mt', 'owner']
    assert Notification.objects.first().priority == 'URGENT'
    with commit():
        assert client_of(h['mt']).post(f'/api/v1/maintenance/requests/{request.pk}/claim/').status_code == 200
    assert told('MAINTENANCE_ASSIGNED') == []   # he took it himself
    with commit():
        client_of(h['mt']).post(f'/api/v1/maintenance/requests/{request.pk}/start/')
        done = client_of(h['mt']).post(f'/api/v1/maintenance/requests/{request.pk}/complete/', {'resolution_notes': 'ok'}, format='json')
    assert done.status_code == 200, done.data
    assert told('MAINTENANCE_DONE') == ['desk']
    other = MaintenanceRequest.objects.create(property=h['hotel'], request_number='MR-2', title='Lamp',
                                              description='d', reported_by=h['desk'])
    with commit():
        client_of(h['manager']).post(f'/api/v1/maintenance/requests/{other.pk}/assign/',
                                     {'assigned_to': h['mt'].pk}, format='json')
    assert told('MAINTENANCE_ASSIGNED') == ['mt']


def test_a_repeated_task_tells_nobody_twice(h, commit):
    from apps.notifications.events import run_event
    with commit():
        booking = make_booking(h['hotel'], h['rt'])
    before = Notification.objects.count()
    run_event('new_booking', booking.pk)
    assert Notification.objects.count() == before


def test_an_error_never_reaches_the_booking(h, commit):
    with mock.patch('apps.notifications.events.notify', side_effect=RuntimeError):
        with commit():
            make_booking(h['hotel'], h['rt'])
    assert Reservation.objects.count() == 1


def test_without_a_worker_the_list_is_still_written(h, commit):
    with override_settings(CELERY_TASK_ALWAYS_EAGER=False), \
            mock.patch('celery.app.base.Celery.send_task', side_effect=OSError):
        with commit():
            make_booking(h['hotel'], h['rt'])
    assert told('NEW_BOOKING') == ['desk', 'manager', 'owner']


def test_somebody_who_moved_to_another_hotel_no_longer_sees_the_old_one(h, commit):
    with commit():
        make_booking(h['hotel'], h['rt'])
    note = Notification.objects.get(user=h['manager'])
    client = client_of(h['manager'])
    assert client.get(f'{API}/').data['count'] == 1
    h['manager'].assigned_property = h['other']
    h['manager'].save()
    assert client.get(f'{API}/').data['count'] == 0
    assert client.get(f'{API}/{note.pk}/').status_code == 404
    assert client.post(f'{API}/{note.pk}/read/').status_code == 404


def test_read_all(h):
    for user in (h['desk'], h['hk']):
        Notification.objects.create(user=user, title='t', message='m')
    assert client_of(h['desk']).post(f'{API}/read-all/').data == {'marked': 1}
    assert Notification.objects.filter(is_read=False).get().user == h['hk']


# ── phones ───────────────────────────────────────────────────────────────────

def register(user, token='ExponentPushToken[one]'):
    return client_of(user).post(f'{API}/register-device/', {'token': token, 'platform': 'ANDROID'}, format='json')


def test_registering_again_and_a_shared_phone(h):
    assert register(h['desk']).status_code == 201
    assert register(h['desk']).status_code == 200   # every start of the app
    assert register(h['hk']).status_code == 200     # a colleague signs in on the same phone
    assert PushDeviceToken.objects.get().user == h['hk']
    gone = client_of(h['desk']).delete(f'{API}/register-device/', {'token': 'ExponentPushToken[one]'}, format='json')
    assert gone.status_code == 404 and PushDeviceToken.objects.exists()   # not his any more
    assert client_of(h['hk']).delete(
        f'{API}/register-device/', {'token': 'ExponentPushToken[one]'}, format='json').status_code == 200
    assert not PushDeviceToken.objects.exists()


class Expo:
    """Stands in for the push service."""

    def __init__(self, *answers, status=200):
        self.answers, self.status, self.sent = list(answers), status, []

    def __call__(self, url, json=None, headers=None, timeout=None):
        assert timeout
        self.sent.append((url, json))
        answer = self.answers.pop(0) if self.answers else None
        if isinstance(answer, Exception):
            raise answer
        if answer is None:
            answer = {'data': [{'status': 'ok', 'id': f't{len(self.sent)}-{i}'} for i, _m in enumerate(json)]}
        return mock.Mock(status_code=self.status, json=lambda: answer, text='')


@pytest.fixture
def expo():
    def use(*answers, **kwargs):
        service = Expo(*answers, **kwargs)
        patcher = mock.patch('apps.notifications.push.requests.post', service)
        patcher.start()
        started.append(patcher)
        return service
    started = []
    with override_settings(PUSH_NOTIFICATIONS_ENABLED=True):
        yield use
    for patcher in started:
        patcher.stop()


def waiting(user, prop, **fields):
    return Notification.objects.create(
        user=user, property=prop, kind='NEW_BOOKING', title='New booking', message='GPH1: Deluxe, Asha Juma',
        link='/reservations/7', push_status='PENDING', **fields)


def test_the_phone_gets_no_details(h, expo, commit):
    service = expo()
    register(h['manager'])
    with commit():
        booking = make_booking(h['hotel'], h['rt'])
    [(url, [message])] = service.sent
    assert url == push.SEND_URL
    assert message['to'] == 'ExponentPushToken[one]' and message['channelId'] == 'default'
    assert (message['title'], message['body']) == ('New booking', 'Open the app to see it.')
    assert message['data']['link'] == f'/reservations/{booking.pk}'
    assert booking.confirmation_number not in str(message) and 'Asha' not in str(message)
    assert Notification.objects.get(user=h['manager']).push_status == 'SENT'
    assert Notification.objects.get(user=h['desk']).push_status == ''   # no phone
    assert push.send_waiting() == 0 and len(service.sent) == 1


def test_typed_messages_are_not_shown_on_the_locked_screen(h, expo):
    service = expo()
    register(h['desk'])
    response = client_of(h['manager']).post(f'{API}/push/send/', {
        'user_id': h['desk'].pk, 'title': 'Room 5: Mr Juma', 'message': 'secret'}, format='json')
    assert response.status_code == 200 and response.data['push_delivery'] == {'success': True, 'queued': 1}
    assert 'Juma' not in str(service.sent) and 'secret' not in str(service.sent)
    assert Notification.objects.get().message == 'secret'
    foreign = client_of(h['manager']).post(f'{API}/push/send/', {
        'user_id': h['foreign'].pk, 'title': 'x', 'message': 'y'}, format='json')
    assert foreign.status_code == 404


def test_never_to_somebody_who_left_or_moved(h, expo):
    service = expo()
    for user in ('manager', 'desk'):
        register(h[user], f'ExponentPushToken[{user}]')
        waiting(h[user], h['hotel'])
    h['manager'].assigned_property = h['other']
    h['manager'].save()
    h['desk'].is_active = False
    h['desk'].save()
    push.send_waiting()
    assert service.sent == []


def test_phones_without_the_app_are_forgotten(h, expo):
    register(h['manager'], 'ExponentPushToken[dead]')
    register(h['desk'], 'ExponentPushToken[good]')
    waiting(h['manager'], h['hotel'])
    waiting(h['desk'], h['hotel'])
    gone = {'status': 'error', 'message': 'x', 'details': {'error': 'DeviceNotRegistered'}}
    expo({'data': [gone, {'status': 'ok', 'id': 'T1'}]})
    push.send_waiting()
    assert list(PushDeviceToken.objects.values_list('token', flat=True)) == ['ExponentPushToken[good]']
    # the second one fails only in the receipt
    assert PushTicket.objects.get().ticket_id == 'T1'
    service = expo({'data': {'T1': gone}})
    assert push.check_receipts() == 0 and service.sent == []   # too early
    assert push.check_receipts(timezone.now() + timedelta(minutes=20)) == 1
    assert service.sent[0] == (push.RECEIPTS_URL, {'ids': ['T1']})
    assert not PushDeviceToken.objects.exists() and not PushTicket.objects.exists()


@pytest.mark.parametrize('answer,kwargs,after', [
    (requests.ConnectionError(), {}, 'PENDING'),
    (requests.ReadTimeout(), {}, 'FAILED'),     # may have arrived: not again
    ({}, {'status': 503}, 'PENDING'),
    ({'errors': [{'code': 'X'}]}, {'status': 400}, 'FAILED'),
    ({'data': []}, {}, 'FAILED'),
])
def test_push_service_trouble(h, expo, answer, kwargs, after):
    expo(answer, **kwargs)
    register(h['manager'])
    note = waiting(h['manager'], h['hotel'])
    push.send_waiting()
    note.refresh_from_db()
    assert note.push_status == after


def test_old_news_is_not_sent(h, expo):
    service = expo()
    register(h['manager'])
    note = waiting(h['manager'], h['hotel'])
    Notification.objects.filter(pk=note.pk).update(created_at=timezone.now() - timedelta(hours=2))
    push.send_waiting()
    assert service.sent == []


def test_switched_off_on_the_server(h):
    register(h['manager'])
    waiting(h['manager'], h['hotel'])
    with mock.patch('apps.notifications.push.requests.post') as post:
        assert push.send_waiting() == 0
        response = client_of(h['owner']).post(f'{API}/push/send/', {
            'user_id': h['manager'].pk, 'title': 'x', 'message': 'y'}, format='json')
    assert not post.called
    assert response.data['push_delivery']['success'] is False


def test_preferences_row_survives_unknown_kinds(h, commit):
    NotificationPreference.objects.create(user=h['owner'], muted=['OLD_KIND'])
    with commit():
        make_booking(h['hotel'], h['rt'])
    assert 'owner' in told('NEW_BOOKING')


def test_the_phone_text_is_in_the_language_of_the_person(h, expo):
    from apps.notifications.events import KINDS, PUSH_BODY, PUSH_MESSAGE, PUSH_SW
    assert set(PUSH_SW) == {kind[3] for kind in KINDS.values()} | {PUSH_MESSAGE, PUSH_BODY}
    service = expo()
    register(h['manager'])
    waiting(h['manager'], h['hotel'])
    push.send_waiting()
    h['manager'].language = 'sw'
    h['manager'].save()
    waiting(h['manager'], h['hotel'])
    push.send_waiting()
    assert [(m['title'], m['body']) for _url, batch in service.sent for m in batch] == [
        ('New booking', 'Open the app to see it.'), ('Nafasi mpya imewekwa', 'Fungua programu uone.')]
