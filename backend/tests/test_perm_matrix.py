"""
Endpoint x person matrix (real HTTP requests).

For every routed endpoint and method, and for every built-in role, a custom role, a
person without a property, a person of another property and an inactive person:
the request is refused (401/403) exactly when the permission rule of the endpoint
(api/endpoint_perms.py / required_perms, with the engine's role defaults) says so,
and nothing answers 500.

Objects in URLs do not exist (id 987654), so an allowed request ends in 404 / 400 /
2xx without touching data; refusals happen before the object is looked up.
The system admin is checked with X-Property-Id (strict) and without it (no 500 only).
Object-level rules and cross-property writes: tests/test_perm_object_rules.py.
"""
import re

import pytest
from rest_framework.test import APIClient

from api import perms as P
from apps.accounts.models import CustomRole, User
from apps.properties.models import Property
from tests.test_perm_defaults import routed_views

MISSING_ID = '987654'
PARAM_VALUES = {'role': 'FRONT_DESK', 'date': '2026-01-01', 'name': 'missing/file.pdf'}

CUSTOM_PERMS = ['rooms.view', 'housekeeping.work', 'maintenance.report', 'pos.order', 'reports.view',
                'guests.view', 'billing.view']

PEOPLE = ['SUPERUSER', 'ADMIN', 'MANAGER', 'FRONT_DESK', 'HOUSEKEEPING', 'MAINTENANCE', 'ACCOUNTANT',
          'POS_STAFF', 'GUEST', 'CUSTOM', 'NO_PROPERTY', 'OTHER_PROPERTY_MANAGER', 'INACTIVE_MANAGER']


def _url(route):
    def sub(m):
        kind, name = m.group(1), m.group(2)
        if kind == 'int':
            return MISSING_ID
        return PARAM_VALUES.get(name, 'x')
    return '/api/v1/' + re.sub(r'<(\w+):(\w+)>', sub, route)


ROUTES = list(routed_views())


def test_no_shadowed_duplicate_routes():
    """A URL pattern listed twice: the second one is dead code (Dec 2026 clean-up)."""
    from django.urls import get_resolver
    from tests.test_perm_defaults import _walk
    seen, dupes = set(), []
    for route, _p in _walk(get_resolver()):
        if route.startswith('api/v1/'):
            if route in seen:
                dupes.append(route)
            seen.add(route)
    assert not dupes, dupes



@pytest.fixture(autouse=True)
def _fresh_throttle_cache():
    """Many requests per test: keep the rate limits / throttles (cache based) from
    leaking into later tests (user ids repeat in the in-memory test database)."""
    from django.core.cache import cache
    cache.clear()
    yield
    cache.clear()

@pytest.fixture
def people(db):
    home = Property.objects.create(name='Home', code='HOME')
    other = Property.objects.create(name='Other', code='OTHR')
    out = {}
    for role in ['ADMIN', 'MANAGER', 'FRONT_DESK', 'HOUSEKEEPING', 'MAINTENANCE', 'ACCOUNTANT', 'POS_STAFF',
                 'GUEST']:
        out[role] = User.objects.create(email=f'{role.lower()}@home.test', role=role, assigned_property=home)
    out['SUPERUSER'] = User.objects.create(email='root@home.test', role='ADMIN', is_superuser=True,
                                           is_staff=True)
    cr = CustomRole.objects.create(property=home, name='Night porter', base_role='FRONT_DESK',
                                   permissions=CUSTOM_PERMS)
    out['CUSTOM'] = User.objects.create(email='custom@home.test', role='FRONT_DESK', assigned_property=home,
                                        custom_role=cr)
    out['NO_PROPERTY'] = User.objects.create(email='noprop@home.test', role='MANAGER')
    out['OTHER_PROPERTY_MANAGER'] = User.objects.create(email='mgr@other.test', role='MANAGER',
                                                        assigned_property=other)
    out['INACTIVE_MANAGER'] = User.objects.create(email='gone@home.test', role='MANAGER', assigned_property=home,
                                                  is_active=False)
    return home, out


def _call(client, method, url, **extra):
    client.raise_request_exception = False   # a crash is reported as the 500 it would be
    fn = getattr(client, method.lower())
    if method in ('POST', 'PUT', 'PATCH'):
        return fn(url, {}, format='json', **extra)
    return fn(url, **extra)


@pytest.mark.parametrize('route,method,cls', ROUTES, ids=[f'{r} {m}' for r, m, _ in ROUTES])
def test_endpoint_access_matches_rule(route, method, cls, people):
    home, users = people
    policy = P.view_policy(cls(), method)
    assert policy is not P._MISSING, f'{route} {method} has no permission rule'
    url = _url(route)
    problems = []
    if route.startswith('pos-link/'):   # signed by a connected restaurant, not for people: nobody gets in
        for who in (*PEOPLE, None):
            client = APIClient()
            if who:
                client.force_authenticate(users[who])
            assert _call(client, method, url).status_code == 401, who
        return
    for who in PEOPLE:
        user = users[who]
        client = APIClient()
        client.force_authenticate(user)
        extra = {'HTTP_X_PROPERTY_ID': str(home.pk)} if who == 'SUPERUSER' else {}
        resp = _call(client, method, url, **extra)
        if resp.status_code >= 500:
            problems.append(f'{who}: {resp.status_code}')
            continue
        P.forget(user)
        expected, _code = P.check_policy(user, policy)
        allowed = resp.status_code not in (401, 403)
        if allowed != expected:
            body = getattr(resp, 'data', None)
            problems.append(f'{who}: got {resp.status_code}, rule says {"allow" if expected else "refuse"} '
                            f'({policy!r}) {str(body)[:160]}')
        elif not allowed and resp.status_code == 403 and isinstance(getattr(resp, 'data', None), dict):
            # refusals by the engine carry the machine-readable body
            if 'code' in resp.data and resp.data['code'] != 'permission_denied':
                problems.append(f'{who}: 403 body {resp.data}')

    # signed out: 401 unless public
    resp = _call(APIClient(), method, url)
    if resp.status_code >= 500:
        problems.append(f'anonymous: {resp.status_code}')
    elif policy != '@public' and resp.status_code != 401:
        problems.append(f'anonymous: got {resp.status_code}, expected 401')

    # system admin without X-Property-Id: never a 500
    client = APIClient()
    client.force_authenticate(users['SUPERUSER'])
    resp = _call(client, method, url)
    if resp.status_code >= 500:
        problems.append(f'SUPERUSER (no property header): {resp.status_code}')

    assert not problems, f'{route} {method}:\n' + '\n'.join(problems)
