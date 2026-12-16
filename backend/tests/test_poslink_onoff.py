"""The restaurant is told when the hotel's side is switched on or off, and each side names what is missing."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.poslink import services
from apps.poslink.models import PosLink
from apps.properties.models import Property

from .poslink_helpers import STAFF, Connected, admin_client, link_on, new_code  # noqa: F401

pytestmark = pytest.mark.usefixtures('link_on')
TZS = {'currency': 'TZS', 'second_currency': None}


@pytest.fixture
def c():
    with Connected(enabled=False) as connected:
        yield connected


@pytest.fixture
def commit(django_capture_on_commit_callbacks):
    return lambda: django_capture_on_commit_callbacks(execute=True)


def switch(c, on):
    assert c.desk.patch(STAFF, {'enabled': on}, format='json').status_code == 200


def test_switching_on_and_off_is_told_at_once(c, commit):
    assert c.pos.ping()[1]['why'] == 'switch'
    for on, said in ((True, {'enabled': True, 'why': '', **TZS}), (False, {'enabled': False, 'why': 'switch', **TZS})):
        with commit():
            switch(c, on)
        assert c.pos.told[-1] == said
    count = len(c.pos.told)
    with commit():   # nothing changed for the restaurant: not called
        c.desk.patch(STAFF, {'stay_limit': '5'}, format='json')
        switch(c, False)
    assert len(c.pos.told) == count


def test_every_other_way_to_switch_off_is_told_too(c, commit):
    switch(c, True)
    c.pos.ping()
    admin = admin_client(c.hotel)

    def after(act):
        with commit():
            act()
        return c.pos.told[-1]['why']

    assert after(lambda: Property.objects.get(pk=c.hotel.pk).save()) == '' if c.pos.told else True
    off = ['billing', 'pos']
    url = '/api/v1/permissions/modules/'
    assert after(lambda: admin.put(url, {'disabled_modules': off}, format='json')) == 'billing'
    assert c.desk.get(STAFF).status_code in (200, 403)
    assert admin.get(STAFF).data['off_because'] == 'billing'
    assert after(lambda: admin.put(url, {'disabled_modules': ['pos']}, format='json')) == ''
    assert after(lambda: admin.patch(f'/api/v1/properties/{c.hotel.pk}/', {'is_active': False}, format='json')) == 'inactive'
    assert c.pos.rooms('101') == (409, {'error': 'The hotel does not accept charges to rooms now. Ask the hotel reception.',
                                        'code': 'LINK_OFF', 'why': 'inactive'})
    assert after(lambda: admin.patch(f'/api/v1/properties/{c.hotel.pk}/', {'is_active': True}, format='json')) == ''
    assert after(lambda: admin.put(f'{STAFF}plan/', {'plan': 'hotel_only', 'confirm': True}, format='json')) == 'plan'
    assert after(lambda: admin.put(f'{STAFF}plan/', {'plan': 'all_in_one'}, format='json')) == ''
    assert after(lambda: admin.post(f'{STAFF}links/{c.link.pk}/disconnect/', {'confirm': True}, format='json')) == 'disconnected'
    status, answer = c.pos.ping()   # the true reason for some weeks, then nothing
    assert (status, answer['enabled'], answer['why']) == (200, False, 'disconnected')
    PosLink.objects.update(disconnected_at=timezone.now() - timedelta(days=91))
    assert c.pos.ping()[0] == 401


def test_a_restaurant_that_cannot_be_told_is_told_later(c, commit):
    c.pos.ping()
    c.pos.down = True
    with commit():
        switch(c, True)
    link = PosLink.objects.get()
    assert (link.told_state, link.tell_tries) == ('switch TZS/', 1) and link.tell_at > timezone.now() + timedelta(minutes=4)
    c.pos.down = False
    assert services.tell_waiting_states() == 0   # not yet
    PosLink.objects.update(tell_at=timezone.now() - timedelta(seconds=1))
    services.tell_waiting()
    assert c.pos.told == [{'enabled': True, 'why': '', **TZS}]
    assert services.tell_waiting_states() == 0
    assert PosLink.objects.get().told_state == 'on TZS/'


def test_an_older_restaurant_system_is_not_asked_all_the_time(c, commit):
    c.pos.ping()
    c.pos.no_changed = True
    with commit():
        switch(c, True)
    for _turn in range(8):
        PosLink.objects.update(tell_at=timezone.now() - timedelta(seconds=1))
        services.tell_waiting_states()
    assert PosLink.objects.get().tell_at > timezone.now() + timedelta(minutes=55)
    assert c.pos.ping()[1]['enabled'] is True   # its own timer asked
    assert (PosLink.objects.get().told_state, PosLink.objects.get().tell_at) == ('on TZS/', None)


def test_without_a_worker_it_is_told_all_the_same(c, commit, monkeypatch):
    c.pos.ping()
    started = []
    monkeypatch.setattr(services, 'run_later', lambda *_a: False)
    monkeypatch.setattr(services.threading, 'Thread', lambda **kw: type('T', (), {'start': lambda self: started.append(kw)})())
    with commit():
        switch(c, True)
    assert started[0]['args'] == (c.link.pk,)


def test_the_restaurants_own_reason_is_shown(c):
    url = f'{STAFF}links/{c.link.pk}/test/'
    c.pos.enabled = False
    for why, words in (('plan', 'plan'), ('inactive', 'switched off in the restaurant'), ('subscription', 'subscription'),
                       (None, 'charging to rooms is switched off'), ({'x': 1}, 'charging to rooms is switched off')):
        c.pos.why = why
        answer = c.desk.post(url, {}, format='json').data
        assert answer['ok'] and not answer['enabled'] and words in answer['message'], why
    c.pos.why = 'disconnected'
    answer = c.desk.post(url, {}, format='json').data
    assert not answer['ok'] and 'has ended this connection' in answer['message']


def test_a_wrong_clock_is_named_and_not_the_key(c):
    url = f'{STAFF}links/{c.link.pk}/test/'
    for off in (1000, -1000):
        c.pos.clock = off
        message = c.desk.post(url, {}, format='json').data['message']
        assert 'clocks of the two systems do not agree' in message and 'A new code does not help' in message
        answer = c.desk.get(f'{STAFF}links/{c.link.pk}/differences/').data
        assert 'clocks of the two systems do not agree' in answer['error'], answer
    c.pos.clock = 0
    c.pos.key = 'other'
    assert 'does not accept our key' in c.desk.get(f'{STAFF}links/{c.link.pk}/differences/').data['error']
    assert 'does not accept our key' in c.desk.post(url, {}, format='json').data['message']


def test_a_hotel_with_room_charges_is_not_deleted():
    with Connected() as c:
        c.pos.charge(c.stay(), '5000.00')
        Property.objects.get(pk=c.hotel.pk).users.update(assigned_property=None)
        r = admin_client(c.hotel).delete(f'/api/v1/properties/{c.hotel.pk}/')
        assert r.status_code == 400, r.data
        assert c.posted() == 1


def test_a_connected_hotel_without_bills_is_not_deleted_behind_the_restaurants_back():
    from .money_helpers import make_hotel
    from .fake_pos import FakePos
    from .poslink_helpers import through_django
    hotel = make_hotel('EMP')['hotel']
    hotel.plan = 'all_in_one'
    hotel.save()
    with FakePos(through_django) as pos:
        assert pos.connect(new_code(hotel))[0] == 200
        hotel.rooms.all().delete() if hasattr(hotel, 'rooms') else None
        r = admin_client(hotel).delete(f'/api/v1/properties/{hotel.pk}/')
        assert r.status_code == 400 and 'Disconnect' in r.data['detail'], r.data
