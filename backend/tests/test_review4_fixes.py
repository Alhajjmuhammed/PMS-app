"""
Review round 4 (Dec 2026):
  1. guest document records need guests.documents for every method;
  2. /rates/calculate/ prices like PricingService (season priority, per night);
  4. a system admin working on one property loses the codes of its switched-off modules.
"""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import CustomRole, User
from apps.guests.models import GuestDocument
from apps.rates.models import DateRate, RatePlan, RoomRate, Season
from apps.rates.services import PricingService
from tests.test_fixes_billing_frontdesk_pos import make_hotel


@pytest.fixture
def h(db):
    return make_hotel('RV4')


def _client(user, **headers):
    c = APIClient()
    c.force_authenticate(user)
    if headers:
        c.credentials(**headers)
    return c


def _custom(h, email, perms):
    cr = CustomRole.objects.create(property=h['hotel'], name=email, base_role='FRONT_DESK', permissions=perms)
    user = User.objects.create_user(email=email, password='x-pass-123', first_name='A', last_name='B',
                                    role='FRONT_DESK', assigned_property=h['hotel'], custom_role=cr)
    return _client(user)


# ── 1. guest documents ────────────────────────────────────────────────────────

BASE = ['rooms.view', 'reservations.view', 'guests.view', 'guests.edit', 'guests.delete',
        'frontdesk.view', 'frontdesk.checkin']


@pytest.fixture
def doc(h):
    return GuestDocument.objects.create(guest=h['guest'], document_type='PASSPORT', document_number='SECRET999')


def _calls(h, doc):
    g = h['guest'].pk
    return [
        ('get', '/api/v1/guests/documents/', None),
        ('post', '/api/v1/guests/documents/', {'guest': g, 'document_type': 'VISA', 'document_number': 'NEW1'}),
        ('get', f'/api/v1/guests/documents/{doc.pk}/', None),
        ('patch', f'/api/v1/guests/documents/{doc.pk}/', {}),
        ('put', f'/api/v1/guests/documents/{doc.pk}/',
         {'guest': g, 'document_type': 'PASSPORT', 'document_number': 'SECRET999'}),
        ('get', f'/api/v1/guests/{g}/documents/', None),
        ('get', f'/api/v1/guests/{g}/documents/{doc.pk}/', None),
        ('delete', f'/api/v1/guests/{g}/documents/{doc.pk}/', None),
        ('delete', f'/api/v1/guests/documents/{doc.pk}/', None),
    ]


def test_documents_every_method_refused_without_guests_documents(h, doc):
    c = _custom(h, 'nodoc@rv4.test', BASE)
    for method, url, body in _calls(h, doc):
        resp = getattr(c, method)(url, body, format='json') if body is not None else getattr(c, method)(url)
        assert resp.status_code == 403, (method, url, resp.status_code)
        assert b'SECRET999' not in resp.content
        assert resp.data['permission'] == 'guests.documents'
    assert GuestDocument.objects.filter(pk=doc.pk, document_number='SECRET999').exists()
    assert GuestDocument.objects.count() == 1


def test_documents_every_method_allowed_with_guests_documents(h, doc):
    c = _custom(h, 'doc@rv4.test', BASE + ['guests.documents'])
    for method, url, body in _calls(h, doc):
        if method == 'delete' and not GuestDocument.objects.filter(pk=doc.pk).exists():
            doc = GuestDocument.objects.create(guest=h['guest'], document_type='PASSPORT',
                                               document_number='SECRET999')
            url = url.rsplit('/', 2)[0] + f'/{doc.pk}/'
        resp = getattr(c, method)(url, body, format='json') if body is not None else getattr(c, method)(url)
        assert resp.status_code in (200, 201, 204), (method, url, resp.status_code, resp.data)
        if method in ('patch', 'put') or (method == 'get' and url.endswith(f'/{doc.pk}/')):
            assert resp.data['document_number'] == 'SECRET999'


def test_documents_still_need_the_method_permission(h, doc):
    """guests.documents alone does not let you change or delete documents."""
    c = _custom(h, 'viewdoc@rv4.test', ['guests.view', 'guests.documents'])
    assert c.get(f'/api/v1/guests/documents/{doc.pk}/').status_code == 200
    assert c.patch(f'/api/v1/guests/documents/{doc.pk}/', {}, format='json').status_code == 403
    assert c.delete(f'/api/v1/guests/documents/{doc.pk}/').status_code == 403
    assert c.post('/api/v1/guests/documents/', {'guest': h['guest'].pk, 'document_type': 'VISA',
                                                'document_number': 'X'}, format='json').status_code == 403


def test_legacy_document_url_must_match_the_guest(h, doc):
    other = make_hotel('RV5')['guest']
    other.home_property = h['hotel']
    other.save()
    c = _custom(h, 'doc2@rv4.test', BASE + ['guests.documents'])
    assert c.get(f'/api/v1/guests/{other.pk}/documents/{doc.pk}/').status_code == 404


@pytest.mark.parametrize('role', ('FRONT_DESK', 'MANAGER', 'ADMIN'))
def test_builtin_roles_keep_documents(h, doc, role):
    user = User.objects.create_user(email=f'{role}@rv4.test', password='x-pass-123', first_name='A',
                                    last_name='B', role=role, assigned_property=h['hotel'])
    resp = _client(user).patch(f'/api/v1/guests/documents/{doc.pk}/', {'issuing_country': 'TZ'}, format='json')
    assert resp.status_code == 200, resp.data


# ── 2. rate calculation ───────────────────────────────────────────────────────

D = date(2030, 7, 1)   # a Monday


@pytest.fixture
def rates(h):
    hotel, rt = h['hotel'], h['rt']
    plan = RatePlan.objects.create(property=hotel, name='BAR', code='BAR')
    return {'hotel': hotel, 'rt': rt, 'plan': plan}


def _season(r, name, start, end, priority=0, single=None):
    s = Season.objects.create(property=r['hotel'], name=name, start_date=start, end_date=end, priority=priority)
    if single is not None:
        RoomRate.objects.create(rate_plan=r['plan'], room_type=r['rt'], season=s,
                                single_rate=Decimal(single), double_rate=Decimal(single) + 50)
    return s


def _calc(c, r, ci, co, **extra):
    return c.post('/api/v1/rates/calculate/', {'room_type': r['rt'].pk, 'rate_plan': r['plan'].pk,
                                               'check_in': str(ci), 'check_out': str(co), **extra}, format='json')


def _nightly(resp):
    return [d['rate'] for d in resp.data['daily_rates']]


@pytest.fixture
def mgr(h):
    user = User.objects.create_user(email='mgr@rv4.test', password='x-pass-123', first_name='A', last_name='B',
                                    role='MANAGER', assigned_property=h['hotel'])
    return _client(user)


def test_overlapping_seasons_priority_wins(rates, mgr):
    _season(rates, 'Event', D - timedelta(30), D + timedelta(60), priority=10, single=300)
    _season(rates, 'July', D, D + timedelta(30), priority=0, single=150)
    resp = _calc(mgr, rates, D + timedelta(9), D + timedelta(10))
    assert resp.status_code == 200, resp.data
    assert _nightly(resp) == [300.0]
    assert resp.data['daily_rates'][0]['season'] == 'Event'


def test_equal_priority_more_specific_season_wins(rates, mgr):
    _season(rates, 'Summer', D - timedelta(30), D + timedelta(60), single=300)
    _season(rates, 'July', D, D + timedelta(30), single=150)
    assert _nightly(_calc(mgr, rates, D + timedelta(9), D + timedelta(10))) == [150.0]


def test_uncovered_day_never_uses_another_seasons_rate(rates, mgr):
    _season(rates, 'Xmas', date(2030, 12, 20), date(2030, 12, 31), single=999)
    # no season-less rate: the room type's base rate (100)
    assert _nightly(_calc(mgr, rates, D, D + timedelta(1))) == [100.0]
    # a season-less rate wins over the base rate
    RoomRate.objects.create(rate_plan=rates['plan'], room_type=rates['rt'], single_rate=80, double_rate=90)
    assert _nightly(_calc(mgr, rates, D, D + timedelta(1))) == [80.0]


def test_no_rate_at_all_is_a_clear_error(rates, mgr):
    rates['rt'].base_rate = 0
    rates['rt'].save()
    _season(rates, 'Xmas', date(2030, 12, 20), date(2030, 12, 31), single=999)
    resp = _calc(mgr, rates, D, D + timedelta(1))
    assert resp.status_code == 404
    assert 'No rate found' in resp.data['error']


def test_stay_across_two_seasons_and_boundaries(rates, mgr):
    # Low ends on D+1, High starts on D+2; stay D..D+3 = nights D, D+1, D+2
    _season(rates, 'Low', D - timedelta(10), D + timedelta(1), single=100)
    _season(rates, 'High', D + timedelta(2), D + timedelta(20), single=200)
    resp = _calc(mgr, rates, D, D + timedelta(3))
    assert resp.status_code == 200, resp.data
    assert _nightly(resp) == [100.0, 100.0, 200.0]
    assert resp.data['base_amount'] == 400.0
    # the check-out day (first High night D+2 here) is not charged
    assert _nightly(_calc(mgr, rates, D, D + timedelta(2))) == [100.0, 100.0]


def test_day_of_week_and_date_rates_apply_per_night(rates, mgr):
    _season(rates, 'S', D - timedelta(10), D + timedelta(20), single=100)
    rr = RoomRate.objects.get(season__name='S')
    rr.tuesday_rate = Decimal('130')
    rr.save()
    DateRate.objects.create(room_type=rates['rt'], rate_plan=rates['plan'], date=D + timedelta(2), rate=Decimal('170'))
    other_plan = RatePlan.objects.create(property=rates['hotel'], name='Corp', code='CORP')
    DateRate.objects.create(room_type=rates['rt'], rate_plan=other_plan, date=D, rate=Decimal('1'))
    # Mon 100 (other plan's date rate ignored), Tue 130, Wed date rate 170
    assert _nightly(_calc(mgr, rates, D, D + timedelta(3))) == [100.0, 130.0, 170.0]
    DateRate.objects.create(room_type=rates['rt'], rate_plan=None, date=D + timedelta(3), rate=1, is_closed=True)
    resp = _calc(mgr, rates, D, D + timedelta(4))
    assert resp.status_code == 400 and 'closed' in resp.data['error']


def test_calculate_equals_reservation_calculate_price(rates, mgr):
    _season(rates, 'Low', D - timedelta(10), D + timedelta(1), single=100)
    _season(rates, 'High', D + timedelta(2), D + timedelta(20), priority=5, single=200)
    _season(rates, 'Inside', D + timedelta(3), D + timedelta(4), priority=1, single=50)
    for adults, children in ((1, 0), (2, 1), (3, 2)):
        a = _calc(mgr, rates, D, D + timedelta(6), adults=adults, children=children)
        b = mgr.post('/api/v1/reservations/calculate-price/', {
            'room_type_id': rates['rt'].pk, 'rate_plan_id': rates['plan'].pk,
            'check_in_date': str(D), 'check_out_date': str(D + timedelta(6)),
            'adults': adults, 'children': children}, format='json')
        assert a.status_code == b.status_code == 200, (a.data, b.data)
        for key in ('daily_rates', 'base_amount', 'discount_amount', 'subtotal', 'tax_amount', 'total_amount'):
            assert a.data[key] == b.data[key], key
        assert a.data['total'] == b.data['total_amount']
        direct = PricingService.calculate_room_rate(rates['rt'].pk, rates['plan'].pk, D, D + timedelta(6),
                                                    adults, children)
        assert direct['total_amount'] == a.data['total_amount']


def test_default_plan_used_without_rate_plan(rates, mgr):
    _season(rates, 'S', D - timedelta(10), D + timedelta(20), single=110)
    resp = mgr.post('/api/v1/rates/calculate/', {'room_type': rates['rt'].pk, 'check_in': str(D),
                                                 'check_out': str(D + timedelta(1))}, format='json')
    assert resp.status_code == 200 and _nightly(resp) == [110.0] and resp.data['rate_plan'] == 'BAR'


# ── 4. system admin on a property with a switched-off module ─────────────────

@pytest.fixture
def root(db):
    return User.objects.create_superuser(email='root@rv4.test', password='x-pass-123', first_name='S',
                                         last_name='U')


def test_acting_admin_loses_switched_off_module_codes(h, root):
    hotel = h['hotel']
    hotel.disabled_modules = ['pos']
    hotel.save()
    acting = _client(root, HTTP_X_PROPERTY_ID=str(hotel.pk))
    me = acting.get('/api/v1/auth/me/').data
    assert 'pos' not in me['modules']
    assert not any(c.startswith('pos.') for c in me['permissions'])
    assert 'rooms.view' in me['permissions'] and 'roles.manage' in me['permissions']
    resp = acting.get('/api/v1/pos/outlets/')
    assert resp.status_code == 403
    assert 'switched off' in resp.data['detail']
    # other modules work
    assert acting.get('/api/v1/rooms/').status_code == 200
    # ... and he can switch the module back on
    resp = acting.put('/api/v1/permissions/modules/', {'disabled_modules': []}, format='json')
    assert resp.status_code == 200, resp.data
    me = acting.get('/api/v1/auth/me/').data
    assert 'pos' in me['modules'] and 'pos.view' in me['permissions']
    assert acting.get('/api/v1/pos/outlets/').status_code == 200


def test_admin_without_property_unchanged(h, root):
    hotel = h['hotel']
    hotel.disabled_modules = ['pos']
    hotel.save()
    plain = _client(root)
    me = plain.get('/api/v1/auth/me/').data
    assert 'pos.view' in me['permissions'] and 'pos' in me['modules']
    # superuser-only endpoints that belong to no switchable module still work while acting
    acting = _client(root, HTTP_X_PROPERTY_ID=str(hotel.pk))
    assert acting.get('/api/v1/permissions/modules/').status_code == 200
    assert acting.get('/api/v1/properties/').status_code == 200


def test_engine_effective_permissions_for_acting_admin(h, root):
    from api import perms as P
    hotel = h['hotel']
    hotel.disabled_modules = ['pos', 'channels']
    hotel.save()
    assert 'pos.view' in P.effective_permissions(root)
    root.assigned_property = hotel
    root._acting_property_id = hotel.pk
    perms = P.effective_permissions(root)   # cache key includes the selection
    assert 'pos.view' not in perms and 'channels.view' not in perms and 'billing.view' in perms
