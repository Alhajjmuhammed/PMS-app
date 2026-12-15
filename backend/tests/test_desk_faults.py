"""Faults found by working the front desk and the books at random, with two people at once and as a sceptic."""
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.utils import timezone

from apps.billing.models import CashierShift, ChargeCode, FolioCharge
from apps.billing.reporting import day_bounds
from apps.core.tasks import run_night_audit
from apps.frontdesk.models import CheckIn
from apps.frontdesk.services import check_in_guest
from apps.reports.models import DailyStatistics, NightAudit
from tests.money_helpers import charge, client, make_folio, make_guest, make_hotel, make_res, user_for

pytestmark = pytest.mark.django_db


@pytest.fixture
def h():
    return make_hotel('DF', rooms=2)


@pytest.fixture
def c(h):
    return client(user_for(h['hotel'], 'MANAGER'))


def test_a_charge_sent_twice_is_one_charge(h, c):
    folio = make_folio(h, 0)
    code = ChargeCode.objects.create(code='MINI', name='Minibar', category='MINIBAR', is_taxable=False)
    url = f'/api/v1/billing/folios/{folio.pk}/add-charge/'
    body = {'charge_code_id': code.pk, 'unit_price': '5000', 'quantity': 2, 'idempotency_key': 'abc-12345678'}
    assert [c.post(url, body, format='json').status_code < 300 for _ in range(2)] == [True, True]
    assert FolioCharge.objects.filter(folio=folio, charge_code=code).count() == 1
    # the same key for something else is refused, not answered with the first charge
    assert c.post(url, {**body, 'unit_price': '6000'}, format='json').status_code == 409
    folio.refresh_from_db()
    assert folio.total_charges == 10000


@pytest.mark.parametrize('change', [
    {'unit_price': '9999999999.99', 'quantity': 9}, {'quantity': 100000}, {'description': 'x' * 300}])
def test_a_charge_that_does_not_fit_is_refused(h, c, change):
    folio = make_folio(h, 0)
    code = ChargeCode.objects.create(code='MINI', name='Minibar', category='MINIBAR', is_taxable=False)
    resp = c.post(f'/api/v1/billing/folios/{folio.pk}/add-charge/',
                  {'charge_code_id': code.pk, 'unit_price': '5000', 'quantity': 1, **change}, format='json')
    assert resp.status_code == 400, resp.data
    assert not FolioCharge.objects.filter(folio=folio, charge_code=code).exists()


@pytest.mark.parametrize('name', ['José', 'St. John', 'O', "N'golo", 'Mwana-Idi', '李'])
def test_names_of_real_people(c, name):
    resp = c.post('/api/v1/guests/', {'first_name': name, 'last_name': name, 'phone': '+255712000111',
                                      'id_type': 'PASSPORT', 'id_number': 'P1234567', 'nationality': 'TZ'}, format='json')
    assert resp.status_code == 201, resp.data


@pytest.mark.parametrize('name', ['', '  ', 'A1', '<b>x</b>', '--'])
def test_what_is_not_a_name(c, name):
    resp = c.post('/api/v1/guests/', {'first_name': name, 'last_name': 'Ali', 'phone': '+255712000111',
                                      'id_type': 'PASSPORT', 'id_number': 'P1234567'}, format='json')
    assert resp.status_code == 400 and 'first_name' in resp.data


def test_the_email_of_another_hotels_guest_is_free_and_not_told(h, c):
    other = make_hotel('DG')
    guest = make_guest(other['hotel'])
    guest.email = 'amina@example.com'
    guest.save()
    body = {'first_name': 'Amina', 'last_name': 'Juma', 'phone': '+255712000111', 'email': 'Amina@example.com',
            'id_type': 'PASSPORT', 'id_number': 'P1234567', 'nationality': 'TZ'}
    assert c.post('/api/v1/guests/', body, format='json').status_code == 201
    again = c.post('/api/v1/guests/', {**body, 'email': 'AMINA@example.com'}, format='json')
    assert again.status_code == 400 and 'email' in again.data


def test_dates_of_a_guest_in_the_house(h, c):
    res = make_res(h, nights=2)
    check_in_guest(res.pk, h['rooms'][0].pk, user_for(h['hotel'], 'MANAGER'))
    url = f'/api/v1/reservations/{res.pk}/'
    later = res.check_out_date + timedelta(days=1)
    assert c.patch(url, {'check_out_date': str(later)}, format='json').status_code == 200
    assert CheckIn.objects.get(reservation=res).expected_check_out == later
    assert c.patch(url, {'check_in_date': str(res.check_in_date + timedelta(days=1))}, format='json').status_code == 400
    res.refresh_from_db()
    res.status = 'CHECKED_OUT'
    res.save()
    assert c.patch(url, {'check_out_date': str(later + timedelta(days=1))}, format='json').status_code == 400


def test_reconciling_a_closed_shift_keeps_what_was_signed(h, c):
    shift = CashierShift.objects.create(
        user=user_for(h['hotel'], 'ACCOUNTANT'), property=h['hotel'], opening_balance=D(100),
        shift_start=timezone.now())
    acc = client(shift.user)
    assert acc.post(f'/api/v1/billing/cashier-shifts/{shift.pk}/close/', {'closing_balance': '90'}, format='json').status_code == 200
    shift.refresh_from_db()
    signed = (shift.closing_balance, shift.variance, shift.shift_end, shift.total_cash_received)
    resp = c.post(f'/api/v1/billing/cashier-shifts/{shift.pk}/reconcile/',
                  {'actual_cash': '100', 'actual_card': '0', 'notes': 'ten found'}, format='json')
    assert resp.status_code == 200, resp.data
    shift.refresh_from_db()
    assert (shift.closing_balance, shift.variance, shift.shift_end, shift.total_cash_received) == signed
    assert 'ten found' in shift.notes


def test_a_drink_after_the_night_audit_is_in_the_reports(h, c):
    folio = make_folio(h, 0)
    charge(folio, 10000, code='FOOD', category='FOOD')
    run_night_audit(h['hotel'].pk, now=day_bounds(h['hotel'], h['today'], h['today'])[1] - timedelta(minutes=20))
    assert DailyStatistics.objects.get(property=h['hotel'], date=h['today']).total_revenue == 10000
    charge(folio, 2500, code='FOOD', category='FOOD')
    day = h['today'].isoformat()
    for path, figure in (('reports/daily/?date=' + day, lambda d: d['total_revenue']),
                         (f'reports/summary/?start={day}&end={day}', lambda d: d['period']['total_revenue'])):
        resp = c.get('/api/v1/' + path)
        assert resp.status_code == 200 and figure(resp.data) == 12500, path


def test_the_manual_audit_leaves_a_closed_bill_alone_and_counts_like_the_automatic_one(h, c):
    res = make_res(h, nights=2)
    check_in_guest(res.pk, h['rooms'][0].pk, user_for(h['hotel'], 'MANAGER'))
    left = make_res(h, nights=1, rooms=(1,), status='CHECKED_OUT')
    folio = res.folio
    FolioCharge.objects.filter(folio=folio).delete()
    folio.recalculate_totals()
    type(folio).objects.filter(pk=folio.pk).update(status='CLOSED')
    audit = NightAudit.objects.create(property=h['hotel'], business_date=h['today'])
    resp = c.post(f'/api/v1/reports/night-audits/{audit.pk}/start/', {'force': True}, format='json')
    assert resp.status_code == 200, resp.data
    assert not FolioCharge.objects.filter(folio=folio).exists()
    audit.refresh_from_db()
    assert left and (audit.rooms_sold, audit.arrivals_count, audit.departures_count) == (1, 2, 0)
