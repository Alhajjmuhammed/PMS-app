"""A booking, an order, a salary advance and a repayment sent again after a lost answer are one entry."""
from datetime import timedelta

import pytest
from django.db import connection  # noqa: F401 (skipif)

from django.utils import timezone

from apps.channels.models import Channel
from apps.core.tasks import cleanup_old_activity_logs
from apps.payroll.models import LoanRepayment, StaffLoan
from apps.pos.models import MenuCategory, MenuItem, Outlet, POSOrder
from apps.properties.models import SentRequest
from apps.reservations.models import Reservation
from tests.money_helpers import client, make_hotel, user_for
from tests.test_payroll import Hotel
from tests.test_two_desks import together

KEY = 'key-0123456789'
BOOK, ORDER = '/api/v1/reservations/create/', '/api/v1/pos/orders/'


def booking(h, **kw):
    return {'guest_id': h['guest'].pk, 'room_type_id': h['rt'].pk, 'check_in_date': str(h['today']),
            'check_out_date': str(h['today'] + timedelta(days=2)), 'idempotency_key': KEY, **kw}


def menu(h):
    outlet = Outlet.objects.create(property=h['hotel'], name='Bar', code='BAR', outlet_type='BAR')
    item = MenuItem.objects.create(category=MenuCategory.objects.create(outlet=outlet, name='Drinks'), name='Soda', price=2000)
    return {'outlet': outlet.pk, 'items': [{'menu_item': item.pk, 'quantity': 2}], 'idempotency_key': KEY}


def is_one(c, url, body, rows, other):
    """Twice is one; the same key for something else is refused; without a key nothing changes."""
    first, again = (c.post(url, body, format='json') for _ in range(2))
    assert first.status_code == 201 and 'replayed' not in first.data, first.data
    assert again.status_code == 200 and again.data.pop('replayed') is True, again.data
    assert again.data['id'] == first.data['id'] and rows.count() == 1
    changed = c.post(url, {**body, **other}, format='json')
    assert (changed.status_code, changed.data['code']) == (409, 'IDEMPOTENCY_KEY_REUSED')
    body = {**body, 'idempotency_key': f'next-{body["idempotency_key"]}'}
    assert c.post(url, body, format='json').status_code == 201 and rows.count() == 2
    del body['idempotency_key']
    assert c.post(url, body, format='json').status_code == 201 and rows.count() == 3
    assert c.post(url, {**body, 'idempotency_key': 'no spaces!'}, format='json').status_code == 400


@pytest.mark.django_db
class TestOneEntry:
    def test_booking(self):
        h = make_hotel('SA', rooms=5)
        c = client(user_for(h['hotel'], 'FRONT_DESK'))
        is_one(c, BOOK, booking(h), Reservation.objects.all(), {'adults': 2})

    def test_the_last_room(self):
        """The repeat finds its booking, not "no rooms available"; and shows it as it is now."""
        h = make_hotel('SB', rooms=1)
        c = client(user_for(h['hotel']))
        pk = c.post(BOOK, booking(h), format='json').data['id']
        Reservation.objects.filter(pk=pk).update(adults=2)
        resp = c.post(BOOK, booking(h), format='json')
        assert (resp.status_code, resp.data['id'], resp.data['adults']) == (200, pk, 2)

    def test_a_refused_booking_may_be_tried_again_with_its_key(self):
        h = make_hotel('SC', rooms=1)
        c = client(user_for(h['hotel']))
        pk = c.post(BOOK, booking(h, idempotency_key='another-key'), format='json').data['id']
        assert c.post(BOOK, booking(h), format='json').data['code'] == 'NO_AVAILABILITY'
        Reservation.objects.filter(pk=pk).update(status='CANCELLED')
        assert c.post(BOOK, booking(h), format='json').status_code == 201

    def test_the_key_of_another_hotel_shows_nothing(self):
        a, b = make_hotel('SD'), make_hotel('SE')
        assert client(user_for(a['hotel'])).post(BOOK, booking(a), format='json').status_code == 201
        resp = client(user_for(b['hotel'])).post(BOOK, booking(b), format='json')
        assert (resp.status_code, set(resp.data)) == (409, {'error', 'code'})

    def test_a_connector_account_needs_no_key(self):
        h = make_hotel('SF')
        user = user_for(h['hotel'])
        Channel.objects.create(name='Channel', code='CH', connector_user=user)
        resp = client(user).post(BOOK, booking(h, idempotency_key='free text!'), format='json')
        assert resp.status_code == 201 and not SentRequest.objects.exists()

    def test_order(self):
        h = make_hotel('SG')
        c = client(user_for(h['hotel'], 'POS_STAFF'))
        body = menu(h)
        is_one(c, ORDER, body, POSOrder.objects.all(), {'table_number': '4'})
        is_one(c, f'{ORDER}create/', {'outlet_id': body['outlet'], 'idempotency_key': 'empty-order'},
               POSOrder.objects.filter(items=None), {'table_number': '4'})

    def test_advance_and_repayment(self):
        h = Hotel('SH')
        body = {'employee': h.employee(), 'name': 'Advance', 'amount': '100000', 'instalment': '20000',
                'given_on': '2026-11-05', 'first_month': '2026-11-01', 'idempotency_key': KEY}
        is_one(h.c, '/api/v1/payroll/advances/', body, StaffLoan.objects.all(), {'amount': '90000'})
        loan = StaffLoan.objects.first()
        is_one(h.c, f'/api/v1/payroll/advances/{loan.pk}/repay/', {'amount': '10000', 'note': 'cash', 'idempotency_key': KEY},
               LoanRepayment.objects.filter(loan=loan), {'amount': '9000'})

    def test_old_keys_are_cleaned_up(self):
        for key, days in (('old-key-1', 91), ('new-key-1', 2)):
            row = SentRequest.objects.create(kind='booking', key=key, digest='x')
            SentRequest.objects.filter(pk=row.pk).update(at=timezone.now() - timedelta(days=days))
        cleanup_old_activity_logs()
        assert [r.key for r in SentRequest.objects.all()] == ['new-key-1']


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif("connection.vendor != 'postgresql'", reason='needs PostgreSQL')
def test_at_the_same_moment():
    h, pay = make_hotel('SI', rooms=8), Hotel('SJ')
    desk, owner = user_for(h['hotel']), pay.owner
    advance = {'employee': pay.employee(), 'name': 'Advance', 'amount': '100000', 'instalment': '20000',
               'given_on': '2026-11-05', 'first_month': '2026-11-01'}
    order = menu(h)
    assert connection.vendor == 'postgresql'
    for i in range(6):
        for user, url, body, model in (
                (desk, BOOK, booking(h), Reservation), (desk, ORDER, order, POSOrder),
                (owner, '/api/v1/payroll/advances/', advance, StaffLoan)):
            body = {**body, 'idempotency_key': f'round-{i}-key'}
            out = together(*[lambda: client(user).post(url, body, format='json')] * 3)
            assert sorted(r.status_code for r in out) == [200, 200, 201], out
            assert len({r.data['id'] for r in out}) == 1 and model.objects.count() == i + 1
