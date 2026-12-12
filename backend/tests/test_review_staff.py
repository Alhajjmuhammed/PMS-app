"""
Review findings (Dec 2026) on the staff-facing endpoints: switched-off modules, money
figures without reports.financial, object rules, malformed input. Each probe test failed
before the fix; the tests after "follow-ups" cover the related changes.
"""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import CustomRole, User
from apps.guests.models import Guest
from apps.properties.models import Property
from apps.rates.models import Discount, Package, RatePlan
from apps.reports.models import DailyStatistics
from apps.reservations.models import Reservation
from apps.rooms.models import Room, RoomType


@pytest.fixture(autouse=True)
def _fresh_cache():
    from django.core.cache import cache
    cache.clear()
    yield
    cache.clear()


def _user(prop, email, role, **kw):
    return User.objects.create(email=email, role=role, assigned_property=prop, first_name=email[:3], **kw)


def _client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def _custom(prop, name, base, codes):
    return CustomRole.objects.create(property=prop, name=name, base_role=base, permissions=list(codes))


@pytest.fixture
def h(db):
    a = Property.objects.create(name='Hotel A', code='HA')
    b = Property.objects.create(name='Hotel B', code='HB')
    ns = type('NS', (), {})()
    ns.a, ns.b = a, b
    ns.owner = _user(a, 'owner@a.test', 'ADMIN')
    ns.mgr = _user(a, 'mgr@a.test', 'MANAGER')
    ns.fd = _user(a, 'fd@a.test', 'FRONT_DESK')
    ns.acc = _user(a, 'acc@a.test', 'ACCOUNTANT')
    ns.rt = RoomType.objects.create(hotel=a, code='STD', name='Std', max_occupancy=2, base_rate=100)
    ns.room = Room.objects.create(hotel=a, room_type=ns.rt, room_number='101', status='VC', is_active=True)
    ns.guest = Guest.objects.create(first_name='Gina', last_name='Guest', phone='1', home_property=a)
    ns.plan = RatePlan.objects.create(property=a, name='Rack', code='RACK', rate_type='RACK')
    return ns


# ── rates: packages / discounts cannot be edited (500) ────────────────────────

def test_probe_package_patch_is_not_500(h):
    pkg = Package.objects.create(property=h.a, name='BB', code='BB', rate_plan=h.plan, package_price=Decimal('120'),
                                 valid_from=date.today(), valid_to=date.today() + timedelta(days=30))
    r = _client(h.mgr).patch(f'/api/v1/rates/packages/{pkg.pk}/', {'name': 'Bed & Breakfast'}, format='json')
    assert r.status_code in (200, 400), r.status_code


def test_probe_discount_patch_is_not_500(h):
    d = Discount.objects.create(property=h.a, name='Ten', code='TEN', discount_type='PERCENTAGE', value=10,
                                valid_from=date.today(), valid_to=date.today() + timedelta(days=30))
    r = _client(h.mgr).patch(f'/api/v1/rates/discounts/{d.pk}/', {'name': 'Ten percent'}, format='json')
    assert r.status_code in (200, 400), r.status_code


# ── reports: revenue through "generate" without reports.financial ─────────────

def test_probe_generate_revenue_report_needs_financial(h):
    role = _custom(h.a, 'Report clerk', 'FRONT_DESK', ['reports.export'])
    clerk = _user(h.a, 'clerk@a.test', 'FRONT_DESK', custom_role=role)
    DailyStatistics.objects.create(property=h.a, date=date.today(), total_revenue=Decimal('9999'),
                                   room_revenue=Decimal('9999'))
    c = _client(clerk)
    assert c.get('/api/v1/reports/revenue/').status_code == 403   # control: no reports.financial
    r = c.post('/api/v1/reports/generate/', {'report_type': 'REVENUE', 'start_date': str(date.today()),
                                             'end_date': str(date.today())}, format='json')
    assert r.status_code == 403, (r.status_code, r.data.get('summary') if hasattr(r, 'data') else None)


# ── switched-off modules still reachable ──────────────────────────────────────

WEBHOOK_SECRET = 'whsec-probe'


def test_probe_channel_webhook_refused_when_channels_switched_off(h):
    import hashlib, hmac, json
    from apps.channels.models import Channel, PropertyChannel, RoomTypeMapping
    channel = Channel.objects.create(name='Probe OTA', code='PROBEOTA', channel_type='OTA')
    pc = PropertyChannel.objects.create(property=h.a, channel=channel, property_code='P1',
                                        webhook_secret=WEBHOOK_SECRET)
    RoomTypeMapping.objects.create(property_channel=pc, room_type=h.rt, channel_room_code='STD',
                                   channel_room_name='Std')
    h.a.disabled_modules = ['channels']
    h.a.save()
    body = json.dumps({'guest': {'first_name': 'Ota', 'last_name': 'Guest', 'email': 'ota@x.test'},
                       'reservation': {'id': 'B1', 'room_type_code': 'STD', 'check_in': '2027-01-10',
                                       'check_out': '2027-01-12', 'rate_per_night': '120',
                                       'total_amount': '240'}}).encode()
    sig = hmac.new(WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()
    r = APIClient().post(f'/api/v1/channels/webhook/{pc.id}/', data=body, content_type='application/json',
                         HTTP_X_HUB_SIGNATURE_256=f'sha256={sig}')
    assert not Reservation.objects.filter(hotel=h.a, channel=channel).exists(), (r.status_code, r.data)


def _in_house(h):
    from apps.billing.models import Folio
    from apps.frontdesk.models import CheckIn
    res = Reservation.objects.create(hotel=h.a, guest=h.guest, check_in_date=date.today(),
                                     check_out_date=date.today() + timedelta(days=2), status='CHECKED_IN')
    ci = CheckIn.objects.create(reservation=res, room=h.room, guest=h.guest, registration_number='REG-P1',
                                expected_check_out=res.check_out_date)
    folio = Folio.objects.create(folio_number='F-P1', reservation=res, guest=h.guest)
    return res, ci, folio


def test_probe_pos_post_to_room_refused_when_billing_switched_off(h):
    from apps.billing.models import FolioCharge
    from apps.pos.models import MenuCategory, MenuItem, Outlet
    _res, ci, folio = _in_house(h)
    outlet = Outlet.objects.create(property=h.a, name='Bar', code='BAR', outlet_type='BAR')
    cat = MenuCategory.objects.create(outlet=outlet, name='Drinks')
    item = MenuItem.objects.create(category=cat, name='Beer', price=Decimal('5'))
    pos = _user(h.a, 'pos@a.test', 'POS_STAFF')
    c = _client(pos)
    r = c.post('/api/v1/pos/orders/', {'outlet': outlet.pk, 'check_in': ci.pk,
                                       'items': [{'menu_item': item.pk, 'quantity': 2}]}, format='json')
    assert r.status_code == 201, r.data
    h.a.disabled_modules = ['billing']
    h.a.save()
    r = c.post(f'/api/v1/pos/orders/{r.data["id"]}/post-to-room/')
    assert not FolioCharge.objects.filter(folio=folio).exists(), (r.status_code, r.data)


def test_probe_generate_audit_report_refused_when_night_audit_switched_off(h):
    from apps.reports.models import NightAudit
    NightAudit.objects.create(property=h.a, business_date=date.today() - timedelta(days=1),
                              status='COMPLETED', total_revenue=Decimal('777'))
    h.a.disabled_modules = ['night_audit']
    h.a.save()
    c = _client(h.acc)
    assert c.get('/api/v1/reports/night-audits/').status_code == 403   # control: module off
    r = c.post('/api/v1/reports/generate/', {'report_type': 'AUDIT',
                                             'start_date': str(date.today() - timedelta(days=5)),
                                             'end_date': str(date.today())}, format='json')
    assert r.status_code == 403 or not r.data.get('data'), r.data


# ── night audit: a completed audit can be re-dated ────────────────────────────

def test_probe_completed_night_audit_business_date_cannot_be_changed(h):
    from apps.reports.models import NightAudit
    d = date.today() - timedelta(days=3)
    audit = NightAudit.objects.create(property=h.a, business_date=d, status='COMPLETED')
    r = _client(h.mgr).patch(f'/api/v1/reports/night-audits/{audit.pk}/',
                             {'business_date': str(d - timedelta(days=30))}, format='json')
    audit.refresh_from_db()
    assert audit.business_date == d, (r.status_code, audit.business_date)



# ── housekeeping: "own rooms only" list rule bypassed by the room-status board ──

def test_probe_housekeeper_room_status_board_limited_to_own_rooms(h):
    from apps.housekeeping.models import HousekeepingTask
    hk = _user(h.a, 'hk@a.test', 'HOUSEKEEPING')
    other = Room.objects.create(hotel=h.a, room_type=h.rt, room_number='102', status='VD', is_active=True)
    HousekeepingTask.objects.create(room=h.room, task_type='CLEANING', assigned_to=hk,
                                    scheduled_date=date.today())
    c = _client(hk)
    listed = {r['id'] for r in c.get('/api/v1/rooms/').data['results']}
    assert listed == {h.room.pk}                                      # control: rule applied on rooms/
    board = {r['id'] for r in c.get('/api/v1/housekeeping/room-status/').data['rooms']}
    assert other.pk not in board, board


# ── billing: invoice payment lands on a closed folio ──────────────────────────

def test_probe_invoice_pay_refused_on_closed_folio(h):
    from apps.billing.models import Invoice, Payment
    _res, _ci, folio = _in_house(h)
    folio.status = 'CLOSED'
    folio.save(update_fields=['status'])
    inv = Invoice.objects.create(invoice_number='INV-P1', folio=folio, status='DRAFT',
                                 subtotal=Decimal('100'), total=Decimal('100'))
    r = _client(h.acc).post(f'/api/v1/billing/invoices/{inv.pk}/pay/', {'amount': '100'}, format='json')
    assert not Payment.objects.filter(folio=folio).exists(), (r.status_code, r.data)


# ── 500s on ordinary bad input ────────────────────────────────────────────────

@pytest.mark.parametrize('url', [
    '/api/v1/reservations/?start_date=2026-02-30',
    '/api/v1/reservations/arrivals/?date=tomorrow',
    '/api/v1/housekeeping/tasks/?start_date=x',
    '/api/v1/maintenance/requests/?end_date=x',
    '/api/v1/pos/orders/?start_date=x',
    '/api/v1/billing/cashier-shifts/?start_date=x',
    '/api/v1/frontdesk/check-ins/?start_date=x',
    '/api/v1/rooms/blocks/?start_date=x',
    '/api/v1/accounts/activity-logs/?start_date=x',
])
def test_probe_bad_date_filter_is_400_not_500(h, url):
    c = APIClient(raise_request_exception=False)
    c.force_authenticate(h.owner)
    assert c.get(url).status_code < 500


def test_probe_maintenance_assign_bad_id_is_400_not_500(h):
    from apps.maintenance.models import MaintenanceRequest
    mr = MaintenanceRequest.objects.create(property=h.a, request_number='MR-P1', title='Leak', description='d')
    c = APIClient(raise_request_exception=False)
    c.force_authenticate(h.mgr)
    assert c.post(f'/api/v1/maintenance/requests/{mr.pk}/assign/', {'assigned_to': 'abc'},
                  format='json').status_code < 500


def test_probe_invoice_pay_huge_amount_is_400_not_500(h):
    from apps.billing.models import Invoice
    _res, _ci, folio = _in_house(h)
    inv = Invoice.objects.create(invoice_number='INV-P2', folio=folio, status='DRAFT',
                                 subtotal=Decimal('100'), total=Decimal('100'))
    c = APIClient(raise_request_exception=False)
    c.force_authenticate(h.acc)
    assert c.post(f'/api/v1/billing/invoices/{inv.pk}/pay/', {'amount': '1e20'},
                  format='json').status_code < 500


# ── follow-ups ────────────────────────────────────────────────────────────────

def test_room_choices_for_housekeeper_lists_every_room(h):
    """A housekeeper with housekeeping.tasks sees only his tasks' rooms in /rooms/, but can
    choose any room of the property when creating a task."""
    hk = _user(h.a, 'hk@a.test', 'HOUSEKEEPING')
    other = Room.objects.create(hotel=h.a, room_type=h.rt, room_number='102', status='VD', is_active=True)
    rt_b = RoomType.objects.create(hotel=h.b, code='STD', name='Std', max_occupancy=2, base_rate=100)
    Room.objects.create(hotel=h.b, room_type=rt_b, room_number='901', status='VC', is_active=True)
    r = _client(hk).get('/api/v1/rooms/choices/')
    assert r.status_code == 200
    assert isinstance(r.data, list)
    assert {x['id'] for x in r.data} == {h.room.pk, other.pk}
    assert set(r.data[0]) >= {'id', 'room_number', 'floor', 'room_type'}
    pos = _user(h.a, 'pos@a.test', 'POS_STAFF')
    assert _client(pos).get('/api/v1/rooms/choices/').status_code == 403


def test_room_status_board_full_for_supervisor(h):
    Room.objects.create(hotel=h.a, room_type=h.rt, room_number='102', status='VD', is_active=True)
    board = _client(h.mgr).get('/api/v1/housekeeping/room-status/').data['rooms']
    assert len(board) == 2


def test_revenue_figures_null_without_financial(h):
    role = _custom(h.a, 'Report viewer', 'FRONT_DESK', ['reports.view'])
    viewer = _user(h.a, 'rv@a.test', 'FRONT_DESK', custom_role=role)
    DailyStatistics.objects.create(property=h.a, date=date.today(), total_revenue=Decimal('9999'),
                                   room_revenue=Decimal('9999'), adr=Decimal('99'), revpar=Decimal('50'))
    c = _client(viewer)
    d = c.get('/api/v1/reports/dashboard/').data
    assert 'total_revenue' in d and d['total_revenue'] is None and d['adr'] is None
    assert d['total_rooms'] is not None
    s = c.get('/api/v1/reports/summary/').data
    assert s['today']['revenue'] is None and s['period']['total_revenue'] is None
    o = c.get('/api/v1/reports/occupancy/').data
    assert all(row['adr'] is None for row in o['data']) and o['averages']['revpar'] is None
    assert c.get('/api/v1/reports/daily/').data['total_revenue'] is None
    assert c.get('/api/v1/reports/advanced-analytics/?metric=revenue').status_code == 403
    assert c.get('/api/v1/reports/advanced-analytics/?metric=occupancy').status_code == 200
    # with reports.financial the figures are there
    assert float(_client(h.acc).get('/api/v1/reports/daily/').data['total_revenue']) == 9999.0


def test_check_in_without_billing_opens_no_folio(h):
    from apps.billing.models import Folio
    h.a.disabled_modules = ['billing']
    h.a.save()
    res = Reservation.objects.create(hotel=h.a, guest=h.guest, check_in_date=date.today(),
                                     check_out_date=date.today() + timedelta(days=1), status='CONFIRMED')
    r = _client(h.fd).post('/api/v1/frontdesk/check-ins/', {'reservation': res.pk, 'room': h.room.pk,
                                                             'guest': h.guest.pk,
                                                             'expected_check_out': str(res.check_out_date)},
                           format='json')
    assert r.status_code == 201, r.data
    assert not Folio.objects.filter(reservation=res).exists()


def test_delete_guest_with_reservations_is_400(h):
    Reservation.objects.create(hotel=h.a, guest=h.guest, check_in_date=date.today(),
                               check_out_date=date.today() + timedelta(days=1), status='CONFIRMED')
    c = APIClient(raise_request_exception=False)
    c.force_authenticate(h.owner)
    r = c.delete(f'/api/v1/guests/{h.guest.pk}/')
    assert r.status_code == 400, r.status_code
    assert 'reservation' in str(r.data['detail'])
    assert Guest.objects.filter(pk=h.guest.pk).exists()


def test_cancel_checked_in_reservation_message(h):
    res, _ci, _folio = _in_house(h)
    r = _client(h.fd).post(f'/api/v1/reservations/{res.pk}/cancel/', {'reason': 'x'}, format='json')
    assert r.status_code == 400
    assert 'checked in' in r.data['error'] and 'Check the guest out' in r.data['error']


def test_owner_connects_channel_for_own_property(h):
    from apps.channels.models import Channel, PropertyChannel
    channel = Channel.objects.create(name='Probe OTA', code='PROBEOTA2', channel_type='OTA')
    c = _client(h.owner)
    r = c.post('/api/v1/channels/property-channels/', {'property': h.a.pk, 'channel': channel.pk,
                                                        'property_code': 'HA-1'}, format='json')
    assert r.status_code == 201, r.data
    assert PropertyChannel.objects.get(pk=r.data['id']).property_id == h.a.pk
    # another property's id: refused or ignored - never connected there
    r = c.post('/api/v1/channels/property-channels/', {'property': h.b.pk, 'channel': channel.pk,
                                                        'property_code': 'HB-1'}, format='json')
    assert r.status_code in (201, 400), r.data
    assert not PropertyChannel.objects.filter(property=h.b).exists()
    # without property (the server forces the user's own)
    ch2 = Channel.objects.create(name='Probe OTA 3', code='PROBEOTA3', channel_type='OTA')
    r = c.post('/api/v1/channels/property-channels/', {'channel': ch2.pk, 'property_code': 'HA-2'}, format='json')
    assert r.status_code == 201, r.data
    assert PropertyChannel.objects.get(pk=r.data['id']).property_id == h.a.pk
