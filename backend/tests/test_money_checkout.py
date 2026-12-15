"""A guest who owes money does not leave unnoticed, whichever screen checks him out."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.accounts.models import ActivityLog
from apps.billing.models import Folio, FolioCharge, Invoice
from apps.frontdesk.models import CheckIn, CheckOut
from apps.housekeeping.models import HousekeepingTask
from apps.pos.models import Outlet, POSOrder
from apps.reservations.models import ReservationLog

from .money_helpers import charge, client, make_folio, make_hotel, make_res, pay_url, user_for

pytestmark = pytest.mark.django_db
D = Decimal
PATHS = ('web', 'mobile', 'mobile_id', 'list')


@pytest.fixture
def h():
    return make_hotel()


def stay(h, nights_ago=0, nights=1, rate=100000, room=0):
    """A guest in house since ``nights_ago`` days; nothing posted yet."""
    res = make_res(h, nights=nights, start=-nights_ago, status='CHECKED_IN', rate=rate, rooms=(room,))
    check_in = CheckIn.objects.create(
        reservation=res, room=h['rooms'][room], guest=res.guest, expected_check_out=res.check_out_date,
        registration_number=f'REG-{res.pk}', check_in_time=timezone.now() - timedelta(days=nights_ago))
    type(h['rooms'][room]).objects.filter(pk=h['rooms'][room].pk).update(status='OC', fo_status='OCCUPIED')
    return res, check_in


def out(c, path, res, check_in, **body):
    url, body = {
        'web': (f'/api/v1/reservations/{res.pk}/checkout/', body),
        'mobile': (f'/api/v1/frontdesk/check-out/{res.pk}/', body),
        'mobile_id': ('/api/v1/frontdesk/check-out/', {'check_in_id': check_in.pk, **body}),
        'list': ('/api/v1/frontdesk/check-outs/', {'check_in': check_in.pk, **body}),
    }[path]
    return c.post(url, body, format='json')


def assert_in_house(h, res):
    res.refresh_from_db()
    h['rooms'][0].refresh_from_db()
    assert res.status == 'CHECKED_IN' and h['rooms'][0].fo_status == 'OCCUPIED'
    assert not CheckOut.objects.exists()


@pytest.mark.parametrize('path', PATHS)
def test_unpaid_bill_blocks_every_path(h, path):
    res, ci = stay(h)
    folio = make_folio(h, 250000, res=res)
    r = out(client(user_for(h['hotel'], 'FRONT_DESK')), path, res, ci)
    assert r.status_code == 409, r.data
    assert r.data['code'] == 'UNPAID_BALANCE' and r.data['amount'] == '250000.00'
    assert r.data['folio_id'] == folio.pk and r.data['can_allow_unpaid'] is False
    assert 'TZS 250,000' in r.data['error']
    assert_in_house(h, res)


@pytest.mark.parametrize('path', PATHS)
def test_front_desk_cannot_allow_it(h, path):
    res, ci = stay(h)
    make_folio(h, 250000, res=res)
    r = out(client(user_for(h['hotel'], 'FRONT_DESK')), path, res, ci, allow_unpaid=True, reason='He is a friend')
    assert r.status_code == 403 and r.data['permission'] == 'frontdesk.checkout_unpaid'
    assert_in_house(h, res)


@pytest.mark.parametrize('path', PATHS)
def test_manager_allows_it_with_a_reason_and_the_debt_stays(h, path):
    res, ci = stay(h)
    folio = make_folio(h, 250000, res=res)
    manager = user_for(h['hotel'], 'MANAGER')
    c = client(manager)
    r = out(c, path, res, ci)
    assert r.status_code == 409 and r.data['can_allow_unpaid'] is True
    r = out(c, path, res, ci, allow_unpaid=True, reason='  ')
    assert r.status_code == 400 and r.data['code'] == 'REASON_REQUIRED'
    assert_in_house(h, res)

    r = out(c, path, res, ci, allow_unpaid=True, reason='Company pays on Monday')
    assert r.status_code in (200, 201), r.data
    record = CheckOut.objects.get()
    assert (record.unpaid_amount, record.unpaid_reason, record.unpaid_allowed_by) == (
        250000, 'Company pays on Monday', manager)
    assert record.balance == 250000
    folio.refresh_from_db()
    assert folio.status == 'OPEN' and folio.balance == 250000
    log = ReservationLog.objects.get(action='CHECKED_OUT_UNPAID')
    assert log.user == manager and log.new_value == '250000.00'
    assert ActivityLog.objects.filter(description__contains='Company pays on Monday', property=h['hotel']).exists()
    shown = c.get(f'/api/v1/billing/folios/{folio.pk}/').data['left_unpaid']
    assert shown['amount'] == '250000.00' and shown['reason'] == 'Company pays on Monday'

    # the debt is paid later: the folio closes by itself
    assert c.post(pay_url(folio), {'amount': '250000', 'payment_method': 'CASH'}, format='json').status_code == 200
    folio.refresh_from_db()
    assert folio.status == 'CLOSED'


@pytest.mark.parametrize('path', PATHS)
def test_paid_guest_leaves(h, path):
    res, ci = stay(h)
    folio = make_folio(h, 250000, res=res)
    user = user_for(h['hotel'], 'FRONT_DESK')
    client(user_for(h['hotel'], 'MANAGER')).post(pay_url(folio), {'amount': '250000', 'payment_method': 'CASH'},
                                                 format='json')
    r = out(client(user), path, res, ci)
    assert r.status_code in (200, 201), r.data
    assert r.data['warnings'] == [] and r.data['unpaid_amount'] == '0.00'
    res.refresh_from_db()
    folio.refresh_from_db()
    room = h['rooms'][0]
    room.refresh_from_db()
    assert res.status == 'CHECKED_OUT' and (room.status, room.fo_status) == ('VD', 'VACANT')
    assert folio.status == 'CLOSED' and folio.close_date == h['today'] and folio.closed_by == user
    invoice = Invoice.objects.get(folio=folio)
    assert invoice.total == 250000 and invoice.status == 'PAID'
    assert HousekeepingTask.objects.filter(room=room).count() == 1
    assert CheckOut.objects.get().unpaid_allowed_by is None
    assert out(client(user), path, res, ci).status_code == 400   # only once
    assert CheckOut.objects.count() == 1


def test_saying_allow_unpaid_without_a_debt_records_nothing(h):
    res, ci = stay(h)
    make_folio(h, res=res)
    r = out(client(user_for(h['hotel'], 'MANAGER')), 'web', res, ci, allow_unpaid=True, reason='x')
    assert r.status_code == 200 and CheckOut.objects.get().unpaid_reason == ''
    assert not ReservationLog.objects.filter(action='CHECKED_OUT_UNPAID').exists()


def test_nights_not_posted_yet_are_charged_first(h):
    """The audit of last night did not run: the guest still pays for it."""
    res, ci = stay(h, nights_ago=2, nights=2)
    folio = make_folio(h, res=res)
    c = client(user_for(h['hotel'], 'FRONT_DESK'))
    url = f'/api/v1/reservations/{res.pk}/checkout/'
    seen = c.get(url)
    assert seen.status_code == 200, seen.data
    assert seen.data['amount'] == '200000.00' and len(seen.data['unposted_nights']) == 2
    assert FolioCharge.objects.count() == 0   # looking changes nothing

    assert out(c, 'web', res, ci).data['amount'] == '200000.00'
    out(c, 'mobile', res, ci)
    folio.refresh_from_db()
    assert folio.total_charges == 200000 and FolioCharge.objects.count() == 2   # once, and kept for the payment
    assert c.get(url).data['unposted_nights'] == []


def test_prepare_completes_the_bill_without_checking_out(h):
    res, ci = stay(h, nights_ago=1)
    make_folio(h, res=res)
    c = client(user_for(h['hotel'], 'FRONT_DESK'))
    r = c.post(f'/api/v1/reservations/{res.pk}/checkout/', {'prepare': True}, format='json')
    assert r.status_code == 200 and r.data['amount'] == '100000.00' and r.data['unposted_nights'] == []
    assert_in_house(h, res)


def test_tax_of_unposted_nights_is_in_the_amount():
    h = make_hotel('TAX', tax='18')
    res, ci = stay(h, nights_ago=1)
    make_folio(h, res=res)
    c = client(user_for(h['hotel'], 'FRONT_DESK'))
    assert c.get(f'/api/v1/reservations/{res.pk}/checkout/').data['amount'] == '118000.00'
    assert out(c, 'web', res, ci).data['amount'] == '118000.00'


def test_bill_closed_before_the_last_night(h):
    res, ci = stay(h, nights_ago=1)
    folio = make_folio(h, res=res)
    Folio.objects.filter(pk=folio.pk).update(status='CLOSED')
    r = out(client(user_for(h['hotel'], 'FRONT_DESK')), 'mobile', res, ci)
    assert r.status_code == 409 and r.data['amount'] == '100000.00'
    folio.refresh_from_db()
    assert folio.status == 'OPEN'


def test_stay_without_a_folio(h):
    res, ci = stay(h, nights_ago=1)
    c = client(user_for(h['hotel'], 'FRONT_DESK'))
    assert c.get(f'/api/v1/reservations/{res.pk}/checkout/').data['amount'] == '100000.00'
    r = out(c, 'web', res, ci)
    assert r.status_code == 409 and Folio.objects.get(reservation=res).pk == r.data['folio_id']


def test_money_owed_to_the_guest_is_not_lost(h):
    res, ci = stay(h)
    folio = make_folio(h, 100000, res=res)
    c = client(user_for(h['hotel'], 'MANAGER'))
    paid = c.post(pay_url(folio), {'amount': '150000', 'payment_method': 'CASH'}, format='json').data
    r = out(c, 'web', res, ci)
    assert r.status_code == 200, r.data
    assert r.data['warnings'][0]['code'] == 'CREDIT' and r.data['warnings'][0]['amount'] == '50000.00'
    folio.refresh_from_db()
    assert folio.status == 'OPEN' and folio.balance == -50000
    r = c.post(f'/api/v1/billing/folios/{folio.pk}/close/', {}, format='json')
    assert r.status_code == 400 and 'owes the guest' in r.data['error']
    r = c.post(f"/api/v1/billing/payments/{paid['payment']['id']}/refund/", {'amount': '50000', 'reason': 'Change'},
               format='json')
    assert r.status_code == 200 and r.data['status'] == 'CLOSED'


def test_second_folio_of_the_stay_counts(h):
    res, ci = stay(h)
    make_folio(h, res=res)
    extra = make_folio(h, 30000, guest=res.guest)
    r = out(client(user_for(h['hotel'], 'FRONT_DESK')), 'web', res, ci)
    assert r.status_code == 409 and r.data['amount'] == '30000.00' and r.data['folio_id'] == extra.pk
    # an older bill of the guest is another matter
    Folio.objects.filter(pk=extra.pk).update(open_date=h['today'] - timedelta(days=30))
    assert out(client(user_for(h['hotel'], 'FRONT_DESK')), 'web', res, ci).status_code == 200


def test_restaurant_order_not_on_the_bill(h):
    res, ci = stay(h)
    folio = make_folio(h, res=res)
    outlet = Outlet.objects.create(property=h['hotel'], name='Bar', code='BAR')
    by_stay = POSOrder.objects.create(outlet=outlet, check_in=ci, total=12000, subtotal=12000)
    POSOrder.objects.create(outlet=outlet, room_number=ci.room.room_number, total=3000, subtotal=3000)
    POSOrder.objects.create(outlet=outlet, room_number='999', total=7000, subtotal=7000)
    other = make_hotel('OTH')
    POSOrder.objects.create(outlet=Outlet.objects.create(property=other['hotel'], name='B', code='B'),
                            room_number=ci.room.room_number, total=9000)
    r = out(client(user_for(h['hotel'], 'FRONT_DESK')), 'mobile', res, ci)
    assert r.status_code == 409 and r.data['code'] == 'OPEN_ORDERS'
    assert r.data['open_orders_total'] == '15000.00' and len(r.data['open_orders']) == 2
    assert_in_house(h, res)

    c = client(user_for(h['hotel'], 'MANAGER'))
    assert out(c, 'mobile', res, ci, allow_unpaid=True, reason='Order is a mistake').status_code == 201
    folio.refresh_from_db()
    assert folio.status == 'OPEN'   # the order can still be posted
    r = c.post(f'/api/v1/pos/orders/{by_stay.pk}/post-to-room/', {}, format='json')
    assert r.status_code == 200, getattr(r, 'data', r)


def test_billing_switched_off(h):
    h['hotel'].disabled_modules = ['billing']
    h['hotel'].save()
    res, ci = stay(h, nights_ago=1)
    c = client(user_for(h['hotel'], 'FRONT_DESK'))
    assert c.get(f'/api/v1/reservations/{res.pk}/checkout/').data['billing'] is False
    assert out(c, 'web', res, ci).status_code == 200
    assert not Folio.objects.exists()


@pytest.mark.parametrize('path', PATHS)
def test_other_hotels_guest(h, path):
    res, ci = stay(h)
    make_folio(h, res=res)
    c = client(user_for(make_hotel('OTH')['hotel'], 'MANAGER'))
    assert out(c, path, res, ci, allow_unpaid=True, reason='x').status_code in (400, 404)
    assert c.get(f'/api/v1/reservations/{res.pk}/checkout/').status_code == 404
    assert c.post(f'/api/v1/reservations/{res.pk}/checkout/', {'prepare': True}, format='json').status_code == 404
    assert_in_house(h, res)


def test_custom_role_may_allow_it_only_with_the_permission(h):
    res, ci = stay(h)
    make_folio(h, 1000, res=res)
    base = ['frontdesk.view', 'frontdesk.checkout', 'reservations.view']
    no = user_for(h['hotel'], 'FRONT_DESK', perms=base)
    yes = user_for(h['hotel'], 'FRONT_DESK', perms=base + ['frontdesk.checkout_unpaid'])
    assert out(client(no), 'web', res, ci, allow_unpaid=True, reason='x').status_code == 403
    assert out(client(yes), 'web', res, ci, allow_unpaid=True, reason='x').status_code == 200


def test_old_draft_invoice_gets_the_final_total(h):
    res, ci = stay(h, nights_ago=1)
    folio = make_folio(h, 50000, res=res)
    Invoice.objects.create(invoice_number='INV-OLD', folio=folio, status='DRAFT', subtotal=50000, total=50000)
    out(client(user_for(h['hotel'], 'MANAGER')), 'web', res, ci, allow_unpaid=True, reason='x')
    assert Invoice.objects.get().total == 150000


def test_unpaid_check_out_is_counted_by_the_night_audit(h):
    from apps.core.tasks import _audit_property_date
    res, ci = stay(h, nights_ago=1)   # leaves today
    charge(make_folio(h, res=res), 1000)
    out(client(user_for(h['hotel'], 'MANAGER')), 'web', res, ci, allow_unpaid=True, reason='x')
    from apps.reports.models import NightAudit
    _audit_property_date(h['hotel'], h['today'])
    assert NightAudit.objects.get().folios_settled is False
