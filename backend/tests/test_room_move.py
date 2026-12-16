"""Moving a guest to another room: the price, the rooms that are free, and what follows the guest."""
from datetime import timedelta
from decimal import Decimal as D

import pytest

from apps.billing.models import Folio, FolioCharge
from apps.billing.services import post_audit_night
from apps.frontdesk.models import CheckIn, RoomMove
from apps.frontdesk.services import FrontDeskError, check_in_guest, free_rooms, move_choices, move_guest, room_blocker
from apps.housekeeping.models import HousekeepingTask
from apps.pos.models import Outlet, POSOrder
from apps.reservations.pricing import change_dates, night_rate
from apps.reservations.services import AvailabilityService
from apps.rooms.models import Room, RoomBlock, RoomType
from tests.money_helpers import client, make_hotel, make_res, user_for

pytestmark = pytest.mark.django_db
URL = '/api/v1/frontdesk/room-move/'


@pytest.fixture
def h():
    h = make_hotel(tax='18')
    h['suite'] = RoomType.objects.create(hotel=h['hotel'], name='Suite', code='SUI', base_rate=250000)
    h['suites'] = [Room.objects.create(hotel=h['hotel'], room_type=h['suite'], room_number=str(201 + i), status='VC')
                   for i in range(2)]
    h['user'] = user_for(h['hotel'], 'FRONT_DESK')
    return h


@pytest.fixture
def c(h):
    return client(h['user'])


def stay_in(h, nights=3, **kw):
    res = make_res(h, nights=nights, assign=False, **kw)
    stay, _folio = check_in_guest(res.pk, h['rooms'][0].pk, h['user'])
    return stay


def room_charges(stay):
    return [(x.charge_date, x.unit_price) for x in FolioCharge.objects.filter(
        folio__reservation=stay.reservation).order_by('charge_date')]


def move(c, stay, room, **extra):
    return c.post(URL, {'check_in_id': stay.pk, 'new_room_id': room.pk, 'reason': 'Air conditioner broken', **extra},
                  format='json')


def test_choices_show_the_price_truthfully(h, c):
    stay = stay_in(h)
    r = c.get(URL, {'reservation': stay.reservation_id})
    assert r.status_code == 200, r.data
    # tonight is on the bill since check-in: two nights are left
    assert [n['date'] for n in r.data['nights']] == [h['today'] + timedelta(1), h['today'] + timedelta(2)]
    assert r.data['price_now'] == {'total': '200000.00', 'total_with_tax': '236000.00'}
    types = {x['name']: x for x in r.data['types']}
    assert types['Suite']['new_price'] == {'total': '500000.00', 'total_with_tax': '590000.00'}
    assert types['Standard']['new_price'] is None   # the same type: nothing to choose
    assert [x['room_number'] for x in r.data['rooms']] == ['102', '103', '201', '202']
    assert not RoomMove.objects.exists()


def test_keeping_the_price(h, c):
    stay = stay_in(h)
    r = move(c, stay, h['suites'][0])
    assert r.status_code == 200, r.data
    stay.refresh_from_db()
    line = stay.reservation.rooms.get()
    assert stay.room == line.room == h['suites'][0]
    assert (line.room_type, line.priced_as, line.total_rate) == (h['suite'], h['rt'], D('300000'))
    for i in range(3):
        post_audit_night(stay.reservation, h['today'] + timedelta(i))
    assert [price for _day, price in room_charges(stay)] == [D('100000')] * 3
    m = RoomMove.objects.get()
    assert (m.new_price, m.price_before, m.price_after, m.moved_by) == (False, D('200000'), D('200000'), h['user'])


def test_new_price_counts_from_the_first_night_not_on_the_bill(h, c):
    stay = stay_in(h)
    assert move(c, stay, h['suites'][0], new_price=True, expected_total='500000').status_code == 200
    line = stay.reservation.rooms.get()
    assert line.total_rate == D('600000') and line.priced_as is None
    stay.reservation.refresh_from_db()
    assert stay.reservation.total_amount == D('600000')
    for i in range(3):
        for _twice in range(2):   # the audit never charges a night twice
            post_audit_night(stay.reservation, h['today'] + timedelta(i))
    assert room_charges(stay) == [(h['today'] + timedelta(i), D(p)) for i, p in enumerate((100000, 250000, 250000))]


def test_a_night_the_audit_missed_keeps_the_price_of_the_old_room(h, c):
    """The guest slept two nights, only the first is on the bill, and he moves today."""
    stay = stay_in(h, nights=4)
    back = timedelta(days=2)
    res = stay.reservation
    res.check_in_date -= back
    res.check_out_date -= back
    res.save()
    CheckIn.objects.filter(pk=stay.pk).update(check_in_time=stay.check_in_time - back)
    charge = FolioCharge.objects.get()
    FolioCharge.objects.filter(pk=charge.pk).update(
        charge_date=res.check_in_date, reference=charge.reference.replace(str(h['today']), str(res.check_in_date)))
    assert move(c, stay, h['suites'][0], new_price=True).status_code == 200
    for i in range(4):
        post_audit_night(res, res.check_in_date + timedelta(i))
    assert [p for _d, p in room_charges(stay)] == [D('100000'), D('100000'), D('250000'), D('250000')]


def test_changed_price_is_shown_before_it_is_taken(h, c):
    stay = stay_in(h)
    r = move(c, stay, h['suites'][0], new_price=True, expected_total='480000')
    assert r.status_code == 409 and r.data['code'] == 'PRICE_CHANGED' and r.data['total'] == '500000.00'
    stay.refresh_from_db()
    assert stay.room == h['rooms'][0] and stay.reservation.rooms.get().room_type == h['rt']


def test_new_price_without_a_price_changes_nothing(h, c):
    RoomType.objects.filter(pk=h['suite'].pk).update(base_rate=0)
    stay = stay_in(h)
    types = {x['name']: x for x in c.get(URL, {'reservation': stay.reservation_id}).data['types']}
    assert types['Suite']['new_price'] is None and types['Suite']['no_price']
    assert move(c, stay, h['suites'][0], new_price=True).data['code'] == 'NO_PRICE'
    assert not RoomMove.objects.exists()
    assert move(c, stay, h['suites'][0]).status_code == 200


def test_longer_stay_after_a_move_at_the_old_price(h, c):
    stay = stay_in(h, nights=1, rate=100000)
    line = stay.reservation.rooms.get()
    from apps.reservations.pricing import reprice_nights
    reprice_nights(line, {})   # a booking priced night by night
    move(c, stay, h['suites'][0])
    res = stay.reservation
    res.refresh_from_db()
    res.check_out_date += timedelta(1)
    res.save()
    change_dates(res)
    assert night_rate(res.rooms.get(), h['today'] + timedelta(1)) == D('100000')
    # back in a room of the first type: an ordinary booking again
    stay.refresh_from_db()
    assert move(c, stay, h['rooms'][1]).status_code == 200
    line = res.rooms.get()
    assert (line.room_type, line.priced_as) == (h['rt'], None)
    assert RoomMove.objects.first().new_price is None


def test_rooms_are_counted_by_the_room_the_guest_is_in(h, c):
    stay = stay_in(h)
    tomorrow = h['today'] + timedelta(1)

    def free(room_type):
        return AvailabilityService.room_type_free_count(h['hotel'].pk, room_type.pk, tomorrow, tomorrow + timedelta(1))
    assert (free(h['rt']), free(h['suite'])) == (2, 2)
    move(c, stay, h['suites'][0])
    assert (free(h['rt']), free(h['suite'])) == (3, 1)


def test_sold_out_type_is_a_question(h, c):
    stay = stay_in(h)
    for _ in range(2):   # both suites are booked from tomorrow, without a room number
        res = make_res(h, start=1, assign=False)
        res.rooms.update(room_type=h['suite'])
    assert {x['name']: x['sold_out'] for x in move_choices(stay.reservation)['types']} == {
        'Standard': False, 'Suite': True}
    r = move(c, stay, h['suites'][0], sold_out_ok=False)
    assert r.status_code == 409 and r.data['code'] == 'TYPE_SOLD_OUT'
    assert move(c, stay, h['suites'][0], sold_out_ok=True).status_code == 200


def test_old_room_is_dirty_and_cleaning_is_asked_for(h, c):
    stay = stay_in(h)
    move(c, stay, h['rooms'][1])
    old, new = Room.objects.get(pk=h['rooms'][0].pk), Room.objects.get(pk=h['rooms'][1].pk)
    assert (old.status, old.fo_status, new.status, new.fo_status) == ('VD', 'VACANT', 'OC', 'OCCUPIED')
    task = HousekeepingTask.objects.get()
    assert task.room == old and '102' in task.notes


def test_bill_and_restaurant_orders_stay_with_the_guest(h, c):
    stay = stay_in(h)
    folio = Folio.objects.get()
    outlet = Outlet.objects.create(property=h['hotel'], name='Bar', code='BAR')
    mine = POSOrder.objects.create(outlet=outlet, order_number='1', room_number='101', total=5000)
    other = POSOrder.objects.create(outlet=outlet, order_number='2', room_number='102', total=5000)
    paid = POSOrder.objects.create(outlet=outlet, order_number='3', room_number='101', total=5000, status='CLOSED')
    move(c, stay, h['rooms'][1])
    for o in (mine, other, paid):
        o.refresh_from_db()
    assert (mine.check_in, mine.room_number) == (stay, '102')
    assert other.check_in is None and paid.room_number == '101'
    bill = c.get(f'/api/v1/reservations/{stay.reservation_id}/checkout/').data
    assert bill['folio_id'] == folio.pk and mine.pk in [o['id'] for o in bill['open_orders']]


def test_pressed_twice(h, c):
    stay = stay_in(h)
    first = move(c, stay, h['rooms'][1], idempotency_key='move-key-1')
    again = move(c, stay, h['rooms'][1], idempotency_key='move-key-1')
    assert again.status_code == 200 and again.data['replayed'] and again.data['id'] == first.data['id']
    assert RoomMove.objects.count() == 1
    assert move(c, stay, h['rooms'][1]).status_code == 400   # without a key: refused, as before


def test_history(h, c):
    stay = stay_in(h)
    move(c, stay, h['rooms'][1])
    r = c.get('/api/v1/frontdesk/room-moves/', {'check_in__reservation': stay.reservation_id})
    row = r.data['results'][0]
    assert (row['from_room_number'], row['to_room_number'], row['reason']) == ('101', '102', 'Air conditioner broken')
    assert row['confirmation_number'] == stay.reservation.confirmation_number
    other = make_res(h, assign=False)
    assert not c.get('/api/v1/frontdesk/room-moves/', {'check_in__reservation': other.pk}).data['results']


def test_another_hotels_guest(h, c):
    other = make_hotel('OTH')
    res = make_res(other)
    stay, _ = check_in_guest(res.pk, other['rooms'][0].pk, None)
    assert c.get(URL, {'reservation': res.pk}).status_code == 404
    assert move(c, stay, h['rooms'][1]).status_code == 404
    assert c.get(URL).status_code == 404 and c.get(URL, {'reservation': 'x'}).status_code == 400
    assert c.get(URL, {'room': stay.room_id}).status_code == 404


def test_check_in_to_another_type_keeps_the_price_and_counts_the_room(h):
    res = make_res(h, assign=False)
    stay, _ = check_in_guest(res.pk, h['suites'][0].pk, h['user'])
    line = res.rooms.get()
    assert (line.room_type, line.priced_as, line.total_rate) == (h['suite'], h['rt'], D('200000'))
    assert room_charges(stay)[0][1] == D('100000')


def test_free_rooms_follow_the_rules_of_one_room(h):
    """free_rooms (all at once) and room_blocker (one by one) must never disagree."""
    hotel, today = h['hotel'], h['today']
    for i in range(12):
        h['rooms'].append(Room.objects.create(hotel=hotel, room_type=h['rt'], room_number=str(300 + i), status='VC'))
    rooms = h['rooms']
    stay = stay_in(h)
    move_guest(stay.pk, rooms[1].pk, 'x', h['user'])                        # 0 is free again, 1 is taken
    Room.objects.filter(pk=rooms[1].pk).update(status='VC', fo_status='VACANT')
    for i, (field, value) in enumerate([('status', 'OOO'), ('status', 'OD'), ('fo_status', 'BLOCKED'),
                                        ('is_active', False)], start=2):
        Room.objects.filter(pk=rooms[i].pk).update(**{field: value})
    make_res(h, start=1, rooms=(6,))
    make_res(h, start=5, rooms=(7,))
    make_res(h, start=-3, nights=2, rooms=(8,))
    make_res(h, start=1, rooms=(9,), status='CANCELLED')
    RoomBlock.objects.create(room=rooms[10], start_date=today, end_date=today, reason='MAINTENANCE')
    RoomBlock.objects.create(room=rooms[11], start_date=today + timedelta(4), end_date=today + timedelta(5),
                             reason='MAINTENANCE')
    group = make_res(h, rooms=(12, 13), status='CHECKED_IN')                # 13 has no check-in record of its own
    CheckIn.objects.create(reservation=group, room=rooms[12], guest=group.guest, registration_number='G',
                           expected_check_out=group.check_out_date)
    for until in (today, today + timedelta(1), today + timedelta(3), today + timedelta(9)):
        one_by_one = {r.room_number for r in Room.objects.filter(hotel=hotel) if room_blocker(r, until=until) is None}
        assert {r.room_number for r in free_rooms(hotel, until)} == one_by_one
        mine = stay.reservation
        assert {r.room_number for r in free_rooms(hotel, until, mine)} <= {
            r.room_number for r in Room.objects.filter(hotel=hotel) if room_blocker(r, mine, until) is None}
    assert {'101', '308'} & one_by_one   # some were free at all


def test_moved_by_somebody_without_the_permission(h):
    stay = stay_in(h)
    weak = client(user_for(h['hotel'], 'FRONT_DESK', perms=['frontdesk.view']))
    assert weak.get(URL, {'reservation': stay.reservation_id}).status_code == 403
    assert move(weak, stay, h['rooms'][1]).status_code == 403


def test_two_moves_into_one_room(h):
    a = stay_in(h)
    res = make_res(h, assign=False)
    b, _ = check_in_guest(res.pk, h['rooms'][1].pk, h['user'])
    move_guest(a.pk, h['rooms'][2].pk, 'x', h['user'])
    with pytest.raises(FrontDeskError):
        move_guest(b.pk, h['rooms'][2].pk, 'x', h['user'])


def test_the_room_page_finds_the_guest_by_the_room(h, c):
    stay = stay_in(h)
    r = c.get(URL, {'room': h['rooms'][0].pk})
    assert (r.status_code, r.data['check_in_id'], r.data['guest_name']) == (200, stay.pk, stay.guest.full_name)
    assert c.get(URL, {'room': h['rooms'][1].pk}).status_code == 404
