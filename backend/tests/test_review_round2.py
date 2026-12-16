"""
Second-round review fixes (prr2, Dec 2026): regression tests. The first seven failed
on ecc5f7b.
"""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import CustomRole, User
from apps.properties.models import Property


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
    c.raise_request_exception = False
    return c


@pytest.fixture
def h(db):
    a = Property.objects.create(name='Hotel A', code='HA')
    b = Property.objects.create(name='Hotel B', code='HB')
    ns = type('NS', (), {})()
    ns.a, ns.b = a, b
    ns.owner = _user(a, 'owner@a.test', 'ADMIN')
    ns.mgr = _user(a, 'mgr@a.test', 'MANAGER')
    ns.fd = _user(a, 'fd@a.test', 'FRONT_DESK')
    return ns


def _payment_today(prop, amount):
    from apps.billing.models import Folio, Payment
    from apps.guests.models import Guest
    from apps.reservations.models import Reservation
    g = Guest.objects.create(first_name='Pay', last_name='Er', phone='1', home_property=prop)
    res = Reservation.objects.create(hotel=prop, guest=g, check_in_date=date.today(),
                                     check_out_date=date.today() + timedelta(days=1), status='CONFIRMED')
    folio = Folio.objects.create(folio_number=f'F-{prop.code}', folio_type='GUEST', reservation=res, guest=g)
    Payment.objects.create(folio=folio, amount=Decimal(amount), payment_method='CASH', status='COMPLETED',
                           payment_date=timezone.now())


# ── money without reports.financial ──────────────────────────────────────────

def test_probe_frontdesk_dashboard_stats_hides_revenue_without_financial(h):
    """/frontdesk/dashboard-stats/ answers the day's payment total (the figure
    /reports/dashboard/ nulls as 'revenue') to anybody with frontdesk.view."""
    _payment_today(h.a, '4321')
    role = CustomRole.objects.create(property=h.a, name='Desk only', base_role='FRONT_DESK',
                                     permissions=['frontdesk.view'])
    clerk = _user(h.a, 'clerk@a.test', 'FRONT_DESK', custom_role=role)
    for user in (clerk, h.fd):   # neither has reports.financial
        r = _client(user).get('/api/v1/frontdesk/dashboard-stats/')
        assert r.status_code == 200
        assert r.data['revenue_today'] is None and r.data['money_received_today'] is None, user.email
    # control: the owner sees it
    r = _client(h.owner).get('/api/v1/frontdesk/dashboard-stats/')
    assert r.data['money_received_today'] == 4321


# ── 500 on duplicate codes (unique_together with the server-set property) ────

def test_probe_amenity_inventory_duplicate_code_is_400_not_500(h):
    body = {'name': 'Soap', 'code': 'SOAP', 'quantity': 10, 'reorder_level': 2, 'unit_cost': '1.00'}
    c = _client(h.mgr)
    assert c.post('/api/v1/housekeeping/inventory/amenities/', body, format='json').status_code == 201
    r = c.post('/api/v1/housekeeping/inventory/amenities/', body, format='json')
    assert r.status_code == 400, r.status_code


def test_probe_linen_inventory_duplicate_type_is_400_not_500(h):
    body = {'linen_type': 'TOWEL', 'quantity_total': 10}
    from apps.housekeeping.models import LinenInventory
    body['linen_type'] = LinenInventory.LinenType.choices[0][0]
    c = _client(h.mgr)
    assert c.post('/api/v1/housekeeping/inventory/linens/', body, format='json').status_code == 201
    r = c.post('/api/v1/housekeeping/inventory/linens/', body, format='json')
    assert r.status_code == 400, r.status_code


def test_probe_rate_plan_duplicate_code_is_400_not_500(h):
    body = {'name': 'Rack', 'code': 'RACK', 'rate_type': 'RACK'}
    c = _client(h.mgr)
    assert c.post('/api/v1/rates/plans/', body, format='json').status_code == 201
    r = c.post('/api/v1/rates/plans/', body, format='json')
    assert r.status_code == 400, r.status_code


def test_probe_room_type_patch_duplicate_code_is_400_not_500(h):
    from apps.rooms.models import RoomType
    RoomType.objects.create(hotel=h.a, code='STD', name='Std', max_occupancy=2, base_rate=100)
    dlx = RoomType.objects.create(hotel=h.a, code='DLX', name='Dlx', max_occupancy=2, base_rate=100)
    r = _client(h.mgr).patch(f'/api/v1/rooms/types/{dlx.pk}/', {'code': 'STD'}, format='json')
    assert r.status_code == 400, r.status_code


def test_probe_rate_plan_patch_duplicate_code_is_400_not_500(h):
    from apps.rates.models import RatePlan
    RatePlan.objects.create(property=h.a, name='Rack', code='RACK', rate_type='RACK')
    bar = RatePlan.objects.create(property=h.a, name='Bar', code='BAR', rate_type='RACK')
    r = _client(h.mgr).patch(f'/api/v1/rates/plans/{bar.pk}/', {'code': 'RACK'}, format='json')
    assert r.status_code == 400, r.status_code


# ── night audit money without reports.financial ──────────────────────────────

def test_probe_night_audit_revenue_needs_financial(h):
    """Night audits carry the day's revenue / payments; the web night-audit page hides
    them without reports.financial, the API answers them to any night_audit.view holder."""
    from apps.reports.models import NightAudit
    audit = NightAudit.objects.create(property=h.a, business_date=date.today() - timedelta(days=1),
                                      status='COMPLETED', completed_at=timezone.now(), room_revenue=Decimal('5000'),
                                      total_revenue=Decimal('6000'), payments_collected=Decimal('4000'))
    role = CustomRole.objects.create(property=h.a, name='Night clerk', base_role='FRONT_DESK',
                                     permissions=['night_audit.view'])
    clerk = _user(h.a, 'night@a.test', 'FRONT_DESK', custom_role=role)
    c = _client(clerk)
    assert c.get('/api/v1/reports/revenue/').status_code == 403   # control: no reports.financial
    r = c.get(f'/api/v1/reports/night-audits/{audit.pk}/')
    assert r.status_code == 200
    leaked = {k: r.data[k] for k in ('room_revenue', 'total_revenue', 'payments_collected') if r.data[k] is not None}
    d = c.get('/api/v1/reports/night-audits/dashboard/')
    assert d.status_code == 200
    if d.data.get('total_revenue_this_month') not in (None,):
        leaked['dashboard.total_revenue_this_month'] = d.data['total_revenue_this_month']
    assert not leaked, leaked


def test_night_audit_money_visible_with_financial(h):
    from apps.reports.models import NightAudit
    audit = NightAudit.objects.create(property=h.a, business_date=date.today() - timedelta(days=1),
                                      status='COMPLETED', completed_at=timezone.now(),
                                      total_revenue=Decimal('6000'))
    c = _client(h.owner)
    assert Decimal(str(c.get(f'/api/v1/reports/night-audits/{audit.pk}/').data['total_revenue'])) == 6000
    assert Decimal(str(c.get('/api/v1/reports/night-audits/dashboard/').data['total_revenue_this_month'] or 0)) \
        in (Decimal('0'), Decimal('6000'))   # month boundary: yesterday may be last month


def test_duplicate_check_allows_same_code_in_other_property_and_self_update(h):
    from apps.rates.models import RatePlan
    RatePlan.objects.create(property=h.b, name='Rack', code='RACK', rate_type='RACK')
    c = _client(h.mgr)
    r = c.post('/api/v1/rates/plans/', {'name': 'Rack', 'code': 'RACK', 'rate_type': 'RACK'}, format='json')
    assert r.status_code == 201, r.data
    r = c.patch(f'/api/v1/rates/plans/{r.data["id"]}/', {'code': 'RACK', 'name': 'Rack 2'}, format='json')
    assert r.status_code == 200, r.data


def test_unique_integrity_error_is_400_duplicate():
    from django.db import IntegrityError
    from api.exceptions import exception_handler
    r = exception_handler(IntegrityError('UNIQUE constraint failed: rates_rateplan.property_id, rates_rateplan.code'), {})
    assert r.status_code == 400 and r.data['code'] == 'duplicate'
    assert exception_handler(IntegrityError('NOT NULL constraint failed: x.y'), {}) is None


def test_linen_parts_cannot_be_more_than_the_total(h):
    from apps.housekeeping.models import LinenInventory
    kind = LinenInventory.LinenType.choices[0][0]
    c = _client(h.mgr)
    url = '/api/v1/housekeeping/inventory/linens/'
    too_many = {'linen_type': kind, 'quantity_total': 10, 'quantity_in_use': 6, 'quantity_damaged': 5}
    r = c.post(url, too_many, format='json')
    assert r.status_code == 400, r.data
    assert 'more than the total' in str(r.data)
    made = c.post(url, {**too_many, 'quantity_damaged': 4}, format='json')
    assert made.status_code == 201, made.data
    row = f"{url}{made.data['id']}/"
    assert c.patch(row, {'quantity_in_laundry': 1}, format='json').status_code == 400
    assert c.patch(row, {'quantity_total': 9}, format='json').status_code == 400
    assert c.patch(row, {'reorder_level': 3}, format='json').status_code == 200
    assert c.patch(row, {'quantity_total': 12, 'quantity_in_laundry': 2}, format='json').status_code == 200
