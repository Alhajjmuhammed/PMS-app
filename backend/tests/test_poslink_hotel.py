"""The hotel's side of a connected restaurant: plan, settings, bill, reports, check-out, statement."""
import csv
import json
from datetime import timedelta
from decimal import Decimal as D
from io import StringIO

import pytest
from django.utils import timezone

from apps.accounts.models import ActivityLog
from apps.billing.adjustments import apply_discount
from apps.billing.documents import render_pdf
from apps.billing.models import Invoice
from apps.frontdesk.models import CheckOut
from apps.frontdesk.services import check_out_guest, prepare_check_out
from apps.poslink import services
from apps.poslink.models import LinkedStay, PosLink, RoomCharge
from apps.pos.models import Outlet, POSOrder
from apps.properties.models import Property

from .fake_pos import FakePos
from .money_helpers import charge, client, make_guest, make_hotel, make_res, pay_url, user_for
from .poslink_helpers import STAFF, Connected, admin_client, link_on, new_code, system_admin, through_django  # noqa: F401
from .test_invoice_document import pdf_text

pytestmark = pytest.mark.usefixtures('link_on')


@pytest.fixture
def c():
    with Connected() as connected:
        yield connected


# ── plan ─────────────────────────────────────────────────────────────────────

def test_new_hotel_has_no_small_restaurant_and_old_ones_stay_as_they_are():
    old = make_hotel('OLD')['hotel']
    assert (old.plan, old.disabled_modules) == ('', ['payroll'])
    r = client(system_admin()).post('/api/v1/properties/', {'name': 'New Hotel', 'address': 'x', 'currency': 'TZS'},
                                    format='json')
    assert r.status_code == 201, r.data
    new = Property.objects.get(name='New Hotel')
    assert (new.plan, new.disabled_modules) == ('hotel_only', ['payroll', 'pos'])
    assert 'plan' not in r.data
    old.refresh_from_db()
    assert (old.plan, old.disabled_modules) == ('', ['payroll'])


def _order(hotel, status='OPEN', total=5000):
    outlet = Outlet.objects.create(property=hotel, name='Bar', code=f'B{Outlet.objects.count()}')
    return POSOrder.objects.create(outlet=outlet, order_number=f'O-{POSOrder.objects.count()}', status=status,
                                   total=total)


def test_plan_warns_about_the_small_restaurant():
    hotel = make_hotel('OLD')['hotel']
    admin = admin_client(hotel)
    order = _order(hotel)
    r = admin.put(f'{STAFF}plan/', {'plan': 'hotel_only', 'confirm': True}, format='json')
    assert r.status_code == 409 and r.data['code'] == 'OPEN_ORDERS'
    assert r.data['small_pos']['open_orders'][0]['order_number'] == order.order_number
    order.status = 'PAID'
    order.save()
    r = admin.put(f'{STAFF}plan/', {'plan': 'hotel_only'}, format='json')
    assert r.status_code == 409 and r.data['code'] == 'CONFIRM'
    hotel.refresh_from_db()
    assert (hotel.plan, hotel.disabled_modules) == ('', ['payroll'])
    r = admin.put(f'{STAFF}plan/', {'plan': 'hotel_only', 'confirm': True}, format='json')
    hotel.refresh_from_db()
    assert r.status_code == 200 and (hotel.plan, hotel.disabled_modules) == ('hotel_only', ['payroll', 'pos'])
    assert POSOrder.objects.filter(pk=order.pk).exists()   # hidden, not deleted


@pytest.mark.parametrize('payroll_on', [False, True])
def test_plan_touches_only_the_small_restaurant(payroll_on):
    hotel = make_hotel('OLD')['hotel']
    off = ['channels'] if payroll_on else ['channels', 'payroll']
    Property.objects.filter(pk=hotel.pk).update(disabled_modules=off)
    admin = admin_client(hotel)
    for plan in ('hotel_only', 'all_in_one', 'hotel_only'):
        assert admin.put(f'{STAFF}plan/', {'plan': plan}, format='json').status_code == 200
        hotel.refresh_from_db()
        assert (hotel.plan, hotel.disabled_modules) == (plan, sorted([*off, 'pos']))


def test_modules_page_follows_the_plan():
    hotel = make_hotel('OLD')['hotel']
    Property.objects.filter(pk=hotel.pk).update(disabled_modules=['payroll'])
    admin = admin_client(hotel)
    url = '/api/v1/permissions/modules/'

    def module(code):
        return next(m for m in admin.get(url).data['modules'] if m['code'] == code)

    # No plan: the small restaurant is switched as before, and both pages say the same
    for off in (['payroll', 'pos'], ['payroll']):
        assert admin.put(url, {'disabled_modules': off}, format='json').status_code == 200
        on = 'pos' not in off
        assert (module('pos')['enabled'], module('pos')['switchable'], module('pos')['off_by_plan']) == (on, True, False)
        assert admin.get(f'{STAFF}plan/').data['small_pos']['on'] is on
    assert admin.put(f'{STAFF}plan/', {'plan': 'all_in_one'}, format='json').status_code == 200
    assert (module('pos')['enabled'], module('pos')['switchable'], module('pos')['off_by_plan']) == (False, False, True)
    assert admin.get(f'{STAFF}plan/').data['small_pos']['on'] is False
    # A Modules page opened before the plan was chosen does not bring it back
    r = admin.put(url, {'disabled_modules': []}, format='json')
    assert r.status_code == 400 and 'plan' in r.data['detail']
    hotel.refresh_from_db()
    assert hotel.disabled_modules == ['payroll', 'pos']
    # Payroll is switched on by itself, the plan stays
    assert admin.put(url, {'disabled_modules': ['pos']}, format='json').status_code == 200
    hotel.refresh_from_db()
    assert (hotel.plan, hotel.disabled_modules) == ('all_in_one', ['pos'])


def test_plan_is_for_the_system_admin_only(c):
    owner = client(user_for(c.hotel, 'ADMIN'))
    for who in (owner, c.desk):
        assert who.get(f'{STAFF}plan/').status_code == 403
        assert who.put(f'{STAFF}plan/', {'plan': 'hotel_only'}, format='json').status_code == 403
        assert who.post(f'{STAFF}links/', {}, format='json').status_code == 403
        assert who.post(f'{STAFF}links/{c.link.pk}/code/', {}, format='json').status_code == 403
        assert who.post(f'{STAFF}links/{c.link.pk}/disconnect/', {}, format='json').status_code == 403
    r = admin_client(c.hotel).put(f'{STAFF}plan/', {'plan': 'hotel_only'}, format='json')
    assert r.status_code == 409 and r.data['code'] == 'CONFIRM'
    assert admin_client(c.hotel).put(f'{STAFF}plan/', {'plan': 'x'}, format='json').status_code == 400


# ── a hotel without it sees nothing ──────────────────────────────────────────

WORDS = ('restaurant', 'pos-link', 'pos_link', 'POS-REST', 'all_in_one', 'hotel_only', 'charged to room')


def _everything(h, manager, folio, res):
    me = client(manager)
    today = h['today'].isoformat()
    for url in ('/api/v1/auth/me/', '/api/v1/permissions/me/', f"/api/v1/properties/{h['hotel'].pk}/",
                f'/api/v1/billing/folios/{folio.pk}/', f'/api/v1/billing/folios/{folio.pk}/document/',
                '/api/v1/billing/charge-codes/?show_all=1', f'/api/v1/reservations/{res.pk}/',
                f'/api/v1/reservations/{res.pk}/checkout/', f'/api/v1/reports/daily/?date={today}',
                '/api/v1/reports/summary/', f'/api/v1/reports/revenue/?start={today}&end={today}',
                '/api/v1/reports/night-audits/'):
        answer = me.get(url)
        assert answer.status_code == 200, (url, answer.status_code)
        yield url, answer.content.decode().lower()


@pytest.mark.parametrize('plan', ['', 'hotel_only'])
def test_hotel_without_the_plan_has_no_trace_of_it(plan):
    with Connected('YES') as other:   # another hotel of the same server uses it
        other.pos.charge(other.stay(), '5000.00')
        h = make_hotel('NOT')
        h['hotel'].plan = plan
        h['hotel'].save()
        manager = user_for(h['hotel'])
        res = make_res(h, rate=0)
        from apps.frontdesk.services import check_in_guest
        _in, folio = check_in_guest(res.pk, h['rooms'][0].pk, manager)
        charge(folio, 1000)
        for url, text in _everything(h, manager, folio, res):
            for word in WORDS:
                if word == 'restaurant' and 'reservations' not in url and 'permissions' in text:
                    continue   # the old permission names
                assert word.lower() not in text, (url, word)
        for url in ('', 'statement/', f'stays/{res.pk}/', f'links/{other.link.pk}/differences/'):
            assert client(manager).get(STAFF + url).status_code == 404, url
        assert client(manager).patch(STAFF, {'enabled': True}, format='json').status_code == 404
        if plan != 'all_in_one':
            r = admin_client(h['hotel']).post(f'{STAFF}links/', {}, format='json')
            assert r.status_code == 404


def test_staff_see_nothing_before_a_restaurant_is_connected():
    hotel = make_hotel('NEW')['hotel']
    hotel.plan = 'all_in_one'
    hotel.save()
    manager = client(user_for(hotel))
    assert manager.get(STAFF).status_code == 404
    assert 'restaurant_link' not in manager.get('/api/v1/auth/me/').data
    assert admin_client(hotel).get(STAFF).status_code == 200


def test_me_says_so_when_connected(c):
    assert c.desk.get('/api/v1/auth/me/').data['restaurant_link'] is True


def test_another_hotel_reaches_nothing(c):
    with Connected('BBB') as b:
        c.pos.charge(c.stay(), '5000.00')
        for url in (f'stays/{c.res.pk}/', f'links/{c.link.pk}/differences/', f'statement/?link={c.link.pk}'):
            assert b.desk.get(STAFF + url).status_code == 404, url
        assert b.desk.post(f'{STAFF}links/{c.link.pk}/test/', {}, format='json').status_code == 404
        assert b.desk.patch(f'{STAFF}stays/{c.res.pk}/', {'no_charges': True}, format='json').status_code == 404
        assert b.desk.get(f'{STAFF}statement/').data['charges'] == []
        assert admin_client(b.hotel).post(f'{STAFF}links/{c.link.pk}/disconnect/', {}, format='json').status_code == 404


def test_permissions_of_each_page(c):
    desk = client(user_for(c.hotel, 'FRONT_DESK', ['frontdesk.view']))
    assert desk.get(f'{STAFF}stays/{c.res.pk}/').data['can_change'] is False
    assert desk.patch(f'{STAFF}stays/{c.res.pk}/', {'no_charges': True}, format='json').status_code == 403
    for url in ('', 'statement/', f'links/{c.link.pk}/differences/'):
        assert desk.get(STAFF + url).status_code == 403, url
    assert desk.patch(STAFF, {'enabled': False}, format='json').status_code == 403
    assert client(None).get(STAFF).status_code in (401, 403)


# ── settings ─────────────────────────────────────────────────────────────────

def test_hotel_settings(c):
    data = c.desk.get(STAFF).data
    assert data['settings'] == {'enabled': True, 'stay_limit': None, 'receipt_by': 'restaurant'}
    assert data['links'][0]['state'] == 'connected' and data['can_connect'] is False
    r = c.desk.patch(STAFF, {'stay_limit': '20000', 'receipt_by': 'hotel', 'enabled': False}, format='json')
    assert r.data['settings'] == {'enabled': False, 'stay_limit': '20000.00', 'receipt_by': 'hotel'}
    assert ActivityLog.objects.filter(description__startswith='Charges to rooms changed').count() == 1
    for bad in ({'stay_limit': '-1'}, {'stay_limit': 'x'}, {'receipt_by': 'tra'}, {'enabled': 'maybe'}):
        assert c.desk.patch(STAFF, bad, format='json').status_code == 400, bad
    assert c.desk.patch(STAFF, {'stay_limit': None}, format='json').data['settings']['stay_limit'] is None


def test_stay_settings(c):
    url = f'{STAFF}stays/{c.res.pk}/'
    c.pos.charge(c.stay(), '5000.00')
    r = c.desk.patch(url, {'limit': '8000'}, format='json')
    assert (r.data['charged'], r.data['limit_left'], r.data['can_change']) == ('5000.00', '3000.00', True)
    c.desk.patch(url, {'no_charges': True}, format='json')
    assert c.stay()['allowed'] is False
    assert c.desk.get(url).data['no_charges'] is True
    c.pos.reverse(c.pos.last_key)
    check_out_guest(c.res.pk, c.manager)
    assert c.desk.patch(url, {'no_charges': False}, format='json').status_code == 409
    assert c.desk.get(url).data['can_change'] is False


def test_connection_test_button(c):
    url = f'{STAFF}links/{c.link.pk}/test/'
    assert c.desk.post(url, {}, format='json').data['ok'] is True
    c.pos.enabled = False
    assert c.desk.post(url, {}, format='json').data['enabled'] is False
    c.pos.key = 'other'
    assert 'does not accept' in c.desk.post(url, {}, format='json').data['message']
    c.pos.down = True
    assert c.desk.post(url, {}, format='json').data['ok'] is False


def test_disconnect_lists_waiting_charges_first(c):
    admin = admin_client(c.hotel)
    url = f'{STAFF}links/{c.link.pk}/disconnect/'
    c.pos.charges['k-waiting'] = {'key': 'k-waiting', 'order_number': 'ORD-5', 'amount': '9000.00', 'currency': 'TZS',
                                  'state': 'pending', 'at': timezone.now().isoformat()}
    r = admin.post(url, {}, format='json')
    assert (r.status_code, r.data['code'], r.data['waiting'][0]['order_number']) == (409, 'CONFIRM', 'ORD-5')
    c.pos.down = True
    r = admin.post(url, {}, format='json')
    assert r.status_code == 409 and r.data['asked'] is False
    c.link.refresh_from_db()
    assert c.link.is_connected
    assert admin.post(url, {'confirm': True}, format='json').status_code == 200
    c.link.refresh_from_db()
    assert not c.link.is_connected
    # history stays, and the same connection can be used again with a new code
    assert c.desk.get(f'{STAFF}statement/').status_code == 200
    c.pos.down = False
    assert c.pos.connect(new_code(c.hotel, c.link))[0] == 200
    c.link.refresh_from_db()
    assert c.link.is_connected


# ── the bill ─────────────────────────────────────────────────────────────────

def test_discount_and_tax_do_not_touch_the_restaurant():
    with Connected(tax=18) as c:
        charge(c.folio, 10000)
        c.pos.charge(c.stay(), '50000.00')
        c.folio.refresh_from_db()
        assert (c.folio.total_charges, c.folio.total_taxes) == (60000, 1800)
        found = apply_discount(c.folio, discount_type='PERCENT', value=100, reason='Owner', user=c.manager)
        assert found.amount == 10000
        assert c.balance() == 50000
        c.pos.reverse(c.pos.last_key)
        assert c.balance() == 0


def test_only_restaurant_charges_leave_nothing_to_discount(c):
    c.pos.charge(c.stay(), '50000.00')
    r = c.desk.post(f'/api/v1/billing/folios/{c.folio.pk}/discounts/',
                    {'discount_type': 'AMOUNT', 'value': '5', 'reason': 'x'}, format='json')
    assert r.status_code == 400 and r.data['code'] == 'NOTHING_TO_DISCOUNT'


def test_folio_and_document_say_whose_charge_it_is(c):
    charge(c.folio, 1000)
    c.pos.charge(c.stay(), '5000.00', order='ORD-1')
    c.pos.charge(c.stay(), '3000.00', order='ORD-2')
    c.pos.reverse(c.pos.last_key)
    rows = {r['description']: r for r in c.desk.get(f'/api/v1/billing/folios/{c.folio.pk}/').data['charges']}
    assert 'restaurant' not in rows['Other']
    first = RoomCharge.objects.get(order_number='ORD-1')
    assert rows['Restaurant (The Grill), order ORD-1']['restaurant'] == {
        'note': services.TAX_NOTE, 'taken_back': False, 'reason': '', 'charge': first.pk, 'order': 'ORD-1'}
    assert rows['Restaurant (The Grill), order ORD-2']['restaurant']['taken_back'] is True
    doc = c.desk.get(f'/api/v1/billing/folios/{c.folio.pk}/document/').data
    assert [line.get('note') for line in doc['lines']] [-4:] == [None] + [services.TAX_NOTE] * 3
    assert doc['total'] == '6000.00' and doc['taxes'] == []
    assert doc['restaurant_receipt'] == 'Restaurant charges: fiscal receipt issued by the restaurant.'
    c.settings.receipt_by = 'hotel'
    c.settings.save()
    doc = c.desk.get(f'/api/v1/billing/folios/{c.folio.pk}/document/').data
    assert doc['restaurant_receipt'].endswith('issued by the hotel.')
    assert render_pdf(doc)[:4] == b'%PDF' and render_pdf(doc, 'sw')[:4] == b'%PDF'


def test_invoice_follows_a_reversal(c):
    c.pos.charge(c.stay(), '5000.00')
    invoice = Invoice.objects.create(invoice_number='I-1', folio=c.folio, subtotal=5000, total=5000)
    c.pos.reverse(c.pos.last_key)
    invoice.refresh_from_db()
    assert invoice.total == 0


# ── reports ──────────────────────────────────────────────────────────────────

def test_reports_show_it_on_its_own_line_and_never_as_revenue_or_money(c):
    charge(c.folio, 1000)
    before = {u: c.desk.get(u).json() for u in (f'/api/v1/reports/daily/?date={c.today}', '/api/v1/reports/summary/')}
    c.pos.charge(c.stay(), '5000.00')
    c.pos.charge(c.stay(), '700.00')
    c.pos.reverse(c.pos.last_key)
    daily = c.desk.get(f'/api/v1/reports/daily/?date={c.today}').json()
    assert daily.pop('restaurant_charged') == 5000 and daily == before[f'/api/v1/reports/daily/?date={c.today}']
    summary = c.desk.get('/api/v1/reports/summary/').json()
    assert summary['today'].pop('restaurant_charged') == 5000
    assert summary['period'].pop('restaurant_charged') == 5000 and summary == before['/api/v1/reports/summary/']
    revenue = c.desk.get(f'/api/v1/reports/revenue/?start={c.today}&end={c.today}').json()
    assert revenue['totals']['restaurant_charged'] == 5000
    # the guest pays: now it is money received, once
    c.desk.post(pay_url(c.folio), {'amount': '6000', 'payment_method': 'CASH'}, format='json')
    daily = c.desk.get(f'/api/v1/reports/daily/?date={c.today}').json()
    assert (daily['total_revenue'], daily['room_revenue'], daily['fb_revenue'], daily['other_revenue']) == (1000, 0, 0, 1000)
    assert (daily['money_received'], daily['received_with_restaurant']) == (6000, True)
    viewer = client(user_for(c.hotel, 'FRONT_DESK', ['reports.view']))
    assert viewer.get(f'/api/v1/reports/daily/?date={c.today}').json()['restaurant_charged'] is None


def test_revenue_of_a_guest_is_without_restaurant_charges(c):
    """The guest list and the guest page; a charge taken back and the paid amount change nothing either."""
    guest = c.folio.guest
    charge(c.folio, 20000)
    c.pos.charge(c.stay(), '5000.00')
    c.pos.charge(c.stay(), '900.00')
    c.pos.reverse(c.pos.last_key)
    c.folio.refresh_from_db()
    assert c.folio.total_charges == 25000
    rows = c.desk.get('/api/v1/guests/').data
    row = next(x for x in rows.get('results', rows) if x['id'] == guest.pk)
    one = c.desk.get(f'/api/v1/guests/{guest.pk}/').data
    assert (row['total_stays'], row['total_revenue']) == (one['total_stays'], one['total_revenue']) == (1, '20000.00')


def test_every_report_adds_up_with_room_charges(c):
    """
    Three stays: a room charge that is paid, one that is partly paid, one that is taken back.
    In every report: bills = hotel revenue + tax + restaurant, and owed = bills - money received.
    """
    from django.db.models import Sum
    from apps.billing.models import Folio, FolioCharge
    from apps.core.tasks import _audit_property_date
    from apps.reports.models import DailyStatistics, NightAudit
    (_r, _c, partly), (_r, _c, back) = c.guest_in(1), c.guest_in(2)
    for folio, own in ((c.folio, 20000), (partly, 30000), (back, 40000)):
        charge(folio, own)
    c.pos.charge(c.stay(), '5000.00')
    c.pos.charge(c.stay(partly.reservation.check_in.room.room_number), '7000.00')
    c.pos.charge(c.stay(back.reservation.check_in.room.room_number), '900.00')
    c.pos.reverse(c.pos.last_key)
    pay = lambda folio, amount: c.desk.post(
        pay_url(folio), {'amount': amount, 'payment_method': 'CASH'}, format='json').status_code in (200, 201)
    assert pay(back, '10000')   # on a bill whose restaurant charge was taken back: nothing to say
    day = c.today.isoformat()
    get = lambda path, **q: c.desk.get(f'/api/v1/{path}', q).json()

    def reports():
        one = {'start': day, 'end': day}
        summary, revenue = get('reports/summary/', **one), get('reports/revenue/', **one)
        return [get('reports/daily/', date=day), get('reports/dashboard/'), summary['today'], summary['period'],
                {**revenue['totals'], 'total_revenue': revenue['totals']['total']}], get('frontdesk/dashboard-stats/'), revenue

    assert not any('received_with_restaurant' in r for r in reports()[0])
    assert pay(c.folio, '25000') and pay(partly, '33000')

    def check():
        folios = Folio.objects.filter(pk__in=[c.folio.pk, partly.pk, back.pk])
        bills = sum(f.total_charges + f.total_taxes for f in folios)
        owed, tax = sum(f.balance for f in folios), sum(f.total_taxes for f in folios)
        assert (bills, owed, tax) == (102000, 34000, 0)
        shown, desk, revenue = reports()
        for r in shown:
            assert (r['total_revenue'], r['restaurant_charged'], r['money_received']) == (90000, 12000, 68000)
            assert r['room_revenue'] + r['fb_revenue'] + r['other_revenue'] == r['total_revenue']
            assert r['received_with_restaurant'] is True
            assert r['total_revenue'] + float(tax) + r['restaurant_charged'] == bills
            assert bills - D(r['money_received']) == owed
        assert (desk['revenue_today'], desk['money_received_today'], desk['restaurant_charged'],
                desk['received_with_restaurant']) == (90000, 68000, 12000, True)
        assert sum(row['total'] for row in revenue['data']) == 90000
        assert [x['amount'] for x in revenue['received_by_currency']] == ['68000.00']
        assert get('reports/advanced-analytics/', metric='revenue', start_date=day, end_date=day)['summary']['total'] == 90000
        lines = FolioCharge.objects.filter(charge_code__category='RESTAURANT')
        assert lines.aggregate(a=Sum('amount'), t=Sum('tax_amount')) == {'a': 12000, 't': 0}

    check()
    assert _audit_property_date(c.hotel, c.today)['status'] == 'success'
    check()   # the night audit changes nothing
    audit, stats = NightAudit.objects.get(property=c.hotel), DailyStatistics.objects.get(property=c.hotel)
    assert (audit.total_revenue, audit.payments_collected, stats.total_revenue) == (90000, 68000, 90000)
    row = get(f'reports/night-audits/{audit.pk}/')
    assert (row['restaurant_charged'], row['received_with_restaurant']) == (12000, True)


def test_payment_of_an_earlier_restaurant_charge_is_named_too(c):
    c.pos.charge(c.stay(), '5000.00')
    yesterday = c.today - timedelta(days=1)
    c.folio.charges.update(charge_date=yesterday)
    c.desk.post(pay_url(c.folio), {'amount': '5000', 'payment_method': 'CASH'}, format='json')
    daily = c.desk.get(f'/api/v1/reports/daily/?date={c.today}').json()
    assert 'restaurant_charged' not in daily
    assert (daily['total_revenue'], daily['money_received'], daily['received_with_restaurant']) == (0, 5000, True)


def test_bill_and_file_in_swahili(c):
    c.pos.charge(c.stay(), '5000.00', order='A-1')
    c.pos.charge(c.stay(), '700.00', order='A-2')
    c.pos.reverse(c.pos.last_key)
    words = [line['words'] for line in c.desk.get(f'/api/v1/billing/folios/{c.folio.pk}/document/').json()['lines'] if 'note' in line]
    place = {'name': 'The Grill'}
    assert words == [
        {'text': 'Restaurant ({name}), order {number}', 'values': {**place, 'number': 'A-1'}},
        {'text': 'Restaurant ({name}), order {number}', 'values': {**place, 'number': 'A-2'}},
        {'text': 'Taken back: Restaurant ({name}), order {number}', 'values': {**place, 'number': 'A-2'}}]
    url = f'/api/v1/billing/folios/{c.folio.pk}/export/'
    pdf = ' '.join(pdf_text(c.desk.get(url, {'lang': 'sw'}).content).split())
    for text in ('Mgahawa (The Grill), oda A-1', 'Imeondolewa: Mgahawa (The Grill), oda A-2', 'Kodi imejumuishwa',
                 'risiti ya EFD inatolewa na mgahawa'):
        assert text in pdf, text
    assert 'Restaurant (The Grill), order A-1' in ' '.join(pdf_text(c.desk.get(url).content).split())
    english = c.desk.get(f'{STAFF}statement/', {'export': 'csv'}).content.decode()
    swahili = c.desk.get(f'{STAFF}statement/', {'export': 'csv', 'lang': 'sw'}).content.decode()
    assert 'On the bill' in english and 'Amount on the bill' in english
    assert 'Ipo kwenye bili' in swahili and 'Kiasi kwenye bili' in swahili and 'On the bill' not in swahili


def test_night_audit(c):
    charge(c.folio, 1000)
    c.pos.charge(c.stay(), '5000.00')
    from apps.core.tasks import _audit_property_date
    from apps.reports.models import DailyStatistics, NightAudit
    assert _audit_property_date(c.hotel, c.today)['status'] == 'success'
    audit = NightAudit.objects.get(property=c.hotel)
    stats = DailyStatistics.objects.get(property=c.hotel)
    assert (audit.total_revenue, audit.other_revenue, audit.payments_collected) == (1000, 1000, 0)
    assert (stats.total_revenue, stats.other_revenue) == (1000, 1000)
    row = c.desk.get(f'/api/v1/reports/night-audits/{audit.pk}/').json()
    assert row['restaurant_charged'] == 5000


# ── check-out ────────────────────────────────────────────────────────────────

def _checkout(c, res=None, **body):
    return c.desk.post(f'/api/v1/reservations/{(res or c.res).pk}/checkout/', body, format='json')


def test_check_out_warns_about_open_orders_and_goes_on_when_confirmed(c, django_capture_on_commit_callbacks):
    stay = c.stay()['stay']
    c.pos.open_bills[stay] = {'orders': [{'number': 'ORD-8', 'total': '12000.00', 'status': 'served'}],
                              'pending': [{'key': 'k', 'amount': '500.00'}]}
    bill = c.desk.get(f'/api/v1/reservations/{c.res.pk}/checkout/').data
    expected = [{'restaurant': 'The Grill', 'asked': True, 'currency': 'TZS',
                 'orders': [{'number': 'ORD-8', 'total': '12000.00', 'status': 'served'}],
                 'pending': [{'amount': '500.00', 'currency': 'TZS'}]}]
    assert bill['restaurants'] == expected
    r = _checkout(c)
    assert (r.status_code, r.data['code'], r.data['restaurants']) == (409, 'RESTAURANT_OPEN', expected)
    assert not CheckOut.objects.exists()
    with django_capture_on_commit_callbacks(execute=True):
        assert _checkout(c, restaurant_checked=True).status_code == 200
    assert CheckOut.objects.count() == 1 and c.pos.closed == [stay]
    assert ActivityLog.objects.filter(description__contains='confirming the warning').exists()


def test_every_check_out_address_warns(c):
    c.pos.open_bills[c.stay()['stay']] = {'orders': [{'number': 'A', 'total': '1.00', 'status': 'open'}], 'pending': []}
    for url, body in ((f'/api/v1/frontdesk/check-out/{c.res.pk}/', {}),
                      ('/api/v1/frontdesk/check-out/', {'check_in_id': c.check_in.pk}),
                      ('/api/v1/frontdesk/check-outs/', {'check_in': c.check_in.pk})):
        r = c.desk.post(url, body, format='json')
        assert (r.status_code, r.data['code']) == (409, 'RESTAURANT_OPEN'), url


@pytest.mark.parametrize('trouble', ['down', 'gone', 'odd', 'key'])
def test_restaurant_that_cannot_be_asked_holds_nobody_up(c, trouble):
    stay = c.stay()['stay']
    if trouble == 'down':
        c.pos.down = True
    elif trouble == 'gone':
        PosLink.objects.filter(pk=c.link.pk).update(base_url='http://127.0.0.1:1/hotel-link/v1/')
    elif trouble == 'odd':
        c.pos.open_bills[stay] = {'orders': [{'nonsense': True}], 'pending': None}
    else:
        c.pos.key = 'another'
    bill = c.desk.get(f'/api/v1/reservations/{c.res.pk}/checkout/').data
    assert bill['restaurants'][0]['asked'] is False
    r = _checkout(c)
    assert r.status_code == 200
    assert [w['code'] for w in r.data['warnings']] == ['RESTAURANT_NOT_ASKED']
    assert r.data['warnings'][0]['message'] == 'Could not check the restaurant. Ask them before the guest leaves.'


def test_slow_restaurant_costs_five_seconds_at_most(c, monkeypatch):
    c.stay()
    c.pos.slow = 8
    import time
    start = time.monotonic()
    assert services.open_at_restaurants(c.res)[0]['asked'] is False
    assert time.monotonic() - start < 6.5


def test_guest_the_restaurant_never_looked_up_costs_nothing(c):
    calls = len(c.pos.calls)
    assert 'restaurants' not in c.desk.get(f'/api/v1/reservations/{c.res.pk}/checkout/').data
    assert _checkout(c).status_code == 200
    assert len(c.pos.calls) == calls and c.pos.closed == []


def test_unpaid_restaurant_charge_is_a_debt_like_any_other(c):
    c.pos.charge(c.stay(), '5000.00')
    r = _checkout(c)
    assert (r.status_code, r.data['code'], r.data['amount']) == (409, 'UNPAID_BALANCE', '5000.00')
    c.desk.post(pay_url(c.folio), {'amount': '5000', 'payment_method': 'CASH'}, format='json')
    assert _checkout(c).status_code == 200


def test_telling_the_restaurant_is_tried_again(c, django_capture_on_commit_callbacks):
    token = c.stay()['stay']
    c.pos.down = True
    prepare_check_out(c.res.pk, c.manager)
    with django_capture_on_commit_callbacks(execute=True):
        assert _checkout(c).status_code == 200
    row = LinkedStay.objects.get()
    assert row.told_at is None and row.tries == 1 and row.next_try_at > timezone.now() + timedelta(minutes=4)
    c.pos.down = False
    assert services.tell_waiting() == 0      # not yet
    LinkedStay.objects.update(next_try_at=timezone.now() - timedelta(seconds=1))
    assert services.tell_waiting() == 1 and c.pos.closed == [token]
    LinkedStay.objects.update(next_try_at=timezone.now() - timedelta(seconds=1))
    assert services.tell_waiting() == 0 and c.pos.closed == [token]


def test_giving_up_in_the_end(c):
    c.stay()
    c.pos.down = True
    LinkedStay.objects.update(ended_at=timezone.now(), tries=9)
    services.tell_stay_closed(LinkedStay.objects.get().pk)
    assert LinkedStay.objects.get().next_try_at is None


# ── statement ────────────────────────────────────────────────────────────────

def test_statement_totals_and_file(c):
    c.pos.charge(c.stay(), '5000.00', order='ORD-1', outlet='=HYPERLINK("x")')
    c.pos.charge(c.stay(), '3000.00', order='ORD-2')
    c.pos.reverse(c.pos.last_key, reason='-1+1')
    c.pos.reverse('burned-key-1')
    data = c.desk.get(f'{STAFF}statement/').data
    assert [(r['order_number'], r['reversed']) for r in data['charges']] == [('ORD-1', False), ('ORD-2', True)]
    assert (data['total'], data['taken_back'], data['net_total']) == ('8000.00', '3000.00', '5000.00')
    assert data['links'] == [{'id': c.link.pk, 'name': 'The Grill', 'connected': True}]
    r = c.desk.get(f'{STAFF}statement/?export=csv&link={c.link.pk}')
    rows = list(csv.reader(StringIO(r.content.decode('utf-8-sig'))))
    assert r['Content-Type'].startswith('text/csv') and len(rows) == 6
    assert rows[1][2] == '\'=HYPERLINK("x")' and rows[2][15] == "'-1+1" and rows[2][13] == 'Taken back'
    assert rows[5][0] == 'Total on bills' and rows[5][10] == '5000.00' and all(len(r) >= 12 for r in rows)
    assert c.desk.get(f'{STAFF}statement/?from=2026-02-31').status_code == 400
    assert c.desk.get(f'{STAFF}statement/?link=abc').status_code == 404
    old = c.desk.get(f'{STAFF}statement/?from=2020-01-01&to=2020-01-31').data
    assert old['charges'] == [] and old['total'] == '0.00'


def _differences(c, **days):
    query = '&'.join(f'{k}={v}' for k, v in days.items())
    r = c.desk.get(f'{STAFF}links/{c.link.pk}/differences/?{query}')
    assert r.status_code == 200, r.data
    return {(d['order_number'], d['kind']) for d in r.data['differences']}, r.data['matched']


def test_differences(c):
    stay = c.stay()
    for n in range(8):
        c.pos.charge(stay, f'{n + 1}000.00', order=f'ORD-{n}')
    rows = {r['order_number']: r for r in c.pos.charges.values()}
    c.pos.page_size = 3   # several pages
    assert _differences(c) == (set(), 8)
    del c.pos.charges[rows['ORD-0']['key']]
    rows['ORD-1']['amount'] = '2000.50'
    rows['ORD-2']['state'] = 'reversed'
    c.pos.reverse(rows['ORD-3']['key'])
    rows['ORD-3']['state'] = 'posted'
    rows['ORD-4']['state'] = 'pending'
    c.pos.reverse(rows['ORD-5']['key'])            # both know: fine
    c.pos.reverse('burned-key-9')
    now = timezone.now().isoformat()
    for key, state in (('only-theirs', 'posted'), ('still-waiting', 'pending'), ('burned-key-9', 'posted'),
                       ('theirs-reversed', 'reversed')):
        c.pos.charges[key] = {'key': key, 'order_number': key, 'amount': '1.00', 'currency': 'TZS', 'state': state,
                              'at': now}
    assert _differences(c) == ({
        ('ORD-0', 'missing_restaurant'), ('ORD-1', 'amount'), ('ORD-2', 'state'), ('ORD-3', 'state'),
        ('ORD-4', 'waiting'), ('only-theirs', 'missing_hotel'), ('still-waiting', 'waiting'),
        ('burned-key-9', 'missing_hotel')}, 3)


def test_differences_around_midnight_and_after_a_long_wait(c):
    c.pos.charge(c.stay(), '1000.00', order='LATE')
    key = c.pos.last_key
    sold = timezone.now() - timedelta(days=4)
    c.pos.charges[key]['at'] = sold.isoformat()      # the till waited four days for the answer
    RoomCharge.objects.filter(key=key).update(sold_at=sold)
    assert _differences(c, **{'from': c.today, 'to': c.today}) == (set(), 1)
    # posted here today, sold there yesterday: asking for yesterday finds no difference either
    yesterday = c.today - timedelta(days=1)
    c.pos.charges[key]['at'] = (timezone.now() - timedelta(days=1)).isoformat()
    assert _differences(c, **{'from': yesterday, 'to': yesterday}) == (set(), 1)


def test_restaurant_without_a_list(c):
    url = f'{STAFF}links/{c.link.pk}/differences/'
    c.pos.no_list = True
    r = c.desk.get(url)
    assert r.status_code == 409 and 'Check the differences there' in r.data['error']
    c.pos.down = True
    assert c.desk.get(url).data['code'] == 'NO_ANSWER'


# ── old data ─────────────────────────────────────────────────────────────────

def test_the_small_restaurants_own_charges_are_untouched():
    """A hotel that keeps using the small module posts to the room as before: hotel revenue, hotel tax."""
    h = make_hotel('OLD', tax=18)
    res = make_res(h, status='CHECKED_IN')
    from .money_helpers import make_folio
    folio = make_folio(h, res=res)
    charge(folio, 1000, 'FOOD', 'FOOD')
    folio.refresh_from_db()
    assert folio.balance == 1180
    from apps.billing.reporting import day_revenue
    assert day_revenue(h['hotel'], h['today'])['fb'] == 1000


def test_two_hotels_do_not_mix_guests():
    with Connected('AAA') as a, Connected('BBB') as b:
        assert a.pos.rooms('101')[1]['stays'][0]['stay'] != b.pos.rooms('101')[1]['stays'][0]['stay']
        a.pos.charge(a.stay(), '5000.00')
        assert a.balance() == 5000 and b.balance() == 0
        assert json.dumps(b.desk.get(f'{STAFF}statement/').json()).count('5000') == 0


def test_key_made_for_a_new_restaurant_leaves_the_first_alone(c):
    bar = FakePos(through_django, name='Bar')
    assert bar.connect(new_code(c.hotel))[0] == 200 and c.pos.ping()[0] == 200
    guest = make_guest(c.hotel)
    assert services.short_name(guest) == f'Asha {guest.last_name[0]}.'
    assert D(c.pos.charge(c.stay(), '1.00')[1]['amount_posted']) == 1
    bar.server.server_close()
