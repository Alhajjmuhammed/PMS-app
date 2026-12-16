"""Where bookings of several rooms, groups, walk-ins, room moves, points and prices meet."""
import random
from datetime import timedelta
from decimal import Decimal as D

import pytest

from apps.billing.models import Folio, Payment
from apps.frontdesk.models import CheckIn
from apps.frontdesk.services import check_in_guest, check_out_guest, move_guest
from apps.guests.models import Guest, LoyaltyProgram
from apps.properties.currency import CurrencyRefused, check_change
from apps.rates.models import DateRate, RatePlan, RoomRate
from apps.reservations.models import GroupBooking, GroupRoomHold, Reservation
from apps.reservations.services import AvailabilityService
from apps.rooms.models import Room, RoomType
from tests.money_helpers import charge, client, make_folio, make_hotel, make_res, user_for

pytestmark = pytest.mark.django_db
API = '/api/v1'


@pytest.fixture
def h():
    h = make_hotel('PT', rooms=5)
    h['hotel'].currency = 'TZS'
    h['hotel'].save()
    h['sea'] = RoomType.objects.create(hotel=h['hotel'], name='Sea view', code='SEA', base_rate=200000)
    h['seas'] = [Room.objects.create(hotel=h['hotel'], room_type=h['sea'], room_number=str(201 + i), status='VC')
                 for i in range(3)]
    h['user'] = user_for(h['hotel'], 'MANAGER')
    h['api'] = client(h['user'])
    return h


def free(h, rt='rt', start=0, nights=2, **kw):
    first = h['today'] + timedelta(days=start)
    return AvailabilityService.room_type_free_count(h['hotel'].pk, h[rt].pk, first, first + timedelta(days=nights), **kw)


def group(h, start=0, nights=3, **kept):
    first = h['today'] + timedelta(days=start)
    g = GroupBooking.objects.create(hotel=h['hotel'], name='Wedding', code=f'G{random.random()}', status='CONFIRMED',
                                    check_in_date=first, check_out_date=first + timedelta(days=nights),
                                    rooms_blocked=sum(kept.values()), group_rate=80000)
    for rt, n in kept.items():
        GroupRoomHold.objects.create(group=g, room_type=h[rt], rooms=n)
    return g


def book(h, *rooms, nights=2, start=0, **extra):
    first = h['today'] + timedelta(days=start)
    r = h['api'].post(f'{API}/reservations/bookings/', {
        'guest_id': h['guest'].pk, 'check_in_date': str(first), 'check_out_date': str(first + timedelta(days=nights)),
        'rooms': [{'room_type_id': h[rt].pk} for rt in rooms], **extra}, format='json')
    assert r.status_code == 201, r.data
    return list(Reservation.objects.filter(pk__in=[x['id'] for x in r.data['reservations']]).order_by('pk'))


@pytest.mark.parametrize('new_price', [False, True])
def test_a_moved_guest_of_a_group_uses_the_room_he_booked(h, new_price):
    g = group(h, rt=2, sea=1)
    one, _two = book(h, 'rt', 'rt', nights=3, group_id=g.pk)
    assert (free(h), free(h, 'sea')) == (3, 2)
    stay, _ = check_in_guest(one.pk, h['rooms'][0].pk, h['user'])
    move_guest(stay.pk, h['seas'][0].pk, 'x', h['user'], new_price=new_price)
    # one standard room is empty again and for sale; the sea view room of the group is still kept
    assert (free(h), free(h, 'sea')) == (4, 1)
    row = {r['room_type']: r for r in h['api'].get(f'{API}/reservations/groups/{g.pk}/').data['rooms']}
    assert [(row[h[t].pk]['picked_up'], row[h[t].pk]['left']) for t in ('rt', 'sea')] == [(2, 0), (0, 1)]


def test_a_guest_of_a_group_checked_in_to_another_type(h):
    g = group(h, rt=1, sea=1)
    one, = book(h, 'rt', group_id=g.pk)
    check_in_guest(one.pk, h['seas'][0].pk, h['user'])
    assert (free(h), free(h, 'sea')) == (5, 1)


def test_points_for_money_on_a_bill_of_its_own_are_given_once(h):
    LoyaltyProgram.objects.create(property=h['hotel'], name='Club', spend_per_point=1000)
    Guest.objects.filter(pk=h['guest'].pk).update(loyalty_number='A1')
    rooms = book(h, 'rt', 'rt', nights=1)
    for res, room in zip(rooms, h['rooms']):
        check_in_guest(res.pk, room.pk, h['user'])
    extra = make_folio(h, 50000)   # a bill of the same guest without a room
    got = []
    for folio in [*Folio.objects.filter(reservation__in=rooms), extra]:
        folio.refresh_from_db()
        Payment.objects.create(folio=folio, amount=folio.balance, payment_method='CASH')
    for res in rooms:
        got.append(check_out_guest(res.pk, h['user'])[1]['points_earned'])
    assert got == [150, 100]


def test_group_price_is_an_amount_of_the_hotel():
    h = make_hotel('CU', rooms=0)
    RoomType.objects.all().update(base_rate=0)
    h['hotel'].currency = 'TZS'
    h['hotel'].save()
    GroupBooking.objects.create(hotel=h['hotel'], name='W', code='G', check_in_date=h['today'],
                                check_out_date=h['today'] + timedelta(1), rooms_blocked=1, group_rate=80000)
    with pytest.raises(CurrencyRefused) as e:
        check_change(h['hotel'], 'USD')
    assert e.value.code == 'confirm_currency'


def test_more_rooms_for_a_guest_in_the_house_start_today(h):
    res = make_res(h, nights=4, start=-2, assign=False)
    check_in_guest(res.pk, h['rooms'][0].pk, h['user'])
    r = h['api'].post(f'{API}/reservations/{res.pk}/more-rooms/', {'rooms': [{'room_type_id': h['rt'].pk}]}, format='json')
    assert r.status_code == 201, r.data
    new = Reservation.objects.get(pk=r.data['added'][0])
    assert (new.check_in_date, new.check_out_date, new.total_amount) == (h['today'], res.check_out_date, D('200000'))


def test_more_rooms_on_the_day_the_guest_leaves(h):
    res = make_res(h, nights=2, start=-2, assign=False)
    check_in_guest(res.pk, h['rooms'][0].pk, h['user'])
    r = h['api'].post(f'{API}/reservations/{res.pk}/more-rooms/', {'rooms': [{'room_type_id': h['rt'].pk}]}, format='json')
    assert r.status_code == 400 and Reservation.objects.count() == 1, r.data


def close(h, plan=None, rate=None, closed=True):
    DateRate.objects.create(room_type=h['rt'], rate_plan=plan, date=h['today'], rate=rate, is_closed=closed)


def quote(h):
    return h['api'].post(f'{API}/rates/calculate/', {
        'room_type': h['rt'].pk, 'check_in_date': str(h['today']), 'check_out_date': str(h['today'] + timedelta(1)),
        'adults': 2, 'children': 0}, format='json')


def test_a_day_closed_for_everybody_is_closed(h):
    plan = RatePlan.objects.create(property=h['hotel'], name='Best', code='BAR', rate_type='BAR')
    RoomRate.objects.create(rate_plan=plan, room_type=h['rt'], single_rate=1000, double_rate=1000)
    close(h, plan, rate=70000, closed=False)
    close(h)
    r = h['api'].post(f'{API}/reservations/create/', {'guest_id': h['guest'].pk, 'room_type_id': h['rt'].pk,
                                                       'check_in_date': str(h['today']), 'check_out_date': str(h['today'] + timedelta(1))}, format='json')
    assert (r.status_code, r.data.get('code')) == (400, 'CLOSED')


def test_a_closed_day_of_one_plan_keeps_the_price_of_the_day(h):
    plan = RatePlan.objects.create(property=h['hotel'], name='Best', code='BAR', rate_type='BAR')
    RoomRate.objects.create(rate_plan=plan, room_type=h['rt'], single_rate=1000, double_rate=1000)
    close(h, None, rate=70000, closed=False)
    close(h, plan)
    day, = h['api'].get(f"{API}/rates/calendar/", {'room_type': h['rt'].pk, 'start_date': str(h['today']), 'end_date': str(h['today'])}).data['days']
    assert (day['closed'], day['rate']) == (True, '70000.00')


def test_every_list_of_free_rooms_agrees(h):
    """Random bookings, groups and moves: the same number of free rooms wherever it is shown."""
    rnd = random.Random(4)
    for _ in range(6):
        group(h, rnd.randint(0, 6), rnd.randint(1, 4), rt=rnd.randint(0, 2), sea=rnd.randint(0, 1))
    for _ in range(6):
        make_res(h, nights=rnd.randint(1, 3), start=rnd.randint(0, 6), assign=False, status=rnd.choice(['PENDING', 'CONFIRMED']))
    for start in range(8):
        first, last = h['today'] + timedelta(start), h['today'] + timedelta(start + 2)
        shown = {a['room_type']['id']: a['available'] for a in h['api'].get(
            f'{API}/rooms/availability/', {'check_in': str(first), 'check_out': str(last)}).data['availability']}
        assert shown == {h[t].pk: free(h, t, start) for t in ('rt', 'sea')}, start


def test_a_stay_can_be_shortened_in_a_full_type(h):
    res = make_res(h, nights=3, assign=False)
    stay, _ = check_in_guest(res.pk, h['rooms'][0].pk, h['user'])
    group(h, sea=3)
    move_guest(stay.pk, h['seas'][0].pk, 'x', h['user'])   # the desk said: all the same
    r = h['api'].patch(f'{API}/reservations/{res.pk}/', {'check_out_date': str(h['today'] + timedelta(2))}, format='json')
    assert r.status_code == 200, r.data
    r = h['api'].patch(f'{API}/reservations/{res.pk}/', {'check_out_date': str(h['today'] + timedelta(3))}, format='json')
    assert r.status_code == 409, r.data
