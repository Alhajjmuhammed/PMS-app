"""Loyalty programs: who earns points, when, for what; one program on; what deleting does."""
from decimal import Decimal as D

import pytest

from apps.accounts.models import ActivityLog
from apps.billing.models import Folio, Payment
from apps.frontdesk.services import check_in_guest
from apps.guests.models import Guest, LoyaltyProgram, LoyaltyTier, LoyaltyTransaction
from tests.money_helpers import client, make_guest, make_hotel, make_res, pay_url, user_for

pytestmark = pytest.mark.django_db
G = '/api/v1/guests'
PROGRAMS = f'{G}/loyalty/programs/'


@pytest.fixture
def h():
    h = make_hotel()
    h['c'] = client(user_for(h['hotel']))
    return h


def program(h, spend='1000', value='50', **extra):
    return LoyaltyProgram.objects.create(property=h['hotel'], name='Club', spend_per_point=spend, point_value=value, **extra)


def joined(h):
    r = h['c'].post(f"{G}/{h['guest'].pk}/loyalty/join/", {}, format='json')
    assert r.status_code == 200, r.data
    return r.data['loyalty_number']


def stay(h, *payments, rate=100000):
    """Check in for a night, pay, check out; returns the answer of the check-out."""
    res = make_res(h, nights=1, rate=rate, assign=False)
    room = next(r for r in h['rooms'] if r.fo_status == 'VACANT')
    check_in_guest(res.pk, room.pk, None)
    folio = Folio.objects.get(reservation=res)
    for amount, method in payments:
        r = h['c'].post(pay_url(folio), {'amount': str(amount), 'payment_method': method}, format='json')
        assert r.status_code == 200, r.data
    r = h['c'].post(f'/api/v1/reservations/{res.pk}/checkout/', {'allow_unpaid': True, 'reason': 'x'}, format='json')
    assert r.status_code == 200, r.data
    room.refresh_from_db()
    h['guest'].refresh_from_db()
    return res, r.data


# ── earning ──────────────────────────────────────────────────────────────────

def test_a_member_earns_for_the_money_paid(h):
    program(h)
    joined(h)
    res, answer = stay(h, (100000, 'CASH'))
    assert answer['points_earned'] == 100 and h['guest'].loyalty_points == 100
    tx = LoyaltyTransaction.objects.get()
    assert (tx.transaction_type, tx.points, tx.reference, tx.balance_after) == ('EARN', 100, res.confirmation_number, 100)
    assert tx.created_by is not None


@pytest.mark.parametrize('case', ['not joined', 'no amount', 'off', 'module off', 'never set up'])
def test_nobody_earns_unless_the_hotel_and_the_guest_want_it(h, case):
    """Hotels that only let guests pay with points give none by themselves, as before."""
    if case != 'never set up':
        p = program(h, spend=None if case == 'no amount' else '1000')
    if case in ('no amount', 'off', 'module off'):
        joined(h)
    if case == 'off':
        LoyaltyProgram.objects.update(is_active=False)
    if case == 'module off':
        h['hotel'].disabled_modules = ['loyalty']
        h['hotel'].save()
    _res, answer = stay(h, (100000, 'CASH'))
    assert answer['points_earned'] == 0 and h['guest'].loyalty_points == 0


def test_what_counts(h):
    program(h)
    joined(h)
    # more than the bill: the rest is owed back and earns nothing; a part of the amount earns nothing
    _r, a = stay(h, (150000, 'CASH'), rate=99999)
    assert a['points_earned'] == 99
    # only half was paid: only that earns
    _r, a = stay(h, (50000, 'CREDIT_CARD'))
    assert a['points_earned'] == 50
    # what is paid with points earns none
    Guest.objects.update(loyalty_points=1000)
    _r, a = stay(h, (40000, 'LOYALTY'), (60000, 'CASH'))
    assert a['points_earned'] == 60 and h['guest'].loyalty_points == 1000 - 800 + 60
    # a voided payment is no money
    res = make_res(h, nights=1, rate=100000, assign=False)
    check_in_guest(res.pk, h['rooms'][0].pk, None)
    h['c'].post(pay_url(Folio.objects.get(reservation=res)), {'amount': '100000', 'payment_method': 'CASH'}, format='json')
    Payment.objects.filter(folio__reservation=res).update(status='VOIDED')
    Folio.objects.get(reservation=res).recalculate_totals()
    r = h['c'].post(f'/api/v1/reservations/{res.pk}/checkout/', {'allow_unpaid': True, 'reason': 'x'}, format='json')
    assert r.data['points_earned'] == 0


def test_second_check_out_earns_nothing(h):
    program(h)
    joined(h)
    res, _ = stay(h, (100000, 'CASH'))
    assert h['c'].post(f'/api/v1/reservations/{res.pk}/checkout/', {}, format='json').status_code == 400
    assert LoyaltyTransaction.objects.count() == 1


# ── the guest ────────────────────────────────────────────────────────────────

def test_join_and_leave(h):
    url = f"{G}/{h['guest'].pk}/loyalty/join/"
    assert h['c'].post(url, {}, format='json').data['code'] == 'NO_PROGRAM'
    program(h)
    number = joined(h)
    assert number.startswith('HTL-') and joined(h) == number   # twice: the same number
    other = make_guest(h['hotel'])
    r = h['c'].post(f'{G}/{other.pk}/loyalty/join/', {'loyalty_number': number}, format='json')
    assert r.status_code == 400 and r.data['code'] == 'NUMBER_USED'
    assert h['c'].post(f'{G}/{other.pk}/loyalty/join/', {'loyalty_number': 'CARD 7'}, format='json').data[
        'loyalty_number'] == 'CARD 7'
    Guest.objects.filter(pk=other.pk).update(loyalty_points=5)
    assert h['c'].delete(f'{G}/{other.pk}/loyalty/join/').status_code == 409
    assert h['c'].delete(url).status_code == 204
    h['guest'].refresh_from_db()
    assert h['guest'].loyalty_number is None
    foreign = make_hotel('OTH')['guest']
    assert h['c'].post(f'{G}/{foreign.pk}/loyalty/join/', {}, format='json').status_code == 404


def test_points_by_hand(h):
    url = f"{G}/{h['guest'].pk}/loyalty"
    body = {'points': 300, 'description': 'Birthday', 'idempotency_key': 'points-key-1'}
    assert h['c'].post(f'{url}/earn/', body, format='json').status_code == 201
    assert h['c'].post(f'{url}/earn/', body, format='json').data['replayed'] is True
    assert h['c'].post(f'{url}/redeem/', {'points': 301}, format='json').status_code == 400
    r = h['c'].post(f'{url}/redeem/', {'points': 100, 'description': 'Mistake'}, format='json')
    assert r.status_code == 201 and r.data['balance_after'] == 200 and r.data['created_by_name']
    h['guest'].refresh_from_db()
    assert h['guest'].loyalty_points == 200 and LoyaltyTransaction.objects.count() == 2
    assert ActivityLog.objects.filter(description__contains='Birthday').count() == 1
    desk = client(user_for(h['hotel'], 'FRONT_DESK'))   # may take points, not give them
    assert desk.post(f'{url}/earn/', {'points': 1}, format='json').status_code == 403
    assert desk.post(f'{url}/redeem/', {'points': 1}, format='json').status_code == 201


def test_what_the_guest_page_shows(h):
    p = program(h)
    LoyaltyTier.objects.create(program=p, name='Silver', min_points=100, benefits='Late check-out')
    LoyaltyTier.objects.create(program=p, name='Gold', min_points=500)
    LoyaltyTier.objects.create(program=LoyaltyProgram.objects.create(property=h['hotel'], name='Old', is_active=False),
                               name='Not mine', min_points=200)
    Guest.objects.filter(pk=h['guest'].pk).update(loyalty_points=300)
    d = h['c'].get(f"{G}/{h['guest'].pk}/loyalty/dashboard/").data
    assert (d['joined'], d['worth'], d['level']['name'], d['next_level']) == (
        False, '15000.00', 'Silver', {'name': 'Gold', 'min_points': 500})
    assert d['program']['spend_per_point'] == '1000.00' and d['loyalty_tier'] == 'Silver'
    assert h['c'].get(f"{G}/{h['guest'].pk}/loyalty/balance/").data['current_tier']['name'] == 'Silver'
    other = make_hotel('OTH')['guest']
    Guest.objects.filter(pk=other.pk).update(loyalty_points=9)
    r = h['c'].get(f'{G}/loyalty/members/').data
    assert r['summary'] == {'members': 1, 'points': 300, 'worth': '15000.00', 'currency': 'TZS'}
    assert [(x['name'], x['level']) for x in r['results']] == [(f"Asha {h['guest'].last_name}", 'Silver')]


# ── the program ──────────────────────────────────────────────────────────────

def test_only_one_program_is_on(h):
    first = h['c'].post(PROGRAMS, {'name': 'Club', 'spend_per_point': '1000', 'point_value': '50'}, format='json')
    assert first.status_code == 201, first.data
    r = h['c'].post(PROGRAMS, {'name': 'Second'}, format='json')
    assert r.status_code == 400 and 'Club' in str(r.data['is_active'])
    second = h['c'].post(PROGRAMS, {'name': 'Second', 'is_active': False}, format='json').data['id']
    assert h['c'].patch(f'{PROGRAMS}{second}/', {'is_active': True}, format='json').status_code == 400
    assert h['c'].patch(f"{PROGRAMS}{first.data['id']}/", {'is_active': False}, format='json').status_code == 200
    assert h['c'].patch(f'{PROGRAMS}{second}/', {'is_active': True}, format='json').status_code == 200


@pytest.mark.parametrize('body', [{'spend_per_point': '0'}, {'point_value': '0'}, {'spend_per_point': '-1'},
                                  {'spend_per_point': '1000', 'point_value': '1000'}])
def test_values_that_make_no_sense(h, body):
    assert h['c'].post(PROGRAMS, {'name': 'Club', **body}, format='json').status_code == 400
    assert not LoyaltyProgram.objects.exists()


def test_a_point_is_not_worth_more_than_it_costs_in_any_way(h):
    p = program(h)
    assert h['c'].patch(f'{PROGRAMS}{p.pk}/', {'spend_per_point': '50'}, format='json').status_code == 400
    assert h['c'].put(f'{G}/loyalty/point-value/', {'point_value': '5000'}, format='json').data['code'] == 'POINT_TOO_DEAR'


def test_deleting_a_program_with_members(h):
    p = program(h)
    joined(h)
    r = h['c'].delete(f'{PROGRAMS}{p.pk}/')
    assert r.status_code == 409 and r.data['code'] == 'HAS_MEMBERS' and LoyaltyProgram.objects.exists()
    spare = program(h, is_active=False)   # made by mistake, not in use
    assert h['c'].delete(f'{PROGRAMS}{spare.pk}/').status_code == 204
    h['c'].patch(f'{PROGRAMS}{p.pk}/', {'is_active': False}, format='json')
    assert h['c'].delete(f'{PROGRAMS}{p.pk}/').status_code == 409   # off, but the last one
    h['c'].delete(f"{G}/{h['guest'].pk}/loyalty/join/")
    assert h['c'].delete(f'{PROGRAMS}{p.pk}/').status_code == 204


def test_switched_off_keeps_the_points_but_pays_nothing(h):
    p = program(h)
    Guest.objects.filter(pk=h['guest'].pk).update(loyalty_points=300)
    h['c'].patch(f'{PROGRAMS}{p.pk}/', {'is_active': False}, format='json')
    d = h['c'].get(f"{G}/{h['guest'].pk}/loyalty/dashboard/").data
    assert (d['loyalty_points'], d['program'], d['worth']) == (300, None, None)


def test_levels(h):
    p = program(h)
    url = f'{G}/loyalty/tiers/'
    assert h['c'].post(url, {'program': p.pk, 'name': 'Silver', 'min_points': 100}, format='json').status_code == 201
    r = h['c'].post(url, {'program': p.pk, 'name': 'Same', 'min_points': 100}, format='json')
    assert r.status_code == 400 and 'min_points' in r.data


def test_changing_the_currency_asks_about_the_amount_for_a_point(h):
    from apps.properties.currency import has_amounts
    empty = make_hotel('NEW', base_rate=0)
    assert not has_amounts(empty['hotel'])
    LoyaltyProgram.objects.create(property=empty['hotel'], name='Club', spend_per_point=D('1000'))
    assert has_amounts(empty['hotel'])
