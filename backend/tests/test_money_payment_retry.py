"""A payment sent again after a dropped connection is recorded once (idempotency key)."""
import uuid

import pytest
from django.db import IntegrityError, transaction

from apps.billing.models import Invoice, Payment
from tests.money_helpers import client, make_folio, make_hotel, pay_url, user_for

pytestmark = pytest.mark.django_db


@pytest.fixture
def h():
    return make_hotel()


@pytest.fixture
def c(h):
    return client(user_for(h['hotel']))


def body(key=None, amount='50000', **extra):
    out = {'amount': amount, 'payment_method': 'CASH', **extra}
    if key:
        out['idempotency_key'] = key
    return out


def test_retry_returns_the_first_payment(h, c):
    folio, key = make_folio(h, 80000), str(uuid.uuid4())
    first = c.post(pay_url(folio), body(key), format='json')
    again = c.post(pay_url(folio), body(key), format='json')
    assert first.status_code == again.status_code == 200
    assert first.data['payment'] == again.data['payment']
    assert (first.data['replayed'], again.data['replayed']) == (False, True)
    assert Payment.objects.count() == 1 and again.data['balance'] == '30000.00'


def test_key_may_come_in_the_header(h, c):
    folio, key = make_folio(h, 80000), str(uuid.uuid4())
    for _ in range(2):
        assert c.post(pay_url(folio), body(), format='json', HTTP_IDEMPOTENCY_KEY=key).status_code == 200
    assert Payment.objects.count() == 1


def test_retry_after_the_folio_was_closed_or_invoice_paid(h, c):
    folio, key = make_folio(h, 50000), str(uuid.uuid4())
    inv = Invoice.objects.create(invoice_number='I1', folio=folio, total=50000, bill_to_name='X')
    url = f'/api/v1/billing/invoices/{inv.pk}/pay/'
    first = c.post(url, body(key), format='json')
    assert first.status_code == 200 and first.data['status'] == 'PAID', first.data
    assert c.post(f'/api/v1/billing/folios/{folio.pk}/close/').status_code == 200
    again = c.post(url, body(key), format='json')
    assert again.status_code == 200 and again.data['payment'] == first.data['payment'] and again.data['replayed']
    # a new payment on the paid invoice is still refused
    assert c.post(url, body(str(uuid.uuid4())), format='json').status_code == 400
    assert Payment.objects.count() == 1


def test_same_key_for_something_else_is_refused(h, c):
    folio, key = make_folio(h, 80000), str(uuid.uuid4())
    c.post(pay_url(folio), body(key), format='json')
    r = c.post(pay_url(folio), body(key, amount='10000'), format='json')
    assert r.status_code == 409 and r.data['code'] == 'IDEMPOTENCY_KEY_REUSED'
    assert r.data['existing_id'] == Payment.objects.get().pk


def test_refused_payment_does_not_use_up_the_key(h, c):
    folio, key = make_folio(h, 80000), str(uuid.uuid4())
    r = c.post(pay_url(folio), body(key, payment_method='M_PESA'), format='json')
    assert r.status_code == 400
    r = c.post(pay_url(folio), body(key, payment_method='M_PESA', reference_number='R1'), format='json')
    assert r.status_code == 200 and r.data['replayed'] is False


def test_key_is_per_folio_and_property(h, c):
    key = str(uuid.uuid4())
    other = make_hotel('OTH')
    a, b, foreign = make_folio(h, 80000), make_folio(h, 80000), make_folio(other, 80000)
    assert c.post(pay_url(a), body(key), format='json').status_code == 200
    r = c.post(pay_url(b), body(key), format='json')
    assert r.status_code == 200 and r.data['replayed'] is False
    r = client(user_for(other['hotel'])).post(pay_url(foreign), body(key), format='json')
    assert r.status_code == 200 and r.data['replayed'] is False
    assert Payment.objects.count() == 3
    # and nobody reads another hotel's payment with its key
    assert c.post(pay_url(foreign), body(key), format='json').status_code == 404


def test_old_apps_without_a_key_still_work(h, c):
    folio = make_folio(h, 80000)
    for _ in range(2):   # two real payments of the same amount
        r = c.post(pay_url(folio), body(amount='20000'), format='json')
        assert r.status_code == 200 and r.data['replayed'] is False
    assert Payment.objects.count() == 2


@pytest.mark.parametrize('key', ['x', 'a' * 65, 'spaces are bad', 12345678, ['12345678']])
def test_bad_key_is_a_400(h, c, key):
    assert c.post(pay_url(make_folio(h, 100)), body(key), format='json').status_code == 400
    assert not Payment.objects.exists()


def test_database_refuses_a_second_payment_with_the_key(h):
    folio = make_folio(h, 100)
    Payment.objects.create(folio=folio, amount=1, payment_method='CASH', idempotency_key='k' * 10)
    with pytest.raises(IntegrityError), transaction.atomic():
        Payment.objects.create(folio=folio, amount=1, payment_method='CASH', idempotency_key='k' * 10)
