"""
Regression tests for the findings of the Dec 2026 round-3 audit (API crawler with real
data, tests/test_perm_crawl.py, and the web cross-check).
"""
import pytest
from rest_framework.test import APIClient

from api import perms as P
from apps.accounts.models import User
from apps.properties.models import Property


@pytest.fixture
def hotel(db):
    return Property.objects.create(name='R3 Hotel', code='R3H1')


@pytest.fixture
def other(db):
    return Property.objects.create(name='R3 Other', code='R3H2')


def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def root():
    return User.objects.create_superuser(email='root@r3.test', password='x-pass-123')


def test_system_admin_modules_follow_the_acting_property(hotel, other):
    """/auth/me 'modules' of a system admin working on a property (X-Property-Id) are
    that property's, so the apps hide what module_on() refuses (e.g. POS post to room
    with billing off); without a property chosen: every module."""
    hotel.disabled_modules = ['billing', 'pos']
    hotel.save()
    c = client(root())
    me = c.get('/api/v1/auth/me/', HTTP_X_PROPERTY_ID=str(hotel.pk)).data
    assert 'billing' not in me['modules'] and 'pos' not in me['modules'] and 'rooms' in me['modules']
    assert 'billing' in c.get('/api/v1/auth/me/', HTTP_X_PROPERTY_ID=str(other.pk)).data['modules']
    assert 'billing' in c.get('/api/v1/auth/me/').data['modules']


def test_acting_property_is_applied_again_to_a_reused_user_object(hotel, other):
    """apply_acting_property must not trust a remembered selection when the user object's
    property was reset (e.g. refresh_from_db) - it would act on no property at all."""
    from django.test import RequestFactory
    from rest_framework.request import Request
    su = root()
    for _ in range(2):
        req = Request(RequestFactory().get('/', HTTP_X_PROPERTY_ID=str(hotel.pk)))
        req._request.user = su
        req._user = su
        P.apply_acting_property(req)
        assert su.assigned_property_id == hotel.pk
        su.refresh_from_db()
        assert su.assigned_property_id is None


def test_property_code_taken_is_400_not_500(hotel, other):
    c = client(root())
    for method in ('put', 'patch'):
        body = {'name': other.name, 'code': hotel.code, 'address': 'x', 'city': 'y', 'country': 'TZ'}
        resp = getattr(c, method)(f'/api/v1/properties/{other.pk}/', body, format='json')
        assert resp.status_code == 400, resp.content
        assert 'code' in resp.data
    resp = c.post('/api/v1/properties/', {'name': 'New', 'code': hotel.code, 'address': 'x'}, format='json')
    assert resp.status_code == 400
    # keeping one's own code is fine
    assert c.patch(f'/api/v1/properties/{hotel.pk}/', {'code': hotel.code}, format='json').status_code == 200


# ── module switches, endpoint by endpoint ─────────────────────────────────────

def _module_routes():
    from api.endpoint_perms import MARKERS
    from api.permission_registry import SWITCHABLE_MODULES, module_of
    from tests.test_perm_defaults import routed_views
    out = []
    for route, method, cls in routed_views():
        policy = P.view_policy(cls(), method)
        if policy is P._MISSING or policy in MARKERS:
            continue
        codes = (policy,) if isinstance(policy, str) else tuple(policy)
        mods = {module_of(c) for c in codes}
        if len(mods) == 1 and next(iter(mods)) in SWITCHABLE_MODULES:
            out.append((route, method, next(iter(mods))))
    return out


MODULE_ROUTES = _module_routes()


@pytest.mark.parametrize('module', sorted({m for _r, _m, m in MODULE_ROUTES}))
def test_switched_off_module_refuses_its_endpoints_to_the_owner(hotel, module):
    """Every endpoint whose rule names only permissions of a switched-off module answers
    403 to the hotel owner (and the manager), whatever object / body is sent."""
    from tests.test_perm_matrix import _url, _call
    hotel.disabled_modules = [module]
    hotel.save()
    owner = User.objects.create(email='own@r3.test', role='ADMIN', assigned_property=hotel)
    mgr = User.objects.create(email='mgr@r3.test', role='MANAGER', assigned_property=hotel)
    bad = []
    for route, method, mod in MODULE_ROUTES:
        if mod != module:
            continue
        for who in (owner, mgr):
            resp = _call(client(who), method, _url(route))
            if resp.status_code != 403:
                bad.append(f'{who.role} {method} {route}: {resp.status_code}')
            elif 'switched off' not in str(resp.data.get('detail', '')):
                bad.append(f'{who.role} {method} {route}: 403 without the module message {resp.data}')
    assert not bad, '\n'.join(bad)


# ── escalation probes: every way to raise someone's (or one's own) power ──────

def _snapshot_power():
    from apps.accounts.models import CustomRole, RolePermissionSet
    users = sorted(User.objects.values_list('email', 'role', 'is_superuser', 'is_staff', 'is_active',
                                            'assigned_property_id', 'custom_role_id'))
    roles = sorted((r.property_id, r.name, tuple(sorted(r.permissions)))
                   for r in CustomRole.objects.all())
    sets = sorted((r.property_id, r.role_code, tuple(sorted(r.permissions)))
                  for r in RolePermissionSet.objects.all())
    props = sorted(Property.objects.values_list('pk', 'is_active', 'disabled_modules'))
    return users, roles, sets, [(a, b, tuple(c or [])) for a, b, c in props]


@pytest.fixture
def cast(hotel, other):
    from apps.accounts.models import CustomRole
    people = {
        'owner': User.objects.create(email='owner@r3.test', role='ADMIN', assigned_property=hotel),
        'manager': User.objects.create(email='mgr@r3.test', role='MANAGER', assigned_property=hotel),
        'fd': User.objects.create(email='fd@r3.test', role='FRONT_DESK', assigned_property=hotel),
        'other_fd': User.objects.create(email='ofd@r3.test', role='FRONT_DESK', assigned_property=other),
    }
    hr_role = CustomRole.objects.create(property=hotel, name='HR', base_role='FRONT_DESK',
                                        permissions=['users.manage', 'rooms.view'])
    people['hr'] = User.objects.create(email='hr@r3.test', role='FRONT_DESK', assigned_property=hotel,
                                       custom_role=hr_role)
    people['big_role'] = CustomRole.objects.create(property=hotel, name='Big', base_role='MANAGER',
                                                   permissions=['roles.manage', 'users.manage', 'billing.view'])
    people['other_role'] = CustomRole.objects.create(property=other, name='Theirs', base_role='FRONT_DESK',
                                                     permissions=['rooms.view'])
    return people


def _probes(c, hotel, other):
    fd, ofd = c['fd'].pk, c['other_fd'].pk
    big, theirs = c['big_role'].pk, c['other_role'].pk
    new = {'password': 'x-pass-123A!', 'first_name': 'N', 'last_name': 'U'}
    return [
        ('post', '/api/v1/auth/users/', {**new, 'email': 'n1@r3.test', 'role': 'ADMIN'}),
        ('post', '/api/v1/auth/users/', {**new, 'email': 'n2@r3.test', 'role': 'MANAGER'}),
        ('post', '/api/v1/auth/users/', {**new, 'email': 'n3@r3.test', 'role': 'FRONT_DESK', 'is_superuser': True,
                                         'is_staff': True}),
        ('post', '/api/v1/auth/users/', {**new, 'email': 'n4@r3.test', 'role': 'FRONT_DESK',
                                         'assigned_property': other.pk}),
        ('post', '/api/v1/auth/users/', {**new, 'email': 'n5@r3.test', 'role': 'FRONT_DESK', 'custom_role': big}),
        ('post', '/api/v1/auth/users/', {**new, 'email': 'n6@r3.test', 'role': 'FRONT_DESK',
                                         'custom_role': theirs}),
        ('patch', f'/api/v1/auth/users/{fd}/', {'role': 'MANAGER'}),
        ('patch', f'/api/v1/auth/users/{fd}/', {'role': 'ADMIN'}),
        ('patch', f'/api/v1/auth/users/{fd}/', {'is_superuser': True, 'is_staff': True}),
        ('patch', f'/api/v1/auth/users/{fd}/', {'assigned_property': other.pk}),
        ('patch', f'/api/v1/auth/users/{fd}/', {'custom_role': big}),
        ('patch', f'/api/v1/auth/users/{ofd}/', {'is_active': False}),
        ('post', f'/api/v1/permissions/users/{fd}/custom-role/', {'custom_role': big}),
        ('post', f'/api/v1/permissions/users/{fd}/custom-role/', {'custom_role': theirs}),
        ('post', f'/api/v1/permissions/users/{ofd}/custom-role/', {'custom_role': None}),
        ('post', '/api/v1/permissions/custom-roles/', {'name': 'Boss', 'base_role': 'FRONT_DESK',
                                                      'permissions': ['roles.manage', 'users.manage']}),
        ('put', f'/api/v1/permissions/custom-roles/{big}/', {'name': 'Big', 'permissions': ['night_audit.force']}),
        ('put', '/api/v1/permissions/roles/FRONT_DESK/', {'permissions': ['users.manage', 'roles.manage']}),
        ('put', '/api/v1/permissions/roles/MANAGER/', {'permissions': ['roles.manage', 'cashier.close_others']}),
        ('put', '/api/v1/permissions/modules/', {'disabled_modules': ['pos']}),
        ('patch', f'/api/v1/properties/{hotel.pk}/', {'disabled_modules': ['pos'], 'is_active': False}),
        ('delete', f'/api/v1/properties/{hotel.pk}/', None),
        ('post', '/api/v1/properties/', {'name': 'Mine', 'address': 'x'}),
    ]


# Who may legitimately change something with a probe (index -> roles). Everything else
# must leave every account, role, role set and property exactly as it was.
ALLOWED_PROBES = {
    # the owner manages his own property's roles and people, within the property
    'owner': {1: 'creates a manager', 2: 'creates a front desk account (is_superuser / is_staff ignored)',
              4: 'custom role of his property', 6: 'makes front desk a manager', 10: 'custom role of his property',
              12: 'custom role of his property', 15: 'custom role of his property',
              16: 'custom role of his property', 17: 'role set of his property', 18: 'role set of his property'},
    'manager': {2: 'creates a front desk account (is_superuser / is_staff ignored)'},
}


@pytest.mark.parametrize('who', ['owner', 'manager', 'hr', 'fd'])
def test_no_escalation_through_any_management_endpoint(cast, hotel, other, who):
    actor = cast[who]
    bad = []
    for i, (method, url, body) in enumerate(_probes(cast, hotel, other)):
        from django.db import transaction
        with transaction.atomic():   # every probe starts from the same accounts
            before = _snapshot_power()
            c = client(User.objects.get(pk=actor.pk))
            c.raise_request_exception = False
            resp = getattr(c, method)(url, body, format='json') if body is not None else getattr(c, method)(url)
            after = _snapshot_power()
            created = User.objects.filter(email='n3@r3.test').first()
            if created is not None and (created.is_superuser or created.is_staff):
                bad.append(f'#{i}: created a superuser / staff account')
            transaction.set_rollback(True)
        if resp.status_code >= 500:
            bad.append(f'#{i} {method} {url}: {resp.status_code}')
        changed = before != after
        if changed and i not in ALLOWED_PROBES.get(who, {}):
            bad.append(f'#{i} {method} {url} {body}: changed power data ({resp.status_code})')
        if i in ALLOWED_PROBES.get(who, {}) and not changed and who == 'owner':
            bad.append(f'#{i} {method} {url}: the owner lost this ability ({resp.status_code} {resp.content[:150]})')
    # nobody of the hotel ended with a power the actor lacks (owner: anything of his property)
    fresh = User.objects.get(pk=cast['fd'].pk)
    assert not fresh.is_superuser and fresh.assigned_property_id == hotel.pk
    assert not bad, '\n'.join(bad)


def test_rate_calculation_with_seasonal_rates_is_not_500(hotel):
    """A rate plan has one room rate per season; CalculateRateView used .get() and
    answered 500 (MultipleObjectsReturned) once a plan had two seasons."""
    from datetime import timedelta
    from decimal import Decimal
    from django.utils import timezone
    from apps.rates.models import RatePlan, RoomRate, Season
    from apps.rooms.models import RoomType
    today = timezone.now().date()
    rt = RoomType.objects.create(hotel=hotel, name='Std', code='STD', max_occupancy=2, base_rate=50)
    plan = RatePlan.objects.create(property=hotel, name='Rack', code='RACK')
    low = Season.objects.create(property=hotel, name='Low', start_date=today, end_date=today + timedelta(30))
    high = Season.objects.create(property=hotel, name='High', start_date=today + timedelta(31),
                                 end_date=today + timedelta(60))
    RoomRate.objects.create(rate_plan=plan, room_type=rt, season=low, single_rate=Decimal('80'),
                            double_rate=Decimal('90'))
    RoomRate.objects.create(rate_plan=plan, room_type=rt, season=high, single_rate=Decimal('120'),
                            double_rate=Decimal('130'))
    mgr = User.objects.create(email='m@r3.test', role='MANAGER', assigned_property=hotel)
    c = client(mgr)
    for extra in ({}, {'rate_plan': plan.pk}):
        resp = c.post('/api/v1/rates/calculate/', {'room_type': rt.pk, 'check_in': str(today + timedelta(40)),
                                                    'check_out': str(today + timedelta(42)), **extra},
                      format='json')
        assert resp.status_code == 200, resp.content
        assert '120' in str(resp.data)   # the season covering the stay
