"""A group keeps rooms of each type until its cut-off date: they are not for sale anywhere else."""
import random
from datetime import datetime, timedelta, timezone as tz
from decimal import Decimal as D
from unittest import mock

import pytest
from django.core.cache import cache

from apps.channels.models import Channel, PropertyChannel, RoomTypeMapping
from apps.channels.payloads import availability_payload
from apps.channels.services import handle_channel_webhook
from apps.frontdesk.models import WalkIn
from apps.rates.models import YieldRule
from apps.reservations.models import GroupBooking, GroupRoomHold, Reservation, ReservationRoom
from apps.reservations.services import AvailabilityService, mark_no_shows
from apps.rooms.models import Room, RoomType
from tests.money_helpers import client, make_hotel, make_res, user_for

pytestmark = pytest.mark.django_db
GROUPS, BOOK = '/api/v1/reservations/groups/', '/api/v1/reservations/bookings/'
ONE = '/api/v1/reservations/create/'


@pytest.fixture
def h():
    h = make_hotel('GR', rooms=5)
    h['sea'] = RoomType.objects.create(hotel=h['hotel'], name='Sea view', code='SEA', base_rate=200000)
    for i in range(2):
        Room.objects.create(hotel=h['hotel'], room_type=h['sea'], room_number=str(201 + i), status='VC')
    h['api'] = client(user_for(h['hotel'], 'MANAGER'))
    return h


def day(h, n):
    return h['today'] + timedelta(days=n)


def group(h, rooms=3, start=10, nights=3, cutoff=5, status=201, sea=0, **extra):
    kept = [{'room_type': h['rt'].pk, 'rooms': rooms}] + ([{'room_type': h['sea'].pk, 'rooms': sea}] if sea else [])
    resp = h['api'].post(GROUPS, {
        'name': 'Wedding', 'contact_name': 'Ann', 'check_in_date': str(day(h, start)), 'check_out_date': str(day(h, start + nights)),
        'cutoff_date': str(day(h, cutoff)) if cutoff is not None else None, 'rooms': kept, **extra}, format='json')
    assert resp.status_code == status, resp.data
    return resp.data


def pick(h, gid, n=1, start=10, nights=3, status=201, **room):
    resp = h['api'].post(BOOK, {
        'guest_id': h['guest'].pk, 'group_id': gid, 'check_in_date': str(day(h, start)),
        'check_out_date': str(day(h, start + nights)), 'rooms': [{'room_type_id': h['rt'].pk, **room}] * n}, format='json')
    assert resp.status_code == status, resp.data
    return resp.data


def book(h, start=10, nights=3):
    return h['api'].post(ONE, {'guest_id': h['guest'].pk, 'room_type_id': h['rt'].pk, 'check_in_date': str(day(h, start)),
                               'check_out_date': str(day(h, start + nights))}, format='json')


def free(h, start=10, nights=3, rt='rt', **kw):
    return AvailabilityService.room_type_free_count(h['hotel'].pk, h[rt].pk, day(h, start), day(h, start + nights), **kw)


def on_day(h, n):
    """The hotel's date n days from now."""
    noon = datetime.combine(day(h, n), datetime.min.time(), tz.utc) + timedelta(hours=9)
    return mock.patch('django.utils.timezone.now', return_value=noon)


class TestKept:
    def test_not_for_sale_anywhere_else(self, h):
        g = group(h, 3, sea=2)
        assert (g['hold_state'], g['rooms_blocked'], g['rooms_picked_up'], g['status']) == ('HOLDING', 5, 0, 'TENTATIVE')
        assert [(r['rooms'], r['picked_up'], r['left']) for r in g['rooms']] == [(3, 0, 3), (2, 0, 2)]
        assert free(h) == 2 and free(h, rt='sea') == 0
        assert free(h, start=8, nights=2) == 5 and free(h, start=13, nights=2) == 5   # before and after the group
        assert free(h, start=12, nights=3) == 2
        # rooms to choose from, with and without a room type
        rooms = AvailabilityService.get_available_rooms(h['hotel'].pk, h['rt'].pk, day(h, 10), day(h, 13), 99)
        assert rooms.count() == 2
        assert AvailabilityService.get_available_rooms(h['hotel'].pk, None, day(h, 10), day(h, 13), 99).count() == 2
        calendar = h['api'].get(f"/api/v1/reservations/availability-calendar/?start_date={day(h, 9)}&end_date={day(h, 11)}").data
        assert [(d['occupied'], d['held_for_groups'], d['available']) for d in calendar['calendar'].values()] == [(0, 0, 7), (0, 5, 2)]
        shown = h['api'].get(f'/api/v1/rooms/availability/?check_in={day(h, 10)}&check_out={day(h, 11)}').data['availability']
        assert [(a['held_for_groups'], a['available']) for a in shown] == [(2, 0), (3, 2)] or [
            (a['held_for_groups'], a['available']) for a in shown] == [(3, 2), (2, 0)]
        # the desk, a longer stay of somebody else and a walk-in
        assert [book(h).status_code for _ in range(3)] == [201, 201, 409]
        early = make_res(h, start=7, nights=3, assign=False)
        resp = h['api'].patch(f'/api/v1/reservations/{early.pk}/', {'check_out_date': str(day(h, 11))}, format='json')
        assert (resp.status_code, resp.data['code']) == (409, 'NO_AVAILABILITY')
        walk = WalkIn.objects.create(property=h['hotel'], first_name='A', last_name='B', phone='1', room_type=h['rt'],
                                     check_in_date=day(h, 10), check_out_date=day(h, 11), rate_per_night=1)
        assert h['api'].post(f'/api/v1/frontdesk/walk-ins/{walk.pk}/convert/').status_code == 409
        no_show = make_res(h, start=10, nights=1, status='NO_SHOW', assign=False)
        assert h['api'].post(f'/api/v1/reservations/{no_show.pk}/reinstate/').status_code == 409

    def test_the_refusal_says_why(self, h):
        group(h, rooms=3)
        assert [book(h).status_code for _ in range(2)] == [201, 201]
        assert 'are kept for a group.' in book(h).data['error']       # 2 sold, the last 3 kept
        group(h, rooms=1, start=30, cutoff=20)
        for _ in range(4):
            book(h, 30, 1)
        Reservation.objects.filter(check_in_date=day(h, 30)).update(check_out_date=day(h, 33))
        GroupBooking.objects.filter(check_in_date=day(h, 30)).update(status='CANCELLED')
        assert book(h, 30).status_code == 201
        assert book(h, 30).data['error'].startswith('No ')            # simply full

    def test_booking_sites(self, h):
        group(h, 4)
        site = PropertyChannel.objects.create(channel=Channel.objects.create(name='Site', code='S'), property=h['hotel'],
                                              property_code='1', is_active=True)
        RoomTypeMapping.objects.create(property_channel=site, room_type=h['rt'], channel_room_code='STD', channel_room_name='x')
        sent = availability_payload(site, day(h, 9), day(h, 13))['room_types'][0]['availability']
        assert [d['available'] for d in sent] == [5, 1, 1, 1, 5]

        def sold(number):
            return handle_channel_webhook(site, {'guest': {'first_name': 'O', 'last_name': 'T'}, 'reservation': {
                'id': number, 'room_type_code': 'STD', 'check_in': str(day(h, 10)), 'check_out': str(day(h, 11)), 'rate_per_night': 1}})
        assert sold('1')[1] == 'created' and sold('2')[1] == 'overbooked'

    def test_price_rule_counts_kept_rooms(self, h):
        YieldRule.objects.create(property=h['hotel'], name='Full', trigger_type='OCCUPANCY', min_threshold=40, adjustment_percent=10)
        assert book(h).data['total_amount'] == '300000.00'
        group(h, 3)
        assert book(h).data['total_amount'] == '330000.00'

    def test_until_the_cut_off_date_of_the_hotel(self, h):
        g = group(h, 3, cutoff=5)
        with on_day(h, 5):
            assert free(h) == 2
        with on_day(h, 6):
            assert free(h) == 5
            shown = h['api'].get(f"{GROUPS}{g['id']}/").data
            assert shown['hold_state'] == 'RELEASED' and shown['rooms'][0]['left'] == 0
        # 22:30 UTC is the next day in Zanzibar already
        late = datetime.combine(day(h, 5), datetime.min.time(), tz.utc) + timedelta(hours=22, minutes=30)
        with mock.patch('django.utils.timezone.now', return_value=late):
            assert free(h) == 5

    def test_cancelled_is_free_at_once(self, h):
        g = group(h, 5)
        pick(h, g['id'], 2)
        assert free(h) == 0
        resp = h['api'].post(f"{GROUPS}{g['id']}/cancel/")
        assert resp.status_code == 200 and resp.data['hold_state'] == 'CANCELLED' and resp.data['cancelled'] == 0
        assert free(h) == 3 and Reservation.objects.filter(status='PENDING').count() == 2   # bookings stay
        assert h['api'].post(f"{GROUPS}{g['id']}/cancel/").status_code == 400
        assert pick(h, g['id'], status=400)['code'] == 'GROUP_CANCELLED'
        resp = h['api'].patch(f"{GROUPS}{g['id']}/", {'rooms': [{'room_type': h['rt'].pk, 'rooms': 1}]}, format='json')
        assert resp.status_code == 400

    def test_cancel_with_its_bookings(self, h):
        g = group(h, 3)
        pick(h, g['id'], 3)
        Reservation.objects.filter(pk=Reservation.objects.first().pk).update(status='CHECKED_IN')
        resp = h['api'].post(f"{GROUPS}{g['id']}/cancel/", {'cancel_bookings': True}, format='json')
        assert resp.data['cancelled'] == 2 and len(resp.data['kept']) == 1 and free(h) == 4

    def test_old_groups_keep_nothing(self, h):
        old = GroupBooking.objects.create(
            hotel=h['hotel'], name='Old', code='OLD1', contact_name='c', check_in_date=day(h, 10), check_out_date=day(h, 13),
            rooms_blocked=5, rooms_picked_up=2, status='CONFIRMED')
        assert free(h) == 5
        shown = h['api'].get(f'{GROUPS}{old.pk}/').data
        assert (shown['hold_state'], shown['rooms'], shown['rooms_blocked'], shown['rooms_picked_up']) == ('NO_ROOMS', [], 5, 2)
        assert h['api'].post(f'{GROUPS}{old.pk}/pickup/', {'rooms_picked_up': 3}, format='json').data['rooms_picked_up'] == 3
        resp = h['api'].patch(f'{GROUPS}{old.pk}/', {'rooms': [{'room_type': h['rt'].pk, 'rooms': 2}]}, format='json')
        assert resp.status_code == 200 and (resp.data['hold_state'], resp.data['rooms_blocked']) == ('HOLDING', 2) and free(h) == 3
        assert h['api'].post(f'{GROUPS}{old.pk}/pickup/', {'rooms_picked_up': 1}, format='json').data['code'] == 'COUNTED'
        assert h['api'].get(f'{GROUPS}{old.pk}/').data['rooms_picked_up'] == 0


class TestEntering:
    def test_not_more_than_is_free(self, h):
        book(h, start=11, nights=1)
        refused = group(h, 5, status=409)
        assert (refused['code'], refused['available'], refused['room_type_name']) == ('NO_AVAILABILITY', 4, 'Standard')
        assert not GroupBooking.objects.exists() and not GroupRoomHold.objects.exists()
        group(h, 4)
        assert group(h, 1, start=11, nights=1, status=409)['available'] == 0
        assert group(h, 1, start=13, nights=1)['hold_state'] == 'HOLDING'

    def test_rules_of_the_form(self, h):
        assert group(h, 2, cutoff=None, status=400)['code'] == 'CUTOFF_REQUIRED'
        group(h, 2, cutoff=-1, status=400)
        group(h, 2, cutoff=11, status=400)   # after the arrival
        group(h, 0, status=400)
        assert not GroupBooking.objects.exists()
        other = make_hotel('OT')
        resp = h['api'].post(GROUPS, {'name': 'x', 'contact_name': 'c', 'check_in_date': str(day(h, 10)), 'check_out_date': str(day(h, 12)),
                                      'cutoff_date': str(day(h, 5)), 'rooms': [{'room_type': other['rt'].pk, 'rooms': 1}]}, format='json')
        assert resp.status_code == 404 and not GroupBooking.objects.exists()

    def test_sent_twice_is_one(self, h):
        a, b = group(h, 2, idempotency_key='group-key-1'), None
        b = group(h, 2, idempotency_key='group-key-1', status=200)
        assert a['id'] == b['id'] and GroupBooking.objects.count() == 1

    def test_confirmed_may_keep_without_an_end(self, h):
        g = group(h, 2)
        url = f"{GROUPS}{g['id']}/"
        assert h['api'].patch(url, {'cutoff_date': None}, format='json').data['code'] == 'CUTOFF_REQUIRED'
        assert h['api'].post(f'{url}confirm/').data['status'] == 'CONFIRMED'
        assert h['api'].patch(url, {'cutoff_date': None}, format='json').status_code == 200
        with on_day(h, 11):
            assert free(h, start=11, nights=1) == 3

    def test_changing_it(self, h):
        g = group(h, 2)
        url = f"{GROUPS}{g['id']}/"
        [book(h) for _ in range(3)]
        more = h['api'].patch(url, {'rooms': [{'room_type': h['rt'].pk, 'rooms': 3}]}, format='json')
        assert (more.status_code, more.data['available']) == (409, 2) and GroupRoomHold.objects.get().rooms == 2
        # other dates: free there, then not free
        assert h['api'].patch(url, {'check_in_date': str(day(h, 20)), 'check_out_date': str(day(h, 22))}, format='json').status_code == 200
        assert free(h) == 2 and free(h, start=20, nights=1) == 3
        book(h)
        resp = h['api'].patch(url, {'check_in_date': str(day(h, 10)), 'check_out_date': str(day(h, 13))}, format='json')
        assert resp.status_code == 409 and free(h, start=20, nights=1) == 3
        # a room is broken: fewer can be kept although there are too few for what is kept
        Room.objects.filter(room_type=h['rt']).update(status='OOO')
        assert h['api'].patch(url, {'rooms': [{'room_type': h['rt'].pk, 'rooms': 1}]}, format='json').status_code == 200
        assert h['api'].patch(url, {'rooms': [{'room_type': h['rt'].pk, 'rooms': 2}]}, format='json').status_code == 409

    def test_a_released_group_can_keep_again_only_what_is_free(self, h):
        g = group(h, 4, cutoff=5)
        with on_day(h, 6):
            [book(h) for _ in range(2)]
            resp = h['api'].patch(f"{GROUPS}{g['id']}/", {'cutoff_date': str(day(h, 8))}, format='json')
            assert (resp.status_code, resp.data['available']) == (409, 3)
            resp = h['api'].patch(f"{GROUPS}{g['id']}/", {'cutoff_date': str(day(h, 8)),
                                                        'rooms': [{'room_type': h['rt'].pk, 'rooms': 3}]}, format='json')
            assert resp.status_code == 200 and free(h) == 0


class TestPickingUp:
    def test_uses_what_is_kept(self, h):
        g = group(h, 3, group_rate='80000')
        [book(h) for _ in range(2)]
        assert free(h) == 0
        data = pick(h, g['id'], 2, guest_name='Neema Ali')
        assert data['booking']['group']['id'] == g['id'] and data['reservations'][0]['total_amount'] == '240000.00'
        assert free(h) == 0
        shown = h['api'].get(f"{GROUPS}{g['id']}/").data
        assert (shown['rooms_picked_up'], shown['pickup_percentage'], shown['rooms'][0]['left']) == (2, 66.67, 1)
        assert h['api'].get(f"/api/v1/reservations/?group={g['id']}").data['count'] == 2
        # the third is the last; nothing else is free
        pick(h, g['id'], 2, status=409)
        pick(h, g['id'], 1, room_rate='90000')
        assert pick(h, g['id'], 1, status=409)['code'] == 'NO_AVAILABILITY'

    def test_more_than_kept_when_others_are_free(self, h):
        g = group(h, 1)
        pick(h, g['id'], 3)
        assert free(h) == 2 and h['api'].get(f"{GROUPS}{g['id']}/").data['rooms'][0]['left'] == 0

    def test_cancelled_goes_back_to_the_group(self, h):
        g = group(h, 2)
        room = pick(h, g['id'])['id']
        h['api'].post(f'/api/v1/reservations/{room}/cancel/')
        assert free(h) == 3 and h['api'].get(f"{GROUPS}{g['id']}/").data['rooms'][0]['left'] == 2
        with on_day(h, 6):   # after the cut-off date it is for sale
            assert free(h) == 5

    def test_a_guest_who_did_not_come_or_left_gives_nothing_back(self, h):
        g = group(h, 2, start=0, cutoff=0)
        first, second = [r['id'] for r in pick(h, g['id'], 2, start=0)['reservations']]
        mark_no_shows(h['hotel'], h['today'])
        assert free(h, start=0) == 5
        Reservation.objects.filter(pk=second).update(status='CHECKED_OUT')
        assert free(h, start=0) == 5

    def test_part_of_the_nights(self, h):
        g = group(h, 2)
        pick(h, g['id'], 1, start=10, nights=1)
        assert [free(h, start=n, nights=1) for n in (10, 11, 12)] == [3, 3, 3]
        [book(h) for _ in range(3)]
        # one night longer than the group: that night must be free for everybody
        pick(h, g['id'], 1, start=12, nights=2)
        res = Reservation.objects.filter(group__isnull=False).order_by('pk').first()
        url = f'/api/v1/reservations/{res.pk}/'
        assert h['api'].patch(url, {'check_out_date': str(day(h, 13))}, format='json').status_code == 200
        assert h['api'].patch(url, {'check_out_date': str(day(h, 14))}, format='json').status_code == 200
        assert free(h, start=13, nights=1) == 3

    def test_group_with_bookings_is_not_deleted(self, h):
        g = group(h, 2)
        pick(h, g['id'])
        assert h['api'].delete(f"{GROUPS}{g['id']}/").status_code == 400 and GroupBooking.objects.count() == 1
        assert h['api'].delete(f"{GROUPS}{group(h, 1)['id']}/").status_code == 204

    def test_other_hotel(self, h):
        g = group(h, 2)
        o = make_hotel('OT')
        o['api'] = client(user_for(o['hotel'], 'MANAGER'))
        assert pick(o, g['id'], status=404) and o['api'].get(f"/api/v1/reservations/?group={g['id']}").data['count'] == 0
        assert free(o) == 3


# ── everything together, checked against a plain recount ──────────────────────

def recount(hotel, rt, night, today, without_group=None):
    """Free rooms of one night, counted the slow way: room by room, group by group."""
    rooms = [r for r in Room.objects.filter(hotel=hotel, room_type=rt) if r.is_active and r.status not in ('OOO', 'OOS')]
    sleeping, picked = 0, {}
    for line in ReservationRoom.objects.filter(room_type=rt).select_related('reservation'):
        res = line.reservation
        if res.hotel_id == hotel.pk and res.check_in_date <= night < res.check_out_date:
            sleeping += res.status in ('PENDING', 'CONFIRMED', 'CHECKED_IN')
            if res.status in ('PENDING', 'CONFIRMED', 'CHECKED_IN', 'CHECKED_OUT', 'NO_SHOW'):
                picked[res.group_id] = picked.get(res.group_id, 0) + 1
    kept = 0
    for g in GroupBooking.objects.filter(hotel=hotel):
        if g.pk != without_group and g.status != 'CANCELLED' and g.check_in_date <= night < g.check_out_date \
                and (g.cutoff_date is None or today <= g.cutoff_date):
            for hold in g.holds.filter(room_type=rt):
                kept += max(hold.rooms - picked.get(g.pk, 0), 0)
    return len(rooms) - sleeping - kept


@pytest.mark.parametrize('seed', range(6))
def test_random_days_at_the_desk(h, seed):
    """Whatever is done in whatever order: no night is sold twice, and nothing is refused that was free."""
    dice = random.Random(seed)
    site = PropertyChannel.objects.create(channel=Channel.objects.create(name='Site', code='S'), property=h['hotel'],
                                          property_code='1', is_active=True)
    RoomTypeMapping.objects.create(property_channel=site, room_type=h['rt'], channel_room_code='STD', channel_room_name='x')
    api, nights = h['api'], [day(h, 10 + i) for i in range(8)]
    now = 0
    counts = {'yes': 0, 'no': 0}

    def left(a, n, **kw):
        return min(recount(h['hotel'], h['rt'], day(h, a + i), day(h, now), **kw) for i in range(n))

    def expect(resp, possible):
        assert (resp.status_code < 300) == possible, (resp.status_code, resp.data, possible)
        counts['yes' if possible else 'no'] += 1

    for _step in range(90):
        cache.clear()   # the limit of requests per minute
        if dice.random() < .06 and now < 9:
            now += 1
        a, n = 10 + dice.randrange(6), 1 + dice.randrange(3)
        dates = {'check_in_date': str(day(h, a)), 'check_out_date': str(day(h, a + n))}
        groups = list(GroupBooking.objects.exclude(status='CANCELLED'))
        bookings = list(Reservation.objects.filter(status__in=['PENDING', 'CONFIRMED']))
        what = dice.choice(['book', 'several', 'group', 'group', 'pick', 'pick', 'cancel', 'dates', 'change', 'drop', 'no_show', 'back'])
        with on_day(h, now):
            if what == 'book':
                possible = left(a, n) >= 1
                expect(api.post(ONE, {'guest_id': h['guest'].pk, 'room_type_id': h['rt'].pk, **dates}, format='json'), possible)
            elif what == 'several' or what == 'pick' and groups:
                k = 1 + dice.randrange(3)
                g = dice.choice(groups) if what == 'pick' else None
                possible = left(a, n, without_group=g.pk if g else None) >= k
                expect(api.post(BOOK, {'guest_id': h['guest'].pk, **dates, 'rooms': [{'room_type_id': h['rt'].pk}] * k,
                                       **({'group_id': g.pk} if g else {})}, format='json'), possible)
            elif what == 'group':
                k, cut = 1 + dice.randrange(4), dice.randrange(now, a + 1)
                possible = left(a, n) >= k
                expect(api.post(GROUPS, {'name': 'G', 'contact_name': 'c', **dates, 'cutoff_date': str(day(h, cut)),
                                         'rooms': [{'room_type': h['rt'].pk, 'rooms': k}]}, format='json'), possible)
            elif what == 'change' and groups:
                g, k = dice.choice(groups), dice.randrange(1, 5)
                before = GroupRoomHold.objects.get(group=g).rooms
                resp = api.patch(f'{GROUPS}{g.pk}/', {'rooms': [{'room_type': h['rt'].pk, 'rooms': k}]}, format='json')
                assert resp.status_code in ((200,) if k <= before else (200, 409)), resp.data
            elif what == 'drop' and groups:
                assert api.post(f'{GROUPS}{dice.choice(groups).pk}/cancel/', {'cancel_bookings': dice.random() < .3},
                                format='json').status_code == 200
            elif what == 'cancel' and bookings:
                assert api.post(f'/api/v1/reservations/{dice.choice(bookings).pk}/cancel/').status_code == 200
            elif what == 'no_show' and bookings:
                assert api.post(f'/api/v1/reservations/{dice.choice(bookings).pk}/no-show/').status_code == 200
            elif what == 'back':
                res = Reservation.objects.filter(status='NO_SHOW').order_by('?').first()
                if res:
                    api.post(f'/api/v1/reservations/{res.pk}/reinstate/')
            elif what == 'dates' and bookings:
                api.patch(f'/api/v1/reservations/{dice.choice(bookings).pk}/', dates, format='json')

            truth = [recount(h['hotel'], h['rt'], night, day(h, now)) for night in nights]
            assert min(truth) >= 0, (what, truth)   # no night is sold or kept twice
            assert [free(h, start=10 + i, nights=1) for i in range(8)] == truth, what
            sent = availability_payload(site, nights[0], nights[-1])['room_types'][0]['availability']
            assert [d['available'] for d in sent] == truth
            calendar = AvailabilityService.get_availability_calendar(h['hotel'].pk, h['rt'].pk, nights[0], nights[-1] + timedelta(days=1))
            assert [d['available'] for d in calendar.values()] == truth
    assert counts['yes'] > 5 and counts['no'] > 3, counts
    assert D(0) <= sum(r.total_amount for r in Reservation.objects.all())
