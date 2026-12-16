"""Where bookings of several rooms, groups, walk-ins, room moves, points and prices meet."""
import random
from datetime import timedelta
from decimal import Decimal as D

import pytest

from apps.billing.exchange import folio_due
from apps.billing.models import Folio, Payment
from apps.core.business_date import property_today
from apps.frontdesk.models import CheckIn
from apps.frontdesk.services import check_in_guest, check_out_guest, move_guest
from apps.guests.models import Guest, LoyaltyProgram
from apps.properties.currency import CurrencyRefused, check_change
from apps.rates.models import DateRate, RatePlan, RoomRate
from apps.reservations.models import Booking, GroupBooking, GroupRoomHold, Reservation
from apps.reservations.services import AvailabilityService, mark_no_shows
from apps.rooms.models import Room, RoomType
from tests.money_helpers import charge, client, make_folio, make_hotel, make_res, user_for
from tests.poslink_helpers import Connected, link_on  # noqa: F401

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
    Folio.objects.filter(pk=extra.pk).update(open_date=h['today'])   # the hotel's day, also after midnight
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


def zanzibar(h):
    """VAT 15 %, and a tax per adult and night in dollars at the hotel's rate."""
    from apps.properties.models import TaxConfiguration
    from apps.billing.exchange import set_rate
    set_rate(h['hotel'], second_currency='USD', unit_currency='USD', rate=D('2615'), user=h['user'])
    TaxConfiguration.objects.create(property=h['hotel'], name='VAT', code='VAT', rate=15, is_percentage=True,
                                    applies_to_room=True, applies_to_services=True)
    TaxConfiguration.objects.create(property=h['hotel'], name='Infrastructure', code='INFRA', rate=5, is_percentage=False,
                                    per_person=True, currency='USD', applies_to_room=True, applies_to_services=False)


def at_day(h, n):
    from datetime import datetime, timezone as tz
    from unittest import mock
    noon = datetime.combine(h['today'] + timedelta(days=n), datetime.min.time(), tz.utc) + timedelta(hours=9)
    return mock.patch('django.utils.timezone.now', return_value=noon)


@pytest.mark.parametrize('seed', range(6))
def test_the_bill_is_what_the_desk_said(h, seed):
    """Walk-in and move prices with tax = what ends up on the bill, also with a tax per person and season prices."""
    from apps.billing.services import post_audit_night
    rnd = random.Random(seed)
    zanzibar(h)
    for n in range(8):
        for t in ('rt', 'sea'):
            if rnd.random() < .5:
                DateRate.objects.create(room_type=h[t], date=h['today'] + timedelta(n), rate=rnd.randint(30000, 300000))
    nights, adults, children = rnd.randint(2, 5), rnd.randint(1, 3), rnd.randint(0, 2)
    rate = rnd.choice([None, '77777'])
    q = {'nights': nights, 'adults': adults, 'children': children, **({'rate': rate} if rate else {})}
    shown = next(x for x in h['api'].get(f'{API}/frontdesk/walk-ins/check-in/', q).data['types'] if x['id'] == h['rt'].pk)
    usd = rnd.random() < .5
    pay = {'amount': shown['second_currency']['balance'], 'currency': 'USD', 'rate_id': shown['second_currency']['rate_id']} \
        if usd else {'amount': shown['price']['total']}
    r = h['api'].post(f'{API}/frontdesk/walk-ins/check-in/', {
        **q, 'guest': {'first_name': 'W', 'last_name': 'I', 'phone': '0712345678'}, 'room_id': shown['rooms'][0]['id'],
        'expected_total': shown['price']['total'], 'payment': {**pay, 'payment_method': 'CASH'}}, format='json')
    assert r.status_code == 201, r.data
    res, total = Reservation.objects.get(), D(shown['price']['total'])
    moved = rnd.randint(0, nights - 1)
    keep = rnd.random() < .4
    for n in range(nights):
        with at_day(h, n):
            if n == moved:
                c = h['api'].get(f'{API}/frontdesk/room-move/', {'reservation': res.pk}).data
                sea = next(x for x in c['types'] if x['id'] == h['sea'].pk)
                new = not keep and sea['new_price']
                r = h['api'].post(f'{API}/frontdesk/room-move/', {
                    'check_in_id': c['check_in_id'], 'new_room_id': h['seas'][0].pk, 'reason': 'x', 'new_price': bool(new),
                    **({'expected_total': new['total']} if new else {})}, format='json')
                assert r.status_code == 200, r.data
                if new:
                    total += D(new['total_with_tax']) - D(c['price_now']['total_with_tax'])
            post_audit_night(Reservation.objects.get(), h['today'] + timedelta(n))
    folio = Folio.objects.get()
    assert folio.total_charges + folio.total_taxes == total
    assert folio.total_payments == D(shown['price']['total'])


@pytest.mark.parametrize('seed', range(8))
def test_paying_all_rooms_bit_by_bit(h, seed):
    """Cash, dollars and a company, on bills with restaurant charges, discounts and advances: nothing lost, nothing twice."""
    from apps.billing.exchange import current_rate, folio_due
    from apps.billing.models import CompanyAccount
    from apps.guests.models import Company
    rnd = random.Random(seed)
    zanzibar(h)
    company = CompanyAccount.objects.create(property=h['hotel'], company=Company.objects.create(name='Tours', code='T'),
                                            credit_limit=200000)
    rooms = book(h, *['rt'] * 3, 'sea', nights=3)
    for res, room in zip(rooms, [*h['rooms'][:3], h['seas'][0]]):
        check_in_guest(res.pk, room.pk, h['user'])
    folios = list(Folio.objects.order_by('pk'))
    for folio in folios:
        if rnd.random() < .7:
            charge(folio, rnd.randint(100, 90000), 'FOOD', 'FOOD')
        if rnd.random() < .5:
            r = h['api'].post(f'{API}/billing/folios/{folio.pk}/discounts/', {
                'discount_type': 'PERCENT', 'value': str(rnd.randint(1, 30)), 'reason': 'x'}, format='json')
            assert r.status_code in (200, 201), r.data
        if rnd.random() < .3:
            h['api'].post(f'{API}/billing/folios/{folio.pk}/payments/', {'amount': '999999', 'payment_method': 'CASH'}, format='json')
    url = f'{API}/billing/bookings/{rooms[0].booking_id}/payments/'

    def due():
        return [folio_due(Folio.objects.get(pk=f.pk)) for f in folios]

    def owed():
        return sum(Folio.objects.get(pk=f.pk).balance for f in folios)   # to the cent
    advance = [min(x, 0) for x in due()]
    for step in range(30):
        o = h['api'].get(url).data
        open_now = D(o['amount_due'])
        assert open_now == sum(x for x in due() if x > 0)
        if not open_now:
            break
        kind = rnd.choice(['cash', 'usd', 'company'])
        before = owed()
        if kind == 'usd':
            second = D(o['second_currency']['balance'])
            amount = second if rnd.random() < .4 else max(D('0.01'), (second * D(str(round(rnd.random(), 3)))).quantize(D('0.01')))
            body = {'amount': str(amount), 'currency': 'USD', 'rate_id': o['second_currency']['rate_id'], 'payment_method': 'CASH'}
        elif kind == 'company':
            body = {'amount': str(rnd.randint(1, int(open_now))), 'payment_method': 'CITY_LEDGER', 'company_account': company.pk}
        else:
            body = {'amount': str(rnd.choice([int(open_now), rnd.randint(1, int(open_now))])), 'payment_method': 'CASH'}
        r = h['api'].post(url, {**body, 'idempotency_key': f'step-{seed}-{step:04}'}, format='json')
        if kind == 'company' and r.status_code != 200:
            assert owed() == before   # over the limit: nothing at all is booked
            continue
        if r.status_code != 200:
            assert kind == 'usd' and r.data['code'] == 'INVALID_AMOUNT' and owed() == before, r.data
            continue
        again = h['api'].post(url, {**body, 'idempotency_key': f'step-{seed}-{step:04}'}, format='json')
        assert again.data['replayed'] and [p['id'] for p in again.data['payments']] == [p['id'] for p in r.data['payments']]
        paid = sum(D(p['amount']) for p in r.data['payments'])
        assert owed() == before - paid
        if kind == 'usd':
            assert sum(D(p['received']['amount']) for p in r.data['payments']) == amount
            if amount == second:
                assert not any(x > 0 for x in due())
        else:
            assert paid == D(body['amount'])
        assert [min(x, 0) for x in due()] == advance
    for folio in folios:
        folio.refresh_from_db()
        assert folio.total_payments == sum(p.amount for p in folio.payments.filter(status='COMPLETED'))


def test_a_group_changed_to_keep_another_type_is_checked(db):
    """The list of kept types was read before the change: a type new to the group was not checked."""
    h = make_hotel('NT', rooms=2)
    c = client(user_for(h['hotel'], 'MANAGER'))
    sea = RoomType.objects.create(hotel=h['hotel'], name='Sea', code='SEA', base_rate=200)
    Room.objects.create(hotel=h['hotel'], room_type=sea, room_number='S1', status='VC')
    today = h['today']
    group = c.post(f'{API}/reservations/groups/', {
        'name': 'g', 'contact_name': 'x', 'check_in_date': str(today), 'check_out_date': str(today + timedelta(2)),
        'cutoff_date': str(today), 'rooms': [{'room_type': sea.pk, 'rooms': 1}]}, format='json')
    assert group.status_code == 201, group.data
    url = f"{API}/reservations/groups/{group.data['id']}/"
    more = c.patch(url, {'rooms': [{'room_type': sea.pk, 'rooms': 1}, {'room_type': h['rt'].pk, 'rooms': 3}]}, format='json')
    assert more.status_code == 409 and more.data['available'] == 2, more.data
    assert [(x['room_type'], x['rooms']) for x in c.get(url).data['rooms']] == [(sea.pk, 1)]
    assert c.patch(url, {'rooms': [{'room_type': h['rt'].pk, 'rooms': 2}]}, format='json').status_code == 200


def test_a_restaurant_charge_finds_the_guest_after_a_move_and_in_a_booking_of_several_rooms(db, link_on):
    with Connected(rooms=5) as c:
        today = property_today(c.hotel)
        made = c.desk.post(f'{API}/reservations/bookings/', {
            'guest_id': c.h['guest'].pk, 'check_in_date': str(today), 'check_out_date': str(today + timedelta(2)),
            'rooms': [{'room_type_id': c.h['rt'].pk}, {'room_type_id': c.h['rt'].pk, 'guest_name': 'Neema Rajabu'}]}, format='json').data
        stays = [check_in_guest(r['id'], c.h['rooms'][n].pk, c.manager) for r, n in zip(made['reservations'], (1, 2))]
        stay = c.stay('103')
        assert 'Neema' in str(stay)
        moved, folio = stays[1]
        move_guest(moved.pk, c.h['rooms'][4].pk, 'noise', c.manager)
        # the cashier had the old room on the screen; and asked again
        before = folio.charges.count()
        old = c.pos.charge(stay, '5000.00', order='A')
        new = c.pos.charge(c.stay('105'), '7000.00', order='B')
        assert new[0] in (200, 201), new
        assert len(c.lines(folio)) == (2 if old[0] in (200, 201) else 1), old
        assert folio.charges.count() > before and not c.lines(stays[0][1]) and not c.lines()
        assert not c.pos.rooms('103')[1]['stays']
        # whoever pays for all rooms pays the meal too, once
        owed = sum(folio_due(Folio.objects.get(pk=f.pk)) for _c, f in stays)
        url = f"{API}/billing/bookings/{made['booking']['id']}/payments/"
        assert D(c.desk.get(url).data['amount_due']) == owed
        paid = c.desk.post(url, {'amount': str(int(owed)), 'payment_method': 'CASH'}, format='json')
        assert paid.status_code == 200, paid.data
        assert all(folio_due(Folio.objects.get(pk=f.pk)) == 0 for _c, f in stays)


def test_a_no_show_of_a_group_gives_nothing_back_to_it_and_can_come_late(h):
    g = group(h, rt=2)
    late, _there = book(h, 'rt', 'rt', group_id=g.pk)
    assert free(h) == 3
    mark_no_shows(h['hotel'], h['today'])
    assert free(h) == 5                                   # both did not come: free for others, not kept again
    assert h['api'].post(f'{API}/reservations/{late.pk}/reinstate/').status_code == 200
    assert free(h) == 4
    others = book(h, *['rt'] * 4)
    again = h['api'].post(f'{API}/reservations/{_there.pk}/reinstate/')
    assert again.status_code == 409 and free(h) == 0, others


def test_a_late_guest_needs_no_room_for_the_night_that_is_over(h):
    """He was to come yesterday; his room was sold for that one night and is free again."""
    late = book(h, 'sea')[0]
    yesterday = h['today'] - timedelta(days=1)
    Reservation.objects.filter(pk=late.pk).update(check_in_date=yesterday, status='NO_SHOW')
    for _ in h['seas']:
        one = book(h, 'sea', nights=1)[0]
        Reservation.objects.filter(pk=one.pk).update(check_in_date=yesterday, check_out_date=h['today'], status='CHECKED_IN')
    back = h['api'].post(f'{API}/reservations/{late.pk}/reinstate/')
    assert back.status_code == 200, back.data


def test_three_rooms_of_one_booking_are_one_visit(h):
    """Not a "returning guest", and one stay on the guest's page and in the list."""
    api, guest = client(user_for(h['hotel'], 'MANAGER')), h['guest']
    both = Booking.objects.create(hotel=h['hotel'], guest=guest)
    for i in range(3):
        res = make_res(h, nights=1, rooms=(i,), status='CHECKED_OUT')
        Reservation.objects.filter(pk=res.pk).update(booking=both)

    def seen():
        listed = api.get('/api/v1/guests/').data
        listed = listed.get('results', listed) if isinstance(listed, dict) else listed
        return (api.get('/api/v1/reports/guests/').data['returning_guests'],
                api.get(f'/api/v1/guests/{guest.pk}/').data['total_stays'],
                next(g for g in listed if g['id'] == guest.pk)['total_stays'])

    assert seen() == (0, 1, 1)
    make_res(h, nights=1, rooms=(0,), status='CHECKED_OUT')       # came again
    assert seen() == (1, 2, 2)
