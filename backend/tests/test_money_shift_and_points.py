"""The cashier's drawer while a shift is open, and the hotel's value of a loyalty point."""
from decimal import Decimal as D

import pytest

from apps.accounts.models import ActivityLog
from apps.billing.exchange import set_rate
from apps.billing.models import CashierShift
from apps.billing.payments import refund_payment, take_payment
from apps.guests.models import LoyaltyProgram
from tests.money_helpers import client, make_folio, make_hotel, user_for

pytestmark = pytest.mark.django_db
SHIFTS = '/api/v1/billing/cashier-shifts/'
POINTS = '/api/v1/guests/loyalty/point-value/'


@pytest.fixture
def h():
    h = make_hotel('SHF')
    h['rate'], _ = set_rate(h['hotel'], second_currency='USD', unit_currency='USD', rate=D('2500'))
    h['folio'] = make_folio(h, 500000)
    h['user'] = user_for(h['hotel'], 'ACCOUNTANT')
    h['c'] = client(h['user'])
    return h


def start(h, **body):
    r = h['c'].post(SHIFTS + 'open/', {'opening_balance': '50000', **body}, format='json')
    assert r.status_code == 201, r.data
    return r.data


def row(currency, opening, received, expected, counted=None, difference=None):
    return {'currency': currency, 'opening': opening, 'received': received, 'expected': expected,
            'counted': counted, 'difference': difference}


class TestDrawer:
    def test_open_shift_is_up_to_date(self, h):
        shift = start(h, opening_other={'USD': '10'}, notes='Morning')
        assert shift['cash'] == [row('TZS', '50000.00', '0.00', '50000.00'), row('USD', '10.00', '0.00', '10.00')]
        pay = dict(user=h['user'], amount=D('30000'))
        take_payment(h['folio'], method='CASH', **pay)
        take_payment(h['folio'], method='M_PESA', reference='QX1', **pay)
        usd = take_payment(h['folio'], method='CASH', user=h['user'], amount=D('40'), currency='USD', rate_id=h['rate'].pk)
        refund_payment(usd, amount=D('5'), method='CASH', reason='x', user=h['user'], currency='USD')
        take_payment(h['folio'], method='CASH', amount=D('1000'), user=user_for(h['hotel']))     # somebody else's
        for data in (h['c'].get(SHIFTS + 'current/').data, h['c'].get(SHIFTS).data['results'][0]):
            assert data['cash'] == [row('TZS', '50000.00', '30000.00', '80000.00'), row('USD', '10.00', '35.00', '45.00')]
            assert data['total_mobile_received'] == '30000.00'
        assert CashierShift.objects.get().total_cash_received == 0       # looking saves nothing

        r = h['c'].post(f"{SHIFTS}{shift['id']}/close/", {
            'closing_balance': '79000', 'other_balances': {'USD': '45'}, 'notes': 'Gave 1,000 too much'}, format='json')
        assert r.status_code == 200, r.data
        assert r.data['cash'] == [row('TZS', '50000.00', '30000.00', '80000.00', '79000.00', '-1000.00'),
                                  row('USD', '10.00', '35.00', '45.00', '45.00', '0.00')]
        assert r.data['notes'] == 'Morning\nGave 1,000 too much' and r.data['is_balanced'] is False
        assert ActivityLog.objects.filter(description__contains='difference -TZS 1,000').exists()
        take_payment(h['folio'], method='CASH', **pay)                                           # after the shift
        assert h['c'].get(f"{SHIFTS}{shift['id']}/").data['cash'] == r.data['cash']

    def test_currency_forgotten_at_the_start_can_be_counted(self, h):
        assert h['c'].get(SHIFTS + 'open/').data == {'currencies': ['TZS', 'USD']}
        assert [x['currency'] for x in start(h)['cash']] == ['TZS', 'USD']

    def test_one_open_shift(self, h):
        start(h)
        assert h['c'].post(SHIFTS + 'open/', {'opening_balance': '1'}, format='json').status_code == 400

    def test_days_are_the_hotels(self, h):
        from datetime import datetime, timezone as tz
        shift = start(h)
        # 22:30 UTC is 01:30 of the next day in Dar es Salaam
        CashierShift.objects.filter(pk=shift['id']).update(shift_start=datetime(2026, 12, 14, 22, 30, tzinfo=tz.utc))

        def count(day):
            return h['c'].get(SHIFTS, {'start_date': day, 'end_date': day}).data['count']
        assert (count('2026-12-14'), count('2026-12-15')) == (0, 1)

    def test_other_hotels_and_people_without_it(self, h):
        shift = start(h)
        other = client(user_for(make_hotel('SHG')['hotel'], 'MANAGER'))
        assert other.get(SHIFTS).data['count'] == 0
        assert other.get(f"{SHIFTS}{shift['id']}/").status_code == 404
        assert client(user_for(h['hotel'], 'FRONT_DESK')).get(SHIFTS + 'current/').status_code == 403
        colleague = client(user_for(h['hotel'], 'POS_STAFF'))
        assert colleague.post(f"{SHIFTS}{shift['id']}/close/", {'closing_balance': '1'}, format='json').status_code == 403


class TestPointValue:
    def test_off_until_set_and_off_again(self, h):
        m = client(user_for(h['hotel']))
        options = f"/api/v1/billing/folios/{h['folio'].pk}/payment-options/"
        h['guest'].loyalty_points = 100
        h['guest'].save()
        assert m.get(POINTS).data == {'point_value': None, 'currency': 'TZS'}
        assert m.get(options).data['loyalty']['available'] is False
        assert m.put(POINTS, {'point_value': '50'}, format='json').data == {'point_value': '50.00', 'currency': 'TZS'}
        assert LoyaltyProgram.objects.get().property == h['hotel']
        assert m.get(options).data['loyalty']['available'] is True
        assert ActivityLog.objects.filter(description__contains='not set -> TZS 50').exists()
        assert m.put(POINTS, {'point_value': None}, format='json').data['point_value'] is None
        assert m.get(options).data['loyalty']['available'] is False
        assert LoyaltyProgram.objects.count() == 1

    def test_the_program_in_use_gets_the_value(self, h):
        LoyaltyProgram.objects.create(property=h['hotel'], name='Old', is_active=False, point_value=9)
        mine = LoyaltyProgram.objects.create(property=h['hotel'], name='Gold')
        client(user_for(h['hotel'])).put(POINTS, {'point_value': '20'}, format='json')
        mine.refresh_from_db()
        assert mine.point_value == 20 and LoyaltyProgram.objects.count() == 2

    @pytest.mark.parametrize('body', [{}, {'point_value': '0'}, {'point_value': '-5'}, {'point_value': 'x'}])
    def test_refused(self, h, body):
        assert client(user_for(h['hotel'])).put(POINTS, body, format='json').status_code == 400

    def test_manager_and_owner_only_and_hotels_apart(self, h):
        for role, code in (('ADMIN', 200), ('MANAGER', 200), ('FRONT_DESK', 403), ('ACCOUNTANT', 403)):
            c = client(user_for(h['hotel'], role))
            assert c.put(POINTS, {'point_value': '7'}, format='json').status_code == code, role
            assert c.get(POINTS).status_code == code, role
        b = make_hotel('SHH')
        assert client(user_for(b['hotel'])).get(POINTS).data['point_value'] is None

    def test_a_program_stays_at_its_hotel(self, h):
        b = make_hotel('SHI')
        p = LoyaltyProgram.objects.create(property=h['hotel'], name='Gold')
        client(user_for(h['hotel'])).patch(f'/api/v1/guests/loyalty/programs/{p.pk}/',
                                           {'property': b['hotel'].pk, 'name': 'New'}, format='json')
        p.refresh_from_db()
        assert (p.property, p.name) == (h['hotel'], 'New')
