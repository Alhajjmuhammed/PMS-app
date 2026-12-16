"""One room, one stay: every way of putting a guest in a room refuses a room that is taken."""
from datetime import timedelta
from unittest import mock

import pytest
from django.db.models.query import QuerySet

from apps.billing.models import FolioCharge
from apps.frontdesk.models import CheckIn, RoomMove
from apps.frontdesk.services import check_in_guest
from apps.reservations.models import Reservation
from apps.rooms.models import Room, RoomBlock
from tests.money_helpers import client, make_hotel, make_res, user_for

pytestmark = pytest.mark.django_db
F = '/api/v1/frontdesk'


@pytest.fixture
def h():
    return make_hotel()


@pytest.fixture
def user(h):
    return user_for(h['hotel'])


@pytest.fixture
def c(user):
    return client(user)


def by_mobile(c, res, room):
    return c.post(f'{F}/check-in/{res.pk}/', {'room_id': room.pk}, format='json')


def by_body(c, res, room):
    return c.post(f'{F}/check-in/', {'reservation_id': res.pk, 'room_id': room.pk}, format='json')


def by_list(c, res, room):
    return c.post(f'{F}/check-ins/', {'reservation': res.pk, 'room': room.pk, 'guest': res.guest_id,
                                      'expected_check_out': str(res.check_out_date)}, format='json')


def move_old(c, stay, room):
    return c.post(f'{F}/room-move/', {'check_in_id': stay.pk, 'new_room_id': room.pk, 'reason': 'noise'},
                  format='json')


def move_new(c, stay, room):
    return c.post(f'{F}/room-moves/', {'check_in': stay.pk, 'from_room': stay.room_id, 'to_room': room.pk,
                                       'reason': 'noise'}, format='json')


CHECK_INS = [by_mobile, by_body, by_list]
MOVES = [move_old, move_new]


def stay_in(h, user, i, **kw):
    res = make_res(h, rooms=(i,), assign=False, **kw)
    return check_in_guest(res.pk, h['rooms'][i].pk, user)[0]


def cleaned(room):
    """Housekeeping marks the room clean and vacant while the guest is still in it."""
    Room.objects.filter(pk=room.pk).update(status='VC', fo_status='VACANT')


@pytest.mark.parametrize('how', CHECK_INS)
@pytest.mark.parametrize('status', ['VC', 'VD'])
def test_room_with_a_guest_in_it_whatever_its_status_says(h, c, user, how, status):
    stay_in(h, user, 0)
    Room.objects.filter(pk=h['rooms'][0].pk).update(status=status, fo_status='VACANT')
    res = make_res(h, assign=False)
    r = how(c, res, h['rooms'][0])
    assert r.status_code == 400 and 'occupied' in str(r.data), r.data
    res.refresh_from_db()
    assert res.status == 'CONFIRMED' and CheckIn.objects.count() == 1


@pytest.mark.parametrize('how', MOVES)
def test_no_move_into_a_room_with_a_guest(h, c, user, how):
    stay_in(h, user, 0)
    cleaned(h['rooms'][0])
    other = stay_in(h, user, 1)
    r = how(c, other, h['rooms'][0])
    assert r.status_code == 400 and 'occupied' in str(r.data)
    other.refresh_from_db()
    assert other.room == h['rooms'][1] and not RoomMove.objects.exists()


@pytest.mark.parametrize('how', CHECK_INS)
@pytest.mark.parametrize('field,value', [('status', 'OOO'), ('status', 'OOS'), ('status', 'OC'), ('status', 'OD'),
                                         ('fo_status', 'OCCUPIED'), ('fo_status', 'BLOCKED'), ('is_active', False)])
def test_room_out_of_use(h, c, how, field, value):
    Room.objects.filter(pk=h['rooms'][0].pk).update(**{field: value})
    assert how(c, make_res(h, assign=False), h['rooms'][0]).status_code == 400
    assert not CheckIn.objects.exists()


@pytest.mark.parametrize('how', CHECK_INS)
def test_dirty_room_is_still_allowed(h, c, how):
    Room.objects.filter(pk=h['rooms'][0].pk).update(status='VD')
    assert how(c, make_res(h, assign=False), h['rooms'][0]).status_code == 201


@pytest.mark.parametrize('how', CHECK_INS)
def test_room_reserved_for_somebody_else(h, c, how):
    planned = make_res(h, nights=2)   # room 0 is theirs
    mine = make_res(h, nights=1, assign=False)
    r = how(c, mine, h['rooms'][0])
    assert r.status_code == 400 and planned.confirmation_number in str(r.data)
    # the booking itself may of course use it, and a later booking does not matter
    assert how(c, planned, h['rooms'][0]).status_code == 201
    make_res(h, start=5, rooms=(1,))
    assert how(c, mine, h['rooms'][1]).status_code == 201


def test_cancelled_or_past_booking_does_not_hold_the_room(h, c):
    make_res(h, status='CANCELLED')
    make_res(h, status='CHECKED_OUT')
    make_res(h, start=-3, nights=2)
    assert by_mobile(c, make_res(h, assign=False), h['rooms'][0]).status_code == 201


@pytest.mark.parametrize('start,end,ok', [(0, 0, False), (-2, 3, False), (1, 1, False), (2, 5, True), (-3, -1, True)])
def test_blocked_room(h, c, start, end, ok):
    RoomBlock.objects.create(room=h['rooms'][0], start_date=h['today'] + timedelta(start),
                             end_date=h['today'] + timedelta(end))
    r = by_mobile(c, make_res(h, nights=2, assign=False), h['rooms'][0])
    assert r.status_code == (201 if ok else 400), r.data


def test_same_reservation_twice(h, c):
    res = make_res(h, assign=False)
    assert by_mobile(c, res, h['rooms'][0]).status_code == 201
    assert by_mobile(c, res, h['rooms'][1]).status_code == 400


def test_second_room_of_an_in_house_group_booking_is_taken(h, c, user):
    group = make_res(h, rooms=(0, 1))
    check_in_guest(group.pk, h['rooms'][0].pk, user)
    r = by_mobile(c, make_res(h, assign=False), h['rooms'][1])
    assert r.status_code == 400 and 'occupied' in r.data['error']


def test_move_updates_the_booking_and_frees_the_old_room(h, c, user):
    stay = stay_in(h, user, 0)
    assert move_old(c, stay, h['rooms'][1]).status_code == 200
    stay.refresh_from_db()
    assert stay.room == h['rooms'][1] and stay.reservation.rooms.get().room == h['rooms'][1]
    old = Room.objects.get(pk=h['rooms'][0].pk)
    assert (old.status, old.fo_status) == ('VD', 'VACANT')
    assert by_mobile(c, make_res(h, assign=False), old).status_code == 201


def test_room_left_by_an_old_move_is_free(h, c, user):
    """Moves made before bookings followed the guest left the old room on the booking."""
    stay = stay_in(h, user, 0)
    move_old(c, stay, h['rooms'][1])
    stay.reservation.rooms.update(room=h['rooms'][0])
    assert by_mobile(c, make_res(h, assign=False), h['rooms'][0]).status_code == 201


def test_checking_in_to_another_room_than_planned(h, c):
    res = make_res(h)
    assert by_mobile(c, res, h['rooms'][2]).status_code == 201
    assert res.rooms.get().room == h['rooms'][2]


def test_moving_after_check_out_is_refused(h, c, user):
    from apps.frontdesk.models import CheckOut
    stay = stay_in(h, user, 0)
    CheckOut.objects.create(check_in=stay)
    Reservation.objects.filter(pk=stay.reservation_id).update(status='CHECKED_OUT')
    for how in MOVES:
        assert how(c, stay, h['rooms'][1]).status_code == 400


@pytest.mark.parametrize('how', CHECK_INS)
def test_other_hotels_rooms_and_bookings(h, c, how):
    other = make_hotel('OTH')
    assert how(c, make_res(h, assign=False), other['rooms'][0]).status_code in (400, 404)
    assert how(c, make_res(other, assign=False), h['rooms'][0]).status_code in (400, 404)
    assert not CheckIn.objects.exists()


def test_rows_are_locked_in_one_order(h, user):
    order = []
    original = QuerySet.select_for_update

    def spy(self, *a, **kw):
        order.append(self.model.__name__)
        return original(self, *a, **kw)
    with mock.patch.object(QuerySet, 'select_for_update', spy):
        stay = stay_in(h, user, 0)
        assert order[:2] == ['Reservation', 'Room'] and set(order[2:]) == {'Folio'}
        order.clear()
        move_old(client(user), stay, h['rooms'][1])
        assert order == ['Reservation', 'RoomType', 'Room']


def test_second_desk_waiting_for_the_lock_sees_the_first_guest(h, c, user):
    """The room is taken after this request started and before it got the lock."""
    first, second = make_res(h, assign=False), make_res(h, assign=False)
    original, done = QuerySet.select_for_update, []

    def lock(self, *a, **kw):
        if self.model is Room and not done:
            done.append(1)
            check_in_guest(first.pk, h['rooms'][0].pk, user)
            cleaned(h['rooms'][0])
        return original(self, *a, **kw)
    with mock.patch.object(QuerySet, 'select_for_update', lock):
        r = by_mobile(c, second, h['rooms'][0])
    assert r.status_code == 400 and 'occupied' in r.data['error']


def test_first_night_is_charged_once(h, c):
    res = make_res(h, assign=False)
    r = by_mobile(c, res, h['rooms'][0])
    assert r.data['folio_id'] and FolioCharge.objects.get().charge_date == h['today']
