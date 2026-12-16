"""Seasons, prices per season, single days, closing a day, and the calendar that explains a price."""
from datetime import timedelta
from decimal import Decimal as D

import pytest

from apps.billing.models import FolioCharge
from apps.billing.services import post_audit_night
from apps.rates.models import DateRate, RatePlan, RoomRate, Season, YieldRule
from apps.rates.services import PricingService
from apps.reservations.models import Reservation
from tests.money_helpers import client, make_hotel, user_for

pytestmark = pytest.mark.django_db
API = '/api/v1/rates/'


@pytest.fixture
def h():
    h = make_hotel(tax='0')
    h['plan'] = RatePlan.objects.create(property=h['hotel'], name='Standard', code='STD')
    return h


@pytest.fixture
def c(h):
    return client(user_for(h['hotel']))


def season(h, name, first, last, priority=0, **kw):
    return Season.objects.create(property=h['hotel'], name=name, start_date=h['today'] + timedelta(first),
                                 end_date=h['today'] + timedelta(last), priority=priority, **kw)


def price(h, amount, in_season=None, **kw):
    return RoomRate.objects.create(rate_plan=h['plan'], room_type=h['rt'], season=in_season,
                                   single_rate=amount, double_rate=amount, **kw)


def calendar(c, h, first=0, last=4, **query):
    r = c.get(API + 'calendar/', {'room_type': h['rt'].pk, 'start_date': str(h['today'] + timedelta(first)),
                                  'end_date': str(h['today'] + timedelta(last)), **query})
    assert r.status_code == 200, r.data
    return r.data['days']


def test_calendar_says_which_rule_gave_the_price(h, c):
    assert {(d['rate'], d['source']) for d in calendar(c, h)} == {('100000.00', 'BASE')}
    price(h, 110000)
    high, feast = season(h, 'High', 1, 4), season(h, 'Feast', 3, 3, priority=5)
    price(h, 150000, high)
    price(h, 200000, feast)
    day = h['today'] + timedelta(4)
    name = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')[day.weekday()] + '_rate'
    RoomRate.objects.filter(season=high).update(**{name: 170000})
    DateRate.objects.create(room_type=h['rt'], date=h['today'] + timedelta(2), rate=90000)
    days = calendar(c, h)
    assert [(d['rate'], d['source'], d['season']) for d in days] == [
        ('110000.00', 'PLAN', 'Standard'), ('150000.00', 'SEASON', 'High'), ('90000.00', 'DATE', 'High'),
        ('200000.00', 'SEASON', 'Feast'), ('170000.00', 'WEEKDAY', 'High')]
    # the same as a booking pays, night by night
    nights, plan = PricingService.price_stay(h['rt'], h['today'], h['today'] + timedelta(5), 2)
    assert [f"{n['rate']:.2f}" for n in nights] == [d['rate'] for d in days] and plan.name == days[0]['plan']


def test_calendar_shows_the_automatic_change_and_closed_days(h, c):
    YieldRule.objects.create(property=h['hotel'], name='Last minute', trigger_type='DAY_AHEAD', min_threshold=0,
                             max_threshold=1, adjustment_percent=D('-10'))
    DateRate.objects.create(room_type=h['rt'], date=h['today'] + timedelta(2), rate=None, is_closed=True)
    days = calendar(c, h)
    assert [d['rate'] for d in days] == ['90000.00', '90000.00', '100000.00', '100000.00', '100000.00']
    assert days[0]['rules'][0]['name'] == 'Last minute' and not days[2]['rules']
    assert [d['closed'] for d in days] == [False, False, True, False, False]


def test_no_price_is_said(h, c):
    h['rt'].base_rate = 0
    h['rt'].save()
    assert [(d['rate'], d['source']) for d in calendar(c, h, 0, 0)] == [(None, None)]


def test_calendar_bad_questions_and_other_hotel(h, c):
    base = {'room_type': h['rt'].pk, 'start_date': str(h['today']), 'end_date': str(h['today'])}
    for bad in ({'end_date': str(h['today'] + timedelta(62))}, {'end_date': str(h['today'] - timedelta(1))},
                {'start_date': 'x'}, {'room_type': 'x'}, {'adults': '0'}, {'children': '-1'}, {'adults': '1.5'}):
        assert c.get(API + 'calendar/', base | bad).status_code == 400, bad
    other = make_hotel(tax='0', code='OTH')
    assert c.get(API + 'calendar/', base | {'room_type': other['rt'].pk}).status_code == 404
    strange = RatePlan.objects.create(property=other['hotel'], name='X', code='X')
    assert c.get(API + 'calendar/', base | {'rate_plan': strange.pk}).status_code == 404


def send(c, h, first, last, **body):
    return c.post(API + 'date-rates/range/', {
        'room_types': [h['rt'].pk], 'start_date': str(h['today'] + timedelta(first)),
        'end_date': str(h['today'] + timedelta(last)), **body}, format='json')


def test_many_days_at_once(h, c):
    assert send(c, h, 0, 3, rate='120000').data == {'days': 4}
    assert send(c, h, 0, 3, rate='120000').data == {'days': 4}   # twice: the same days
    assert DateRate.objects.count() == 4
    assert send(c, h, 2, 2, is_closed=True).data == {'days': 1}
    assert [(d['rate'], d['source'], d['closed']) for d in calendar(c, h)] == [
        ('120000.00', 'DATE', False), ('120000.00', 'DATE', False), ('100000.00', 'BASE', True),
        ('120000.00', 'DATE', False), ('100000.00', 'BASE', False)]
    assert send(c, h, 0, 3, clear=True).data == {'days': 4} and not DateRate.objects.exists()
    wanted = (h['today'] + timedelta(1)).weekday()
    assert send(c, h, 0, 13, rate='1', weekdays=[wanted]).data == {'days': 2}
    assert {d.date.weekday() for d in DateRate.objects.all()} == {wanted}


def test_many_days_refused(h, c):
    for body in ({}, {'rate': '-1'}, {'rate': '1', 'weekdays': [7]}, {'rate': '1', 'room_types': []}):
        assert send(c, h, 0, 3, **body).status_code == 400, body
    assert send(c, h, 3, 0, rate='1').status_code == 400 and send(c, h, 0, 366, rate='1').status_code == 400
    other = make_hotel(tax='0', code='OTH')
    assert send(c, h, 0, 1, rate='1', room_types=[h['rt'].pk, other['rt'].pk]).status_code == 400
    strange = RatePlan.objects.create(property=other['hotel'], name='X', code='X')
    assert send(c, h, 0, 1, rate='1', rate_plan=strange.pk).status_code == 400
    assert not DateRate.objects.exists()


def test_a_closed_day_is_not_sold(h, c):
    send(c, h, 1, 1, is_closed=True)
    r = c.post(API + 'calculate/', {'room_type': h['rt'].pk, 'rate_plan': h['plan'].pk, 'adults': 2, 'children': 0,
                                    'check_in': str(h['today']), 'check_out': str(h['today'] + timedelta(2))},
               format='json')
    assert r.status_code == 400 and 'closed' in str(r.data)


def test_no_second_price_for_the_same_thing(h, c):
    body = {'rate_plan': h['plan'].pk, 'room_type': h['rt'].pk, 'single_rate': '1', 'double_rate': '2'}
    first = c.post(API + 'room-rates/', body, format='json')
    assert first.status_code == 201, first.data
    assert c.post(API + 'room-rates/', body, format='json').status_code == 400
    assert c.patch(f"{API}room-rates/{first.data['id']}/", {'double_rate': '3'}, format='json').status_code == 200
    assert c.patch(f"{API}room-rates/{first.data['id']}/", {'friday_rate': '-3'}, format='json').status_code == 400
    day = {'room_type': h['rt'].pk, 'date': str(h['today']), 'rate': '5'}
    assert [c.post(API + 'date-rates/', day, format='json').status_code for _ in range(2)] == [201, 400]
    assert c.post(API + 'date-rates/', day | {'date': str(h['today'] + timedelta(1)), 'rate': None},
                  format='json').status_code == 400


def test_seasons(h, c):
    body = {'name': 'Eid', 'start_date': str(h['today']), 'end_date': str(h['today']), 'priority': 3}
    first = c.post(API + 'seasons/', body, format='json')
    assert first.status_code == 201, first.data   # one day is a season too
    assert c.post(API + 'seasons/', body, format='json').status_code == 400   # sent twice
    url = f"{API}seasons/{first.data['id']}/"
    assert c.patch(url, {'end_date': str(h['today'] - timedelta(1))}, format='json').status_code == 400
    assert c.patch(url, {'is_active': False}, format='json').status_code == 200

    def names(**q):
        data = c.get(API + 'seasons/', q).data
        return [s['name'] for s in (data['results'] if isinstance(data, dict) else data)]
    assert names() == [] and names(all=1) == ['Eid']


def test_bookings_already_made_keep_their_price(h, c):
    """A booking made on the website: the first night at check-in, and the second by the night audit."""
    r = c.post('/api/v1/reservations/', {
        'guest_id': h['guest'].pk, 'room_type_id': h['rt'].pk, 'adults': 2,
        'check_in_date': str(h['today']), 'check_out_date': str(h['today'] + timedelta(2))}, format='json')
    assert r.status_code == 201, r.data
    res = Reservation.objects.get()
    assert res.total_amount == D('200000')
    price(h, 500000)
    price(h, 600000, season(h, 'High', 0, 5, priority=9))
    send(c, h, 1, 5, rate='700000', is_closed=True)
    r = c.post('/api/v1/frontdesk/check-in/', {'reservation_id': res.pk, 'room_id': h['rooms'][0].pk}, format='json')
    assert r.status_code in (200, 201), r.data
    post_audit_night(res, h['today'] + timedelta(1))
    res.refresh_from_db()
    charges = FolioCharge.objects.filter(folio__reservation=res, charge_code__code='ROOM')
    assert [ch.unit_price for ch in charges] == [D('100000')] * 2 and res.total_amount == D('200000')
