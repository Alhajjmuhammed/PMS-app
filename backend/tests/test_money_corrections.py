"""Void, refund and discount: who may, what they do to the folio, the invoice and the reports."""
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.accounts.models import ActivityLog, RolePermissionSet
from apps.billing.adjustments import DISCOUNT_CODES
from apps.billing.models import CashierShift, ChargeCode, Folio, FolioDiscount, Invoice, Payment
from apps.billing.reporting import day_revenue, received_total
from apps.billing.services import close_folio
from tests.money_helpers import charge, client, make_folio, make_hotel, make_res, pay_url, user_for

pytestmark = pytest.mark.django_db
B = '/api/v1/billing'


@pytest.fixture
def h():
    return make_hotel(tax='18')


@pytest.fixture
def user(h):
    return user_for(h['hotel'])


@pytest.fixture
def c(user):
    return client(user)


def pay(c, folio, amount, method='CASH', **extra):
    r = c.post(pay_url(folio), {'amount': str(amount), 'payment_method': method, **extra}, format='json')
    assert r.status_code == 200, r.data
    return r.data['payment']['id']


def post(c, path, **body):
    return c.post(f'{B}/{path}', body, format='json')


# ── void ─────────────────────────────────────────────────────────────────────

def test_void_keeps_the_payment_and_restores_the_balance(h, c, user):
    folio = make_folio(h, 100000)   # 118,000 with tax
    inv = Invoice.objects.create(invoice_number='I1', folio=folio, total=118000, bill_to_name='X', status='ISSUED')
    pk = pay(c, folio, 118000)
    inv.refresh_from_db()
    assert inv.status == 'PAID'
    r = post(c, f'payments/{pk}/void/', reason='  typed on the wrong folio ')
    assert r.status_code == 200, r.data
    assert r.data['balance'] == '118000.00' and r.data['total_payments'] == '0.00'
    row = r.data['payments'][0]
    assert (row['status'], row['amount'], row['void_reason']) == ('VOIDED', '118000.00', 'typed on the wrong folio')
    assert row['voided_by_name'] and row['voided_at'] and row['refundable_amount'] == '0'
    inv.refresh_from_db()
    assert inv.status == 'ISSUED'
    log = ActivityLog.objects.filter(description__contains='voided').get()
    assert log.user == user and log.property == h['hotel'] and log.extra['reason'] == 'typed on the wrong folio'
    assert post(c, f'payments/{pk}/void/', reason='again').status_code == 409


def test_void_needs_a_reason(h, c):
    folio = make_folio(h, 1000)
    pk = pay(c, folio, 100)
    for body in ({}, {'reason': ''}, {'reason': '   '}):
        assert post(c, f'payments/{pk}/void/', **body).status_code == 400
    assert Payment.objects.get().status == 'COMPLETED'


def test_void_on_a_closed_folio_opens_it_again(h, c):
    folio = make_folio(h, 100000)
    pk = pay(c, folio, 118000)
    folio.refresh_from_db()
    close_folio(folio)
    r = post(c, f'payments/{pk}/void/', reason='card was refused later')
    assert r.data['status'] == 'OPEN' and r.data['balance'] == '118000.00' and r.data['close_date'] is None


# ── refund ───────────────────────────────────────────────────────────────────

def test_refund_is_a_row_of_its_own_and_is_counted_once(h, c):
    folio = make_folio(h, 100000)
    pk = pay(c, folio, 150000)
    r = post(c, f'payments/{pk}/refund/', amount='32000', reason='deposit too high')
    assert r.status_code == 200, r.data
    assert r.data['balance'] == '0.00' and r.data['total_payments'] == '118000.00'
    refund = r.data['payment']
    assert (refund['amount'], refund['refund_of'], refund['payment_method']) == ('-32000.00', pk, 'CASH')
    first = next(p for p in r.data['payments'] if p['id'] == pk)
    assert (first['amount'], first['status'], first['refundable_amount']) == ('150000.00', 'COMPLETED', '118000.00')
    assert received_total(h['hotel'], h['today']) == 118000


def test_refund_never_more_than_paid(h, c):
    folio = make_folio(h, 1000)
    pk = pay(c, folio, 1000)
    assert post(c, f'payments/{pk}/refund/', amount='600', reason='x').status_code == 200
    r = post(c, f'payments/{pk}/refund/', amount='401', reason='x')
    assert r.status_code == 400 and r.data['code'] == 'REFUND_TOO_HIGH' and r.data['refundable'] == '400.00'
    assert post(c, f'payments/{pk}/refund/', amount='400', reason='x').status_code == 200
    # a wrong refund can be voided; then the money is refundable again
    wrong = Payment.objects.order_by('-id').first()
    assert post(c, f'payments/{pk}/void/', reason='x').data['code'] == 'HAS_REFUNDS'
    r = post(c, f'payments/{wrong.pk}/void/', reason='not paid out')
    assert r.status_code == 200 and r.data['total_payments'] == '400.00'
    assert post(c, f'payments/{wrong.pk}/refund/', amount='1', reason='x').status_code == 400
    assert post(c, f'payments/{pk}/refund/', amount='400', reason='x').status_code == 200


def test_refund_other_method_reference_and_bad_input(h, c):
    folio = make_folio(h, 1000)
    pk = pay(c, folio, 1000, 'CREDIT_CARD')
    r = post(c, f'payments/{pk}/refund/', amount='10', reason='x', payment_method='M_PESA')
    assert r.data['code'] == 'REFERENCE_REQUIRED'
    r = post(c, f'payments/{pk}/refund/', amount='10', reason='x', payment_method='M_PESA', reference_number='Z')
    assert r.status_code == 200
    assert post(c, f'payments/{pk}/refund/', amount='10', reason='x',
                payment_method='VOUCHER').data['code'] == 'REFUND_METHOD'
    for bad in ('0', '-5', 'abc', None, '1e40'):
        assert post(c, f'payments/{pk}/refund/', amount=bad, reason='x').status_code == 400
    assert post(c, f'payments/{pk}/refund/', amount='10', reason='').status_code == 400


def test_refund_retry_is_recorded_once(h, c):
    folio = make_folio(h, 1000)
    pk = pay(c, folio, 1000)
    body = {'amount': '300', 'reason': 'x', 'idempotency_key': 'refund-key-1'}
    a, b = post(c, f'payments/{pk}/refund/', **body), post(c, f'payments/{pk}/refund/', **body)
    assert a.status_code == b.status_code == 200 and a.data['payment'] == b.data['payment'] and b.data['replayed']
    assert Payment.objects.count() == 2
    assert ActivityLog.objects.filter(description__contains='refunded').count() == 1


def test_refund_comes_out_of_the_drawer_of_who_paid_it(h, c, user):
    folio = make_folio(h, 1000)
    pk = pay(client(user_for(h['hotel'])), folio, 1000)
    shift = CashierShift.objects.create(user=user, property=h['hotel'], shift_start=timezone.now(),
                                        opening_balance=5000)
    post(c, f'payments/{pk}/refund/', amount='300', reason='x')
    r = post(c, f'cashier-shifts/{shift.pk}/close/', closing_balance='4700')
    assert r.data['is_balanced'] is True and r.data['total_cash_received'] == '-300.00'


def test_overpaid_folio_of_a_departed_guest_closes_when_refunded(h, c):
    res = make_res(h, status='CHECKED_OUT')
    folio = make_folio(h, 100000, res=res)
    pk = pay(c, folio, 120000)
    r = post(c, f'payments/{pk}/refund/', amount='2000', reason='change')
    assert r.data['balance'] == '0.00' and r.data['status'] == 'CLOSED' and r.data['close_date']


# ── discount ─────────────────────────────────────────────────────────────────

def test_percent_discount_takes_the_tax_down_too(h, c, user):
    folio = make_folio(h, 100000, code='ROOM', category='ROOM')
    charge(folio, 50000, 'FOOD', 'FOOD')
    inv = Invoice.objects.create(invoice_number='I1', folio=folio, subtotal=150000, tax_amount=27000, total=177000,
                                 bill_to_name='X', status='ISSUED')
    r = post(c, f'folios/{folio.pk}/discounts/', discount_type='PERCENT', value='10', reason='noisy room')
    assert r.status_code == 200, r.data
    assert (r.data['total_charges'], r.data['total_taxes'], r.data['balance']) == (
        '135000.00', '24300.00', '159300.00')
    d = r.data['discount']
    assert (d['amount'], d['tax_amount'], d['reason']) == ('15000.00', '2700.00', 'noisy room')
    assert d['created_by_name'] == user.get_full_name()
    inv.refresh_from_db()
    assert (inv.subtotal, inv.tax_amount, inv.total) == (135000, 24300, 159300)
    # each kind of revenue carries its own part, counted once
    assert day_revenue(h['hotel'], h['today']) == {'room': 90000, 'fb': 45000, 'other': 0, 'total': 135000}
    # a second 10% is on what is left
    r = post(c, f'folios/{folio.pk}/discounts/', discount_type='PERCENT', value='10', reason='again')
    assert r.data['discount']['amount'] == '13500.00'


def test_amount_discount_never_below_zero(h, c):
    folio = make_folio(h, 100000)
    r = post(c, f'folios/{folio.pk}/discounts/', discount_type='AMOUNT', value='100000.01', reason='x')
    assert r.status_code == 400 and r.data['code'] == 'DISCOUNT_TOO_HIGH'
    r = post(c, f'folios/{folio.pk}/discounts/', discount_type='PERCENT', value='101', reason='x')
    assert r.status_code == 400
    r = post(c, f'folios/{folio.pk}/discounts/', discount_type='AMOUNT', value='100000', reason='free stay')
    assert r.data['balance'] == '0.00' and r.data['total_taxes'] == '0.00'
    r = post(c, f'folios/{folio.pk}/discounts/', discount_type='AMOUNT', value='1', reason='x')
    assert r.status_code == 400 and r.data['code'] == 'NOTHING_TO_DISCOUNT'


@pytest.mark.parametrize('amounts,value', [(('33.33', '33.33', '33.34'), '99.99'), (('0.01', '0.01', '99.98'), '50'),
                                           (('10', '20', '30.05'), '0.01'), (('0.03', '0.03', '0.03'), '0.05')])
def test_discount_parts_add_up_to_the_cent(h, c, amounts, value):
    folio = make_folio(h)
    for amount, cat in zip(amounts, ('ROOM', 'FOOD', 'SPA')):
        charge(folio, amount, cat, cat)
    before = sum(map(Decimal, amounts))
    r = post(c, f'folios/{folio.pk}/discounts/', discount_type='AMOUNT', value=value, reason='x')
    assert r.status_code == 200, r.data
    folio.refresh_from_db()
    assert folio.total_charges == before - Decimal(value) and folio.total_taxes >= 0


def test_discount_needs_reason_and_valid_numbers(h, c):
    folio = make_folio(h, 1000)
    url = f'folios/{folio.pk}/discounts/'
    for body in ({'discount_type': 'AMOUNT', 'value': '10'}, {'discount_type': 'AMOUNT', 'value': '-1', 'reason': 'x'},
                 {'discount_type': 'OTHER', 'value': '1', 'reason': 'x'}, {'discount_type': 'AMOUNT', 'reason': 'x'},
                 {'discount_type': 'PERCENT', 'value': '0.0001', 'reason': 'x'}):
        assert post(c, url, **body).status_code == 400, body
    assert not FolioDiscount.objects.exists()


def test_cancel_discount(h, c):
    folio = make_folio(h, 100000)
    r = post(c, f'folios/{folio.pk}/discounts/', discount_type='AMOUNT', value='20000', reason='x')
    pk = r.data['discount']['id']
    assert post(c, f'discounts/{pk}/cancel/', reason='').status_code == 400
    r = post(c, f'discounts/{pk}/cancel/', reason='wrong guest')
    assert r.data['balance'] == '118000.00' and r.data['discounts'][0]['cancel_reason'] == 'wrong guest'
    assert post(c, f'discounts/{pk}/cancel/', reason='x').status_code == 409


def test_discount_retry_is_recorded_once(h, c):
    folio = make_folio(h, 1000)
    body = {'discount_type': 'AMOUNT', 'value': '100', 'reason': 'x', 'idempotency_key': 'disc-key-1'}
    assert [post(c, f'folios/{folio.pk}/discounts/', **body).data['replayed'] for _ in range(2)] == [False, True]
    assert FolioDiscount.objects.count() == 1


def test_discount_codes_cannot_be_posted_by_hand(h, c):
    folio = make_folio(h, 1000)
    post(c, f'folios/{folio.pk}/discounts/', discount_type='AMOUNT', value='100', reason='x')
    cc = ChargeCode.objects.get(code__in=DISCOUNT_CODES)
    assert cc.pk not in [x['id'] for x in c.get(f'{B}/charge-codes/').data['results']]
    r = post(c, f'folios/{folio.pk}/add-charge/', charge_code_id=cc.pk, unit_price='5', quantity=1)
    assert r.status_code == 400


def test_discount_on_a_paid_bill_leaves_a_credit_to_refund(h, c):
    folio = make_folio(h, 100000)
    pk = pay(c, folio, 118000)
    folio.refresh_from_db()
    close_folio(folio)
    r = post(c, f'folios/{folio.pk}/discounts/', discount_type='AMOUNT', value='10000', reason='complaint')
    assert r.data['balance'] == '-11800.00' and r.data['status'] == 'OPEN'
    assert post(c, f'payments/{pk}/refund/', amount='11800', reason='complaint').data['balance'] == '0.00'


# ── who may, and whose ───────────────────────────────────────────────────────

ACTIONS = [('payments/{p}/void/', {'reason': 'x'}), ('payments/{p}/refund/', {'reason': 'x', 'amount': '1'}),
           ('folios/{f}/discounts/', {'reason': 'x', 'discount_type': 'AMOUNT', 'value': '1'}),
           ('discounts/{d}/cancel/', {'reason': 'x'})]


@pytest.mark.parametrize('path,body', ACTIONS)
def test_managers_and_above_of_this_hotel_only(h, c, path, body):
    folio = make_folio(h, 1000)
    pk = pay(c, folio, 100)
    d = post(c, f'folios/{folio.pk}/discounts/', discount_type='AMOUNT', value='5', reason='x').data['discount']['id']
    path = path.format(p=pk, f=folio.pk, d=d)
    for role in ('FRONT_DESK', 'ACCOUNTANT', 'POS_STAFF', 'HOUSEKEEPING'):
        assert post(client(user_for(h['hotel'], role)), path, **body).status_code == 403, role
    other = make_hotel('OTH')
    for role in ('ADMIN', 'MANAGER'):
        assert post(client(user_for(other['hotel'], role)), path, **body).status_code == 404
    assert post(client(user_for(h['hotel'], 'ADMIN')), path, **body).status_code == 200


def test_saved_manager_permissions_get_the_new_codes(h):
    import importlib
    from django.apps import apps
    row = RolePermissionSet.objects.create(property=h['hotel'], role_code='MANAGER',
                                           permissions=['billing.payment', 'billing.view'])
    other = RolePermissionSet.objects.create(property=make_hotel('O2')['hotel'], role_code='MANAGER',
                                             permissions=['frontdesk.checkout', 'rooms.view'])
    importlib.import_module('apps.accounts.migrations.0006_manager_money_permissions').add_codes(apps, None)
    row.refresh_from_db()
    other.refresh_from_db()
    assert set(row.permissions) == {'billing.payment', 'billing.view', 'billing.void', 'billing.refund',
                                    'billing.discount'}
    assert set(other.permissions) == {'frontdesk.checkout', 'rooms.view', 'frontdesk.checkout_unpaid'}


# ── reports ──────────────────────────────────────────────────────────────────

def test_both_night_audits_and_dashboards_count_the_same(h, c, monkeypatch):
    from apps.core.tasks import _audit_property_date
    res = make_res(h, nights=1, status='CHECKED_IN')
    folio = make_folio(h, res=res)
    from apps.billing.services import post_room_night
    post_room_night(folio, res.rooms.get(), h['today'])
    charge(folio, 20000, 'FOOD', 'FOOD')
    post(c, f'folios/{folio.pk}/discounts/', discount_type='PERCENT', value='10', reason='x')
    wrong, good = pay(c, folio, 5000), pay(c, folio, 60000)
    post(c, f'payments/{wrong}/void/', reason='x')
    post(c, f'payments/{good}/refund/', amount='10000', reason='x')
    pay(c, folio, 7000, 'VOUCHER', reference_number='V1')

    from apps.reports.models import DailyStatistics, NightAudit
    day = h['today'].isoformat()

    def shown():
        """(revenue, money received) everywhere a person can read it."""
        get = lambda path, **q: c.get(f'/api/v1/{path}', q).data
        desk, board = get('frontdesk/dashboard-stats/'), get('reports/dashboard/')
        daily, summary = get('reports/daily/', date=day), get('reports/summary/', start=day, end=day)
        report = get('reports/revenue/', start=day, end=day)
        assert [x['amount'] for x in daily['received_by_currency']] == ['50000.00']
        parts = [(x['room_revenue'], x['fb_revenue'], x['other_revenue'])
                 for x in (daily, summary['period'], report['data'][0], report['totals'])]
        assert parts == [(90000, 18000, 0)] * 4
        return {(desk['revenue_today'], desk['money_received_today']), (board['revenue'], board['money_received']),
                (board['total_revenue'], board['money_received']), (daily['total_revenue'], daily['money_received']),
                (summary['today']['revenue'], summary['today']['money_received']),
                (summary['period']['total_revenue'], summary['period']['money_received']),
                (report['totals']['total'], report['totals']['money_received']),
                (report['data'][0]['total'], report['data'][0]['money_received'])}, daily['adr'], daily['revpar']

    before = shown()
    assert before[0] == {(108000, 50000)}
    _audit_property_date(h['hotel'], h['today'])
    assert DailyStatistics.objects.filter(property=h['hotel'], date=h['today']).exists()
    assert shown() == before   # the audit changes none of the figures
    auto = NightAudit.objects.get(business_date=h['today'])
    got = (auto.room_revenue, auto.fb_revenue, auto.total_revenue, auto.payments_collected)
    assert got == (90000, 18000, 108000, 50000)
    from api.v1.reports.views import StartNightAuditView
    StartNightAuditView()._run_audit_steps(auto, user_for(h['hotel']))
    auto.refresh_from_db()
    assert (auto.room_revenue, auto.fb_revenue, auto.total_revenue, auto.payments_collected) == got


def test_pdf_of_a_folio_with_a_discount(h, c):
    folio = make_folio(h, 100000)
    post(c, f'folios/{folio.pk}/discounts/', discount_type='AMOUNT', value='20000', reason='internal words')
    r = c.get(f'{B}/folios/{folio.pk}/export/')
    assert r.status_code == 200 and r['Content-Type'] == 'application/pdf'
    assert not Folio.objects.get(pk=folio.pk).charges.filter(description__contains='internal').exists()


def test_a_guest_shows_the_stays_and_charges(h, c):
    """Both were always 0: nothing filled them in."""
    from apps.reservations.models import Reservation
    folio = make_folio(h, res=make_res(h))
    charge(folio, 100000)
    folio.refresh_from_db()
    guest = folio.guest
    Reservation.objects.filter(pk=folio.reservation_id).update(status='CHECKED_OUT')
    expected = (Reservation.objects.filter(guest=guest, status='CHECKED_OUT').count(), f'{folio.total_charges:.2f}')
    rows = c.get('/api/v1/guests/').data
    row = next(x for x in rows.get('results', rows) if x['id'] == guest.pk)
    one = c.get(f'/api/v1/guests/{guest.pk}/').data
    assert (row['total_stays'], row['total_revenue']) == (one['total_stays'], one['total_revenue']) == expected
    assert expected[0] == 1 and Decimal(expected[1]) >= 100000


def test_rooms_to_clean_are_known_for_today_only(h, c):
    from apps.rooms.models import Room
    room = Room.objects.filter(hotel=h['hotel']).first()
    Room.objects.filter(pk=room.pk).update(status='VD')
    assert c.get('/api/v1/reports/daily/', {'date': h['today'].isoformat()}).data['dirty_rooms'] == 1
    assert 'dirty_rooms' not in c.get('/api/v1/reports/daily/', {'date': '2026-01-01'}).data
