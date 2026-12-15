"""Paying with loyalty points and on a company account: real, or refused."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.billing.models import CashierShift, CompanyAccount, CompanySettlement, Payment
from apps.billing.reporting import received_total
from apps.guests.models import Company, LoyaltyProgram, LoyaltyTransaction
from tests.money_helpers import client, make_folio, make_guest, make_hotel, pay_url, user_for

pytestmark = pytest.mark.django_db
B = '/api/v1/billing'


@pytest.fixture
def h():
    return make_hotel()


@pytest.fixture
def c(h):
    return client(user_for(h['hotel']))


def post(c, path, **body):
    return c.post(f'{B}/{path}', body, format='json')


def pay(c, folio, amount, method, **extra):
    return c.post(pay_url(folio), {'amount': str(amount), 'payment_method': method, **extra}, format='json')


def program(h, value='100', **extra):
    return LoyaltyProgram.objects.create(property=h['hotel'], name='Club', point_value=value, **extra)


def account(h, limit=200000, **company):
    n = Company.objects.count()
    co = Company.objects.create(name=f'Safari {n}', code=f'SAF{n}{h["hotel"].code}', **company)
    return CompanyAccount.objects.create(property=h['hotel'], company=co, credit_limit=limit)


def options(c, folio):
    r = c.get(f'{B}/folios/{folio.pk}/payment-options/')
    assert r.status_code == 200, r.data
    return r.data, {m['value']: m for m in r.data['methods']}


# ── loyalty ──────────────────────────────────────────────────────────────────

def give(guest, points):
    guest.loyalty_points = points
    guest.save()


@pytest.mark.parametrize('setup', ['no program', 'no value', 'inactive', 'other hotel'])
def test_points_refused_when_they_have_no_value(h, c, setup):
    give(h['guest'], 10000)
    if setup == 'no value':
        program(h, value=None)
    elif setup == 'inactive':
        program(h, is_active=False)
    elif setup == 'other hotel':
        program(make_hotel('OTH'))
    folio = make_folio(h, 50000)
    r = pay(c, folio, 50000, 'LOYALTY')
    assert r.status_code == 400 and r.data['code'] == 'LOYALTY_NOT_AVAILABLE' and 'value' in r.data['error']
    _data, methods = options(c, folio)
    assert methods['LOYALTY']['available'] is False and methods['LOYALTY']['reason']
    h['guest'].refresh_from_db()
    assert h['guest'].loyalty_points == 10000 and not Payment.objects.exists()


def test_points_are_taken_and_given_back_on_void(h, c):
    program(h)
    give(h['guest'], 600)
    folio = make_folio(h, 50050)
    data, methods = options(c, folio)
    assert methods['LOYALTY']['available'] and data['loyalty']['max_amount'] == '50050.00'
    r = pay(c, folio, 50050, 'LOYALTY')
    assert r.status_code == 200 and r.data['balance'] == '0.00' and r.data['payment']['loyalty_points'] == 501
    h['guest'].refresh_from_db()
    assert h['guest'].loyalty_points == 99
    tx = LoyaltyTransaction.objects.get()
    assert (tx.transaction_type, tx.points, tx.balance_after) == ('REDEEM', -501, 99)
    assert received_total(h['hotel'], h['today']) == 0   # points are not money
    assert post(c, f"payments/{r.data['payment']['id']}/void/", reason='x').status_code == 200
    h['guest'].refresh_from_db()
    assert h['guest'].loyalty_points == 600 and LoyaltyTransaction.objects.count() == 2


def test_not_enough_points_changes_nothing(h, c):
    program(h)
    give(h['guest'], 499)
    folio = make_folio(h, 50000)
    r = pay(c, folio, 50000, 'LOYALTY')
    assert r.status_code == 400 and r.data['code'] == 'NOT_ENOUGH_POINTS' and r.data['needed'] == 500
    assert not Payment.objects.exists() and not LoyaltyTransaction.objects.exists()
    folio.refresh_from_db()
    assert folio.balance == 50000
    assert pay(c, folio, 49900, 'LOYALTY').status_code == 200


def test_points_never_pay_more_than_owed(h, c):
    program(h)
    give(h['guest'], 5000)
    assert pay(c, make_folio(h, 1000), 2000, 'LOYALTY').data['code'] == 'MORE_THAN_BALANCE'


def test_refund_gives_the_same_share_of_points_back(h, c):
    program(h, value='300')
    give(h['guest'], 100)
    folio = make_folio(h, 1000)
    pk = pay(c, folio, 1000, 'LOYALTY').data['payment']['id']   # 4 points
    assert post(c, f'payments/{pk}/refund/', amount='500', reason='x', payment_method='CASH').status_code == 400
    r = post(c, f'payments/{pk}/refund/', amount='333', reason='x')
    assert r.data['payment']['loyalty_points'] == -1
    second = post(c, f'payments/{pk}/refund/', amount='667', reason='x')
    assert second.data['payment']['loyalty_points'] == -3
    h['guest'].refresh_from_db()
    assert h['guest'].loyalty_points == 100
    # a refund made by mistake takes the points again
    assert post(c, f"payments/{second.data['payment']['id']}/void/", reason='x').status_code == 200
    h['guest'].refresh_from_db()
    assert h['guest'].loyalty_points == 97


def test_points_retry_takes_them_once(h, c):
    program(h)
    give(h['guest'], 100)
    folio = make_folio(h, 5000)
    for _ in range(2):
        assert pay(c, folio, 5000, 'LOYALTY', idempotency_key='loyal-key-1').status_code == 200
    h['guest'].refresh_from_db()
    assert h['guest'].loyalty_points == 50


def test_points_need_their_own_permission_and_module(h, c):
    program(h)
    give(h['guest'], 100)
    folio = make_folio(h, 5000)
    acc = client(user_for(h['hotel'], 'ACCOUNTANT'))
    assert pay(acc, folio, 100, 'LOYALTY').status_code == 403
    assert options(acc, folio)[1]['LOYALTY']['available'] is False
    h['hotel'].disabled_modules = ['loyalty']
    h['hotel'].save()
    owner = client(user_for(h['hotel'], 'ADMIN'))
    assert pay(owner, folio, 100, 'LOYALTY').status_code == 403


def test_guest_of_another_hotel_cannot_use_points(h, c):
    program(h)
    other = make_hotel('OTH')
    guest = make_guest(other['hotel'])
    give(guest, 1000)
    from tests.money_helpers import make_res
    folio = make_folio(h, 5000, res=make_res(h, guest=guest))
    assert pay(c, folio, 100, 'LOYALTY').data['code'] == 'LOYALTY_NOT_AVAILABLE'


def test_point_value_must_be_positive(h, c):
    url = '/api/v1/guests/loyalty/programs/'
    body = {'property': h['hotel'].pk, 'name': 'Club', 'points_per_currency': '1'}
    assert c.post(url, {**body, 'point_value': '0'}, format='json').status_code == 400
    r = c.post(url, {**body, 'point_value': '50'}, format='json')
    assert r.status_code == 201 and r.data['point_value'] == '50.00'


# ── company accounts ─────────────────────────────────────────────────────────

def test_city_ledger_needs_a_company(h, c):
    folio = make_folio(h, 50000)
    r = pay(c, folio, 50000, 'CITY_LEDGER')
    assert r.status_code == 400 and r.data['code'] == 'COMPANY_REQUIRED'
    assert options(c, folio)[1]['CITY_LEDGER']['available'] is False
    foreign = account(make_hotel('OTH'))
    assert pay(c, folio, 50000, 'CITY_LEDGER', company_account=foreign.pk).status_code == 400
    assert not Payment.objects.exists()


@pytest.mark.parametrize('off', ['account', 'company', 'ended', 'future'])
def test_city_ledger_needs_an_active_account(h, c, off):
    dates = {'ended': {'contract_end': h['today'] - timedelta(1)},
             'future': {'contract_start': h['today'] + timedelta(1)}}.get(off, {})
    acc = account(h, **dates)
    if off == 'account':
        acc.is_active = False
        acc.save()
    if off == 'company':
        Company.objects.update(is_active=False)
    folio = make_folio(h, 1000)
    r = pay(c, folio, 1000, 'CITY_LEDGER', company_account=acc.pk)
    assert r.status_code == 400 and r.data['code'] == 'COMPANY_NOT_ACTIVE'
    assert options(c, folio)[0]['company_accounts'] == []


def test_debt_is_recorded_limited_and_settled(h, c):
    acc = account(h, limit=200000)
    one, two = make_folio(h, 150000), make_folio(h, 100000)
    r = pay(c, one, 150000, 'CITY_LEDGER', company_account=acc.pk, reference_number='LPO 12')
    assert r.status_code == 200 and r.data['balance'] == '0.00'
    assert r.data['payment']['company_name'] == acc.company.name
    r = pay(c, two, 100000, 'CITY_LEDGER', company_account=acc.pk)
    assert r.status_code == 400 and r.data['code'] == 'CREDIT_LIMIT' and r.data['credit_left'] == '50000.00'
    assert options(c, two)[0]['company_accounts'][0]['credit_left'] == '50000.00'
    assert received_total(h['hotel'], h['today']) == 0   # nobody paid yet

    detail = c.get(f'{B}/company-accounts/{acc.pk}/').data
    assert detail['owed'] == '150000.00' and detail['bills'][0]['folio_number'] == one.folio_number
    assert post(c, f'company-accounts/{acc.pk}/settle/', amount='150001', payment_method='CASH').data[
        'code'] == 'SETTLEMENT_TOO_HIGH'
    assert post(c, f'company-accounts/{acc.pk}/settle/', amount='1', payment_method='CITY_LEDGER').data[
        'code'] == 'SETTLEMENT_METHOD'
    assert post(c, f'company-accounts/{acc.pk}/settle/', amount='1', payment_method='M_PESA').data[
        'code'] == 'REFERENCE_REQUIRED'
    assert post(c, f'company-accounts/{acc.pk}/settle/', amount='0', payment_method='CASH').status_code == 400
    body = {'amount': '100000', 'payment_method': 'CASH', 'idempotency_key': 'settle-key-1'}
    for _ in range(2):
        r = post(c, f'company-accounts/{acc.pk}/settle/', **body)
        assert r.status_code == 200 and r.data['owed'] == '50000.00'
    assert CompanySettlement.objects.count() == 1
    assert received_total(h['hotel'], h['today']) == 100000
    assert pay(c, two, 100000, 'CITY_LEDGER', company_account=acc.pk).status_code == 200

    pk = r.data['settlement']['id']
    assert post(c, f'company-settlements/{pk}/void/', reason='').status_code == 400
    r = post(c, f'company-settlements/{pk}/void/', reason='cheque bounced')
    assert r.data['owed'] == '250000.00' and r.data['settlements'][0]['status'] == 'VOIDED'
    assert post(c, f'company-settlements/{pk}/void/', reason='x').status_code == 409


def test_void_or_refund_lowers_the_company_debt(h, c):
    acc = account(h)
    folio = make_folio(h, 100000)
    pk = pay(c, folio, 100000, 'CITY_LEDGER', company_account=acc.pk).data['payment']['id']
    r = post(c, f'payments/{pk}/refund/', amount='30000', reason='x')
    assert r.status_code == 200 and r.data['payment']['company_account'] == acc.pk
    url = f'{B}/company-accounts/{acc.pk}/'
    assert c.get(url).data['owed'] == '70000.00'
    post(c, f"payments/{r.data['payment']['id']}/void/", reason='x')
    assert c.get(url).data['owed'] == '100000.00'
    post(c, f'payments/{pk}/void/', reason='x')
    assert c.get(url).data['owed'] == '0.00'


def test_no_limit_and_invoice_path(h, c):
    from apps.billing.models import Invoice
    acc = account(h, limit=None)
    folio = make_folio(h, 900000)
    inv = Invoice.objects.create(invoice_number='I1', folio=folio, total=900000, bill_to_name='X')
    url = f'{B}/invoices/{inv.pk}/pay/'
    body = {'amount': '900000', 'payment_method': 'CITY_LEDGER'}
    assert c.post(url, body, format='json').data['code'] == 'COMPANY_REQUIRED'
    r = c.post(url, {**body, 'company_account': acc.pk}, format='json')
    assert r.status_code == 200 and r.data['status'] == 'PAID'
    assert pay(c, make_folio(h, 10), 20, 'CITY_LEDGER', company_account=acc.pk).data['code'] == 'MORE_THAN_BALANCE'


def test_settlement_is_in_the_cashier_shift(h):
    user = user_for(h['hotel'])
    c = client(user)
    acc = account(h)
    pay(c, make_folio(h, 100000), 100000, 'CITY_LEDGER', company_account=acc.pk)
    shift = CashierShift.objects.create(user=user, property=h['hotel'], shift_start=timezone.now())
    post(c, f'company-accounts/{acc.pk}/settle/', amount='40000', payment_method='CASH')
    r = post(c, f'cashier-shifts/{shift.pk}/close/', closing_balance='40000')
    assert r.data['total_cash_received'] == '40000.00' and r.data['is_balanced'] is True
    s = c.get(f'{B}/cashier-shifts/{shift.pk}/summary/').data['summary']
    assert s['by_method']['CASH']['amount'] == 40000 and s['total_payments'] == 1


def test_opening_accounts(h, c):
    r = post(c, 'company-accounts/', name='Kili Tours', credit_limit='500000', phone='0712')
    assert r.status_code == 201 and r.data['owed'] == '0.00' and r.data['can_take_bills']
    assert post(c, 'company-accounts/', name='kili tours').data['code'] == 'ACCOUNT_EXISTS'
    assert post(c, 'company-accounts/').status_code == 400
    # the company is now known to the hotel, and only to this hotel
    other = client(user_for(make_hotel('OTH')['hotel']))
    assert [x['name'] for x in c.get('/api/v1/guests/companies/').data['results']] == ['Kili Tours']
    assert other.get('/api/v1/guests/companies/').data['results'] == []
    co = Company.objects.get()
    assert other.post(f'{B}/company-accounts/', {'company': co.pk}, format='json').status_code == 404
    pk = r.data['id']
    r = c.patch(f'{B}/company-accounts/{pk}/', {'credit_limit': '1', 'is_active': False}, format='json')
    assert r.data['credit_limit'] == '1.00' and not r.data['can_take_bills']
    assert other.get(f'{B}/company-accounts/').data == []
    for call in (other.get(f'{B}/company-accounts/{pk}/'),
                 other.patch(f'{B}/company-accounts/{pk}/', {'credit_limit': '9'}, format='json'),
                 other.post(f'{B}/company-accounts/{pk}/settle/', {'amount': '1', 'payment_method': 'CASH'},
                            format='json')):
        assert call.status_code == 404


def test_accountant_settles_but_does_not_open_accounts(h, c):
    acc = account(h)
    pay(c, make_folio(h, 100), 100, 'CITY_LEDGER', company_account=acc.pk)
    a = client(user_for(h['hotel'], 'ACCOUNTANT'))
    r = post(a, f'company-accounts/{acc.pk}/settle/', amount='100', payment_method='BANK_TRANSFER')
    assert r.status_code == 200
    assert post(a, 'company-accounts/', name='New').status_code == 403
    assert a.patch(f'{B}/company-accounts/{acc.pk}/', {'credit_limit': '9'}, format='json').status_code == 403
    assert post(a, f"company-settlements/{r.data['settlement']['id']}/void/", reason='x').status_code == 403


def test_voucher_needs_its_number(h, c):
    folio = make_folio(h, 1000)
    assert pay(c, folio, 1000, 'VOUCHER').data['code'] == 'REFERENCE_REQUIRED'
    r = pay(c, folio, 1000, 'VOUCHER', reference_number='V-77')
    assert r.status_code == 200 and received_total(h['hotel'], h['today']) == 0
    r = post(c, f"payments/{r.data['payment']['id']}/refund/", amount='1000', reason='x')
    assert r.status_code == 200 and r.data['payment']['reference'] == 'V-77'


def test_old_payments_without_company_or_points_can_still_be_corrected(h, c):
    folio = make_folio(h, 1000)
    old = [Payment.objects.create(folio=folio, amount=Decimal(100), payment_method=m)
           for m in ('CITY_LEDGER', 'LOYALTY')]
    assert post(c, f'payments/{old[0].pk}/void/', reason='x').status_code == 200
    assert post(c, f'payments/{old[1].pk}/refund/', amount='100', reason='x').data['balance'] == '1000.00'
