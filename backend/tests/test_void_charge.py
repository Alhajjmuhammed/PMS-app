"""A wrong charge is taken back with a reason: both lines stay, and all the figures follow."""
from datetime import timedelta

import pytest
from django.db import connection  # noqa: F401 (skipif)

from api.permission_registry import ROLE_DEFAULTS
from apps.accounts.models import ActivityLog
from apps.billing.models import RESTAURANT_CATEGORY, FolioCharge, Invoice
from apps.billing.reporting import day_bounds, day_revenue, revenue_by_date
from apps.billing.services import post_room_night, room_night_posted
from apps.core.tasks import run_night_audit
from tests.money_helpers import charge, client, make_folio, make_hotel, make_res, pay_url, user_for
from tests.test_invoice_document import pdf_text
from tests.test_two_desks import together

B = '/api/v1/billing'


@pytest.fixture
def h(db):
    return make_hotel(tax='18')


@pytest.fixture
def user(h):
    return user_for(h['hotel'])


@pytest.fixture
def c(user):
    return client(user)


def void(c, line, reason='wrong room', status=200, code=None):
    r = c.post(f'{B}/charges/{line.pk}/void/', {'reason': reason}, format='json')
    assert r.status_code == status and (code is None or r.data['code'] == code), r.data
    return r.data


def test_both_lines_stay_and_the_figures_follow(h, c, user):
    folio = make_folio(h, 100000, code='SPA')
    wrong = charge(folio, 20000, 'FOOD', 'FOOD')
    data = void(c, wrong, '  typed on the wrong bill ')
    assert (data['total_charges'], data['total_taxes'], data['balance']) == ('100000.00', '18000.00', '118000.00')
    rows = {r['id']: r for r in data['charges']}
    line = rows[data['charge']['id']]
    assert len(rows) == 3 and rows[wrong.pk]['amount'] == '20000.00'
    assert rows[wrong.pk]['voided'] == {'reason': 'typed on the wrong bill', 'by': user.get_full_name(),
                                        'date': str(h['today'])}
    assert (line['description'], line['amount'], line['tax_amount'], line['void_of'], line['voided']) == (
        'Voided: Food', '-20000.00', '-3600.00', wrong.pk, None)
    assert day_revenue(h['hotel'], h['today']) == {'room': 0, 'fb': 0, 'other': 100000, 'total': 100000}
    log = ActivityLog.objects.get(description__contains='voided')
    assert (log.user, log.property, log.extra['reason']) == (user, h['hotel'], 'typed on the wrong bill')
    assert (log.extra['charge'], log.extra['folio']) == (wrong.pk, folio.pk)


def test_the_printed_bill_shows_both_lines(h, c):
    folio = make_folio(h, 100000)
    void(c, charge(folio, 20000, 'FOOD', 'FOOD'), 'internal remark')
    doc = c.get(f'{B}/folios/{folio.pk}/document/').data
    assert [x['amount'] for x in doc['lines']] == ['100000.00', '20000.00', '-20000.00']
    assert [(x['taxable'], x['amount']) for x in doc['taxes']] == [('100000.00', '18000.00')]
    for lang, words in (('en', 'Voided: Food'), ('sw', 'Imefutwa: Food')):
        text = pdf_text(c.get(f'{B}/folios/{folio.pk}/export/?lang={lang}').content)
        assert words in text and 'internal remark' not in text


def test_an_older_charge_is_taken_off_today(h, c):
    """The day that is closed keeps its figures."""
    day = h['today'] - timedelta(days=3)
    folio = make_folio(h)
    wrong = charge(folio, 20000, 'FOOD', 'FOOD', charge_date=day)
    void(c, wrong)
    by_date = revenue_by_date(h['hotel'], day, h['today'])
    assert (by_date[day]['fb'], by_date[h['today']]['fb']) == (20000, -20000)


def test_the_tax_goes_back_as_it_was_charged(h, c):
    """Also when the tax changed since, or the line came from an order with untaxed goods."""
    folio = make_folio(h)
    line = charge(folio, 10000, 'FOOD', 'FOOD')
    FolioCharge.objects.filter(pk=line.pk).update(tax_amount=777)
    h['hotel'].taxes.update(rate=20)
    data = void(c, line)
    assert (data['total_taxes'], data['balance']) == ('0.00', '0.00')
    assert c.get(f'{B}/folios/{folio.pk}/document/').data['taxes'] == []


def test_refusals(h, c):
    folio = make_folio(h, 100000)
    first = folio.charges.get()
    void(c, first, ' ', 400)
    line = void(c, first)['charge']['id']
    void(c, first, status=409, code='ALREADY_VOIDED')
    void(c, FolioCharge.objects.get(pk=line), status=409, code='IS_VOID')
    food = charge(folio, 50000, 'REST', RESTAURANT_CATEGORY)
    void(c, food, status=409, code='RESTAURANT_CHARGE')
    other = charge(folio, 50000)
    c.post(f'{B}/folios/{folio.pk}/discounts/', {'discount_type': 'PERCENT', 'value': '10', 'reason': 'x'}, format='json')
    void(c, other, status=409, code='HAS_DISCOUNT')
    discount = folio.discounts.get()
    void(c, discount.lines.get(), status=409, code='IS_DISCOUNT')
    later = charge(folio, 3000)   # not part of the discount
    void(c, later)
    c.post(f'{B}/discounts/{discount.pk}/cancel/', {'reason': 'x'}, format='json')
    void(c, other)
    type(folio).objects.filter(pk=folio.pk).update(status='CLOSED')
    n = folio.charges.count()
    void(c, food, status=409)
    void(c, charge(make_folio(h), 1), status=200)
    last = FolioCharge(folio=folio, charge_code=first.charge_code, description='x', unit_price=1)
    last.save()
    void(c, last, status=409, code='FOLIO_CLOSED')
    assert folio.charges.count() == n + 1


def test_who_may(h):
    folio = make_folio(h, 1000)
    line = folio.charges.get()
    void(client(user_for(h['hotel'], 'FRONT_DESK')), line, status=403)
    void(client(user_for(h['hotel'], 'FRONT_DESK', ['billing.view', 'billing.charge', 'billing.discount'])), line, status=403)
    void(client(user_for(make_hotel('OTHER')['hotel'])), line, status=404)
    void(client(user_for(h['hotel'], 'FRONT_DESK', ['billing.view', 'billing.void'])), line)
    assert 'billing.void' in ROLE_DEFAULTS['MANAGER'] and 'billing.void' not in ROLE_DEFAULTS['ACCOUNTANT']


def test_invoices(h, c):
    """One that was issued stays as it is, a draft follows."""
    for status, total in (('ISSUED', 118000), ('PAID', 118000), ('DRAFT', 0)):
        folio = make_folio(h, 100000)
        inv = Invoice.objects.create(invoice_number=f'I-{status}', folio=folio, subtotal=100000, tax_amount=18000, total=118000,
                                     bill_to_name='X', status=status)
        if status == 'PAID':
            c.post(pay_url(folio), {'amount': '118000', 'payment_method': 'CASH'}, format='json')
        void(c, folio.charges.get())
        inv.refresh_from_db()
        assert (inv.status, inv.total) == (status, total)


def test_a_voided_night_is_not_posted_again(h, c):
    res = make_res(h, nights=2, status='CHECKED_IN')
    folio = make_folio(h, res=res)
    night = post_room_night(folio, res.rooms.get(), h['today'])
    void(c, night)
    assert room_night_posted(folio, res.rooms.get(), h['today'])
    run_night_audit(h['hotel'].pk, now=day_bounds(h['hotel'], h['today'], h['today'])[1] - timedelta(minutes=20))
    folio.refresh_from_db()
    assert folio.balance == 0 and folio.charges.count() == 2


def test_the_bill_of_a_departed_guest_closes_when_nothing_is_left(h, c):
    folio = make_folio(h, 1000, res=make_res(h, status='CHECKED_OUT'))
    assert void(c, folio.charges.get())['status'] == 'CLOSED'


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif("connection.vendor != 'postgresql'", reason='needs PostgreSQL')
def test_twice_at_the_same_moment():
    h = make_hotel('VC')
    c, folio = user_for(h['hotel']), make_folio(h)

    for _ in range(8):
        line = charge(folio, 1000)
        out = together(*[lambda: client(c).post(f'{B}/charges/{line.pk}/void/', {'reason': 'x'}, format='json')] * 2,
                       lambda: client(c).post(pay_url(folio), {'amount': '10', 'payment_method': 'CASH'}, format='json'))
        assert sorted(r.status_code for r in out[:2]) == [200, 409] and out[2].status_code == 200, out
    folio.refresh_from_db()
    assert folio.total_charges == 0 and folio.total_payments == 80
    assert FolioCharge.objects.filter(void_of__isnull=False).count() == 8
