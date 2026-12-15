"""Every night has its own price: what is quoted is booked, and what is booked is posted."""
from datetime import timedelta
from decimal import Decimal

import pytest

from apps.billing.models import FolioCharge
from apps.billing.services import post_room_night
from apps.channels.models import Channel
from apps.frontdesk.models import WalkIn
from apps.rates.models import DateRate, RatePlan, RoomRate, Season, YieldRule
from apps.reservations.models import Reservation

from .money_helpers import client, make_folio, make_hotel, make_res, user_for

pytestmark = pytest.mark.django_db
D = Decimal


@pytest.fixture
def h():
    """Week-day 100,000 / Friday and Saturday 150,000; a season of 300,000 from day 20 on."""
    h = make_hotel(tax='18', base_rate=90000)
    h['plan'] = RatePlan.objects.create(property=h['hotel'], name='Best rate', code='BAR', rate_type='BAR')
    h['rate'] = RoomRate.objects.create(
        rate_plan=h['plan'], room_type=h['rt'], single_rate=100000, double_rate=120000, extra_child=10000,
        friday_rate=150000, saturday_rate=150000)
    h['start'] = h['today'] + timedelta(days=(0 - h['today'].weekday()) % 7 or 7)   # next Monday
    h['season_start'] = h['start'] + timedelta(days=14)
    season = Season.objects.create(property=h['hotel'], name='High', start_date=h['season_start'],
                                   end_date=h['season_start'] + timedelta(days=30), priority=5)
    RoomRate.objects.create(rate_plan=h['plan'], room_type=h['rt'], season=season, single_rate=300000,
                            double_rate=320000)
    return h


def days(h, first, count):
    return h['start'] + timedelta(days=first), h['start'] + timedelta(days=first + count)


def quote(c, h, ci, co, **extra):
    r = c.post('/api/v1/reservations/calculate-price/', {
        'room_type_id': h['rt'].pk, 'check_in_date': str(ci), 'check_out_date': str(co), **extra}, format='json')
    assert r.status_code == 200, r.data
    return r.data


def book(c, h, ci, co, **extra):
    return c.post('/api/v1/reservations/create/', {
        'guest_id': h['guest'].pk, 'room_type_id': h['rt'].pk, 'check_in_date': str(ci), 'check_out_date': str(co),
        **extra}, format='json')


def rates_of(reservation):
    return [int(d.rate) for d in reservation.rooms.get().rate_details.all()]


def test_weekend_quote_booking_and_posting_agree(h):
    c = client(user_for(h['hotel'], 'FRONT_DESK'))
    ci, co = days(h, 3, 4)   # Thu, Fri, Sat, Sun
    q = quote(c, h, ci, co)
    assert [n['rate'] for n in q['daily_rates']] == [100000, 150000, 150000, 100000]
    assert q['subtotal'] == 500000 and q['tax_amount'] == 90000 and q['total_amount'] == 590000   # 18% VAT, not 15

    r = book(c, h, ci, co)
    assert r.status_code == 201, r.data
    assert D(r.data['total_amount']) == 500000
    assert [n['rate'] for n in r.data['rooms'][0]['nightly_rates']] == ['100000.00', '150000.00', '150000.00',
                                                                      '100000.00']
    res = Reservation.objects.get(pk=r.data['id'])
    assert res.rate_plan == h['plan']
    assert res.rooms.get().rate_per_night == 125000

    # the hotel changes its prices afterwards: this booking does not change
    RoomRate.objects.all().update(single_rate=999999, friday_rate=999999)
    folio = make_folio(h, res=res)
    line = res.rooms.get()
    for i in range(4):
        post_room_night(folio, line, ci + timedelta(days=i))
    folio.refresh_from_db()
    assert folio.total_charges == 500000 and folio.total_taxes == 90000


def test_stay_into_a_season_and_guests(h):
    c = client(user_for(h['hotel'], 'FRONT_DESK'))
    ci, co = h['season_start'] - timedelta(days=1), h['season_start'] + timedelta(days=1)
    q = quote(c, h, ci, co, adults=2, children=1)
    assert [n['rate'] for n in q['daily_rates']] == [130000, 320000]
    r = book(c, h, ci, co, adults=2, children=1)
    assert D(r.data['total_amount']) == 450000


def test_availability_shows_the_price_a_booking_gets(h):
    c = client(user_for(h['hotel'], 'FRONT_DESK'))
    ci, co = days(h, 4, 2)
    r = c.post('/api/v1/reservations/check-availability/', {
        'room_type_id': h['rt'].pk, 'check_in_date': str(ci), 'check_out_date': str(co)}, format='json')
    assert r.data['price'] == {'total': '300000.00', 'average_rate': '150000.00'}


def test_typed_rate_wins_for_every_night(h):
    c = client(user_for(h['hotel'], 'FRONT_DESK'))
    ci, co = days(h, 4, 2)
    r = book(c, h, ci, co, room_rate='180000')   # above the old limit of 100,000
    assert r.status_code == 201, r.data
    res = Reservation.objects.get(pk=r.data['id'])
    assert res.total_amount == 360000 and rates_of(res) == []
    assert r.data['rooms'][0]['nightly_rates'] == []


def test_asked_rate_plan_is_used_and_kept(h):
    corp = RatePlan.objects.create(property=h['hotel'], name='Corporate', code='CORP', rate_type='CORPORATE')
    RoomRate.objects.create(rate_plan=corp, room_type=h['rt'], single_rate=80000, double_rate=80000)
    c = client(user_for(h['hotel'], 'FRONT_DESK'))
    ci, co = days(h, 0, 2)
    assert quote(c, h, ci, co)['subtotal'] == 200000   # never the corporate plan by itself
    assert quote(c, h, ci, co, rate_plan_id=corp.pk)['subtotal'] == 160000
    r = book(c, h, ci, co, rate_plan_id=corp.pk)
    assert D(r.data['total_amount']) == 160000 and r.data['rate_plan'] == corp.pk


def test_rate_plan_of_another_hotel_is_refused(h):
    other = make_hotel('OTH')
    plan = RatePlan.objects.create(property=other['hotel'], name='X', code='X')
    c = client(user_for(h['hotel'], 'FRONT_DESK'))
    ci, co = days(h, 0, 1)
    assert book(c, h, ci, co, rate_plan_id=plan.pk).status_code == 400
    assert not Reservation.objects.exists()


def test_hotel_without_rates_uses_the_base_rate():
    h = make_hotel('NOR', base_rate=70000)
    c = client(user_for(h['hotel'], 'FRONT_DESK'))
    ci, co = h['today'], h['today'] + timedelta(days=2)
    assert quote(c, h, ci, co)['total_amount'] == 140000
    assert D(book(c, h, ci, co).data['total_amount']) == 140000


def test_no_price_is_not_booked_for_nothing():
    h = make_hotel('ZER', base_rate=0)
    c = client(user_for(h['hotel'], 'FRONT_DESK'))
    ci, co = h['today'], h['today'] + timedelta(days=1)
    r = book(c, h, ci, co)
    assert r.status_code == 400 and r.data['code'] == 'NO_PRICE', r.data
    assert book(c, h, ci, co, room_rate='50000').status_code == 201


def test_closed_night_needs_a_typed_rate(h):
    c = client(user_for(h['hotel'], 'FRONT_DESK'))
    ci, co = days(h, 0, 2)
    DateRate.objects.create(room_type=h['rt'], date=ci, rate=1, is_closed=True)
    r = book(c, h, ci, co)
    assert r.status_code == 400 and r.data['code'] == 'CLOSED'
    assert book(c, h, ci, co, room_rate='50000').status_code == 201


def test_extension_prices_only_the_new_nights(h):
    c = client(user_for(h['hotel'], 'MANAGER'))
    ci, co = days(h, 2, 2)   # Wed, Thu
    pk = book(c, h, ci, co).data['id']
    RoomRate.objects.filter(season=None).update(single_rate=110000)
    url = f'/api/v1/reservations/{pk}/'
    r = c.patch(url, {'check_out_date': str(co + timedelta(days=3))}, format='json')   # + Fri, Sat, Sun
    assert r.status_code == 200, r.data
    res = Reservation.objects.get(pk=pk)
    assert rates_of(res) == [100000, 100000, 150000, 150000, 110000]
    assert res.total_amount == 610000 == res.rooms.get().total_rate
    # shorter again: the nights given back are gone, the others unchanged
    c.patch(url, {'check_out_date': str(co)}, format='json')
    res.refresh_from_db()
    assert rates_of(res) == [100000, 100000] and res.total_amount == 200000


def test_old_booking_keeps_its_one_rate_when_extended(h):
    """Bookings made before this change have no nightly prices."""
    c = client(user_for(h['hotel'], 'MANAGER'))
    res = make_res(h, nights=2, start=1, rate=75000)
    r = c.patch(f'/api/v1/reservations/{res.pk}/', {'check_out_date': str(res.check_out_date + timedelta(days=9))},
                format='json')
    assert r.status_code == 200, r.data
    res.refresh_from_db()
    assert res.total_amount == 75000 * 11 and rates_of(res) == []
    folio = make_folio(h, res=res)
    assert post_room_night(folio, res.rooms.get(), res.check_in_date).amount == 75000


def test_night_after_the_booked_stay_is_charged_at_that_nights_price(h):
    c = client(user_for(h['hotel'], 'FRONT_DESK'))
    ci, co = days(h, 2, 2)   # Wed, Thu; the guest stays on Friday too
    res = Reservation.objects.get(pk=book(c, h, ci, co).data['id'])
    folio = make_folio(h, res=res)
    assert post_room_night(folio, res.rooms.get(), co).amount == 150000
    RoomRate.objects.all().delete()
    h['rt'].base_rate = 0
    h['rt'].save()
    line = res.rooms.get()
    assert post_room_night(folio, line, co + timedelta(days=1)).amount == 100000   # last agreed price


def test_first_night_at_check_in(h):
    c = client(user_for(h['hotel'], 'FRONT_DESK'))
    DateRate.objects.create(room_type=h['rt'], date=h['today'], rate=222000)
    pk = book(c, h, h['today'], h['today'] + timedelta(days=2)).data['id']
    r = c.post(f'/api/v1/frontdesk/check-in/{pk}/', {'room_id': h['rooms'][0].pk}, format='json')
    assert r.status_code in (200, 201), r.data
    assert FolioCharge.objects.get().amount == 222000


@pytest.mark.parametrize('rate, total', [(0, 300000), (60000, 120000)])
def test_walk_in(h, rate, total):
    ci, co = days(h, 4, 2)   # Fri, Sat
    w = WalkIn.objects.create(property=h['hotel'], first_name='W', last_name='I', phone='1', room_type=h['rt'],
                              check_in_date=ci, check_out_date=co, rate_per_night=rate)
    r = client(user_for(h['hotel'], 'MANAGER')).post(f'/api/v1/frontdesk/walk-ins/{w.pk}/convert/', {}, format='json')
    assert r.status_code == 200, r.data
    assert Reservation.objects.get(pk=r.data['reservation_id']).total_amount == total


def test_channel_rate_is_kept_and_a_channel_booking_is_never_lost(h):
    user = user_for(h['hotel'], 'FRONT_DESK')
    Channel.objects.create(name='Jambo', code='JMB', connector_user=user)
    c = client(user)
    ci, co = days(h, 4, 2)
    r = book(c, h, ci, co, room_rate='111000', external_id='A1')
    assert D(r.data['total_amount']) == 222000
    DateRate.objects.create(room_type=h['rt'], date=ci, rate=140000, is_closed=True)
    r = book(c, h, ci, co, external_id='A2')
    assert r.status_code == 201 and D(r.data['total_amount']) == 290000, r.data


def test_occupancy_rule_counts_only_when_the_hotel_is_that_full(h):
    YieldRule.objects.create(property=h['hotel'], name='Busy', trigger_type='OCCUPANCY', min_threshold=60,
                             adjustment_percent=10)
    c = client(user_for(h['hotel'], 'FRONT_DESK'))
    ci, co = days(h, 0, 2)
    assert quote(c, h, ci, co)['subtotal'] == 200000
    make_res(h, nights=1, start=(ci - h['today']).days, rooms=(0, 1))   # 2 of 3 rooms, first night only
    assert [n['rate'] for n in quote(c, h, ci, co)['daily_rates']] == [110000, 100000]
    assert D(book(c, h, ci, co).data['total_amount']) == 210000


def test_day_ahead_rule_is_in_the_booking_too(h):
    YieldRule.objects.create(property=h['hotel'], name='Late', trigger_type='DAY_AHEAD', min_threshold=0,
                             max_threshold=400, adjustment_percent=-10)
    c = client(user_for(h['hotel'], 'FRONT_DESK'))
    ci, co = days(h, 0, 1)
    assert quote(c, h, ci, co)['subtotal'] == 90000
    assert D(book(c, h, ci, co).data['total_amount']) == 90000
