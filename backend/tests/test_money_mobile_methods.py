"""Mobile money payments that staff received: M-Pesa, Mixx by Yas (Tigo Pesa), Airtel Money, HaloPesa."""
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.billing.models import CashierShift, Invoice, Payment
from tests.money_helpers import client, make_folio, make_hotel, pay_url, user_for

pytestmark = pytest.mark.django_db
METHODS = ('M_PESA', 'TIGO_PESA', 'AIRTEL_MONEY', 'HALOPESA')


@pytest.fixture
def h():
    return make_hotel()


@pytest.mark.parametrize('method', METHODS)
def test_method_needs_a_reference(h, method):
    folio = make_folio(h, 50000)
    c = client(user_for(h['hotel']))
    for ref in ({}, {'reference_number': '   '}):
        r = c.post(pay_url(folio), {'amount': '50000', 'payment_method': method, **ref}, format='json')
        assert r.status_code == 400 and r.data['code'] == 'REFERENCE_REQUIRED', r.data
        assert 'reference' in r.data['error'].lower()
    assert not Payment.objects.exists()
    r = c.post(pay_url(folio), {'amount': '50000', 'payment_method': method, 'reference_number': ' QX12AB '},
               format='json')
    assert r.status_code == 200, r.data
    assert r.data['balance'] == '0.00'
    assert Payment.objects.get().reference == 'QX12AB'
    assert r.data['payment']['payment_method'] == method


def test_invoice_payment_by_mobile_money(h):
    folio = make_folio(h, 80000)
    inv = Invoice.objects.create(invoice_number='INV-1', folio=folio, total=80000, subtotal=80000,
                                 bill_to_name='X', status='ISSUED')
    c = client(user_for(h['hotel']))
    url = f'/api/v1/billing/invoices/{inv.pk}/pay/'
    r = c.post(url, {'amount': '80000', 'payment_method': 'M_PESA'}, format='json')
    assert r.status_code == 400 and r.data['code'] == 'REFERENCE_REQUIRED'
    r = c.post(url, {'amount': '30000', 'payment_method': 'M_PESA', 'reference_number': 'A1'}, format='json')
    assert r.status_code == 200 and r.data['status'] == 'ISSUED'
    r = c.post(url, {'amount': '50000', 'payment_method': 'M_PESA', 'reference_number': 'A2'}, format='json')
    assert r.status_code == 200 and r.data['status'] == 'PAID'


def test_reference_too_long_is_a_400(h):
    folio = make_folio(h, 100)
    inv = Invoice.objects.create(invoice_number='INV-2', folio=folio, total=100, bill_to_name='X')
    c = client(user_for(h['hotel']))
    body = {'amount': '10', 'payment_method': 'M_PESA', 'reference_number': 'x' * 101}
    assert c.post(pay_url(folio), body, format='json').status_code == 400
    assert c.post(f'/api/v1/billing/invoices/{inv.pk}/pay/', body, format='json').status_code == 400


def test_shift_counts_mobile_money_apart_from_the_drawer(h):
    user = user_for(h['hotel'])
    shift = CashierShift.objects.create(user=user, property=h['hotel'], shift_start=timezone.now(),
                                        opening_balance=Decimal('10000'))
    folio = make_folio(h, 100000)
    c = client(user)
    c.post(pay_url(folio), {'amount': '30000', 'payment_method': 'CASH'}, format='json')
    c.post(pay_url(folio), {'amount': '70000', 'payment_method': 'HALOPESA', 'reference_number': 'H1'}, format='json')
    r = c.post(f'/api/v1/billing/cashier-shifts/{shift.pk}/close/', {'closing_balance': '40000'}, format='json')
    assert r.status_code == 200, r.data
    assert (r.data['total_cash_received'], r.data['total_mobile_received']) == ('30000.00', '70000.00')
    assert r.data['is_balanced'] is True and Decimal(r.data['total_received']) == 100000
    s = c.get(f'/api/v1/billing/cashier-shifts/{shift.pk}/summary/').data['summary']
    assert s['by_method']['HALOPESA'] == {'label': 'HaloPesa', 'count': 1, 'amount': 70000.0}
    r = c.post(f'/api/v1/billing/cashier-shifts/{shift.pk}/reconcile/',
               {'actual_cash': '30000', 'actual_card': '0', 'actual_mobile': '69000'}, format='json')
    assert r.data['reconciliation']['mobile_variance'] == -1000.0
    assert r.data['reconciliation']['total_variance'] == -1000.0
    # an app that does not send the mobile figure is not told about a shortage
    r = c.post(f'/api/v1/billing/cashier-shifts/{shift.pk}/reconcile/',
               {'actual_cash': '30000', 'actual_card': '0'}, format='json')
    assert r.data['reconciliation']['total_variance'] == 0.0


def test_other_property_cannot_pay(h):
    folio = make_folio(h, 100)
    c = client(user_for(make_hotel('OTH')['hotel']))
    r = c.post(pay_url(folio), {'amount': '10', 'payment_method': 'M_PESA', 'reference_number': 'x'}, format='json')
    assert r.status_code == 404 and not Payment.objects.exists()
