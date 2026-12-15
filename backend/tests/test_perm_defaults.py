"""
Built-in role defaults, table-driven:

1. role x permission: the defaults equal the intended matrix (DEFAULTS_MATRIX below);
2. endpoint x role: with the defaults, every built-in role reaches exactly the API
   endpoints it reached before the permissions rework (tests/data/
   perm_route_access_before.json, made from the old role classes), except the
   changes made on purpose (INTENDED_CHANGES);
3. every routed endpoint has a permission rule (nothing is open by accident).
"""
import json
from pathlib import Path

import pytest
from django.urls import URLResolver, get_resolver

from api import perms as P
from api.permission_registry import ALL_CODES, ROLE_DEFAULTS
from apps.accounts.models import User
from apps.properties.models import Property

ROLES = ['SUPERUSER', 'ADMIN', 'MANAGER', 'FRONT_DESK', 'HOUSEKEEPING', 'MAINTENANCE', 'ACCOUNTANT', 'POS_STAFF',
         'GUEST']
LETTER = dict(zip(ROLES, 'SAMFHTCPG'))

# Who has which permission by default: S superuser, A owner (ADMIN), M manager,
# F front desk, H housekeeping, T maintenance (technician), C accountant, P POS staff.
DEFAULTS_MATRIX = {
    'property.view': 'SAM', 'property.settings': 'SAM',
    'users.view': 'SAM', 'users.manage': 'SAM', 'roles.manage': 'SA', 'audit.view': 'SAM',
    'rooms.view': 'SAMFHT', 'rooms.edit': 'SAM', 'rooms.delete': 'SAM', 'rooms.status': 'SAMH',
    'rooms.blocks': 'SAM',
    'reservations.view': 'SAMFC', 'reservations.create': 'SAMF', 'reservations.edit': 'SAMF',
    'reservations.cancel': 'SAMF', 'reservations.reinstate': 'SAM',
    'guests.view': 'SAMFC', 'guests.documents': 'SAMF', 'guests.edit': 'SAMF', 'guests.delete': 'SAMF',
    'guests.companies': 'SAM',
    'loyalty.view': 'SAMF', 'loyalty.redeem': 'SAMF', 'loyalty.adjust': 'SAM', 'loyalty.manage': 'SAM',
    'frontdesk.view': 'SAMF', 'frontdesk.checkin': 'SAMF', 'frontdesk.checkout': 'SAMF',
    # letting a guest leave with an unpaid bill, voids, refunds and discounts: managers and above
    'frontdesk.checkout_unpaid': 'SAM', 'billing.void': 'SAM', 'billing.refund': 'SAM', 'billing.discount': 'SAM',
    'frontdesk.room_move': 'SAMF', 'frontdesk.convert': 'SAM', 'frontdesk.messages': 'SAMF',
    'housekeeping.view': 'SAMH', 'housekeeping.work': 'SAMH', 'housekeeping.tasks': 'SAMH',
    'housekeeping.inspect': 'SAMH', 'housekeeping.stock': 'SAMH', 'housekeeping.inventory': 'SAM',
    'housekeeping.supervise': 'SAM', 'housekeeping.manage': 'SAM',
    'maintenance.view': 'SAMT', 'maintenance.report': 'SAMFT', 'maintenance.work': 'SAMT',
    'maintenance.supervise': 'SAM', 'maintenance.assign': 'SAM', 'maintenance.manage': 'SAM',
    'billing.view': 'SAMFC', 'billing.edit': 'SAMC', 'billing.charge': 'SAMC', 'billing.payment': 'SAMC',
    'billing.close': 'SAMFC', 'billing.fiscal_correct': 'SAM',
    'cashier.shift': 'SAMCP', 'cashier.reconcile': 'SAMC', 'cashier.close_others': 'SA',
    # salaries: the owner, and the accountant who prepares them; managers only when the owner says so
    'payroll.own': 'SAC', 'payroll.view': 'SAC', 'payroll.employees': 'SAC', 'payroll.run': 'SAC',
    'payroll.pay': 'SAC', 'payroll.approve': 'SA', 'payroll.rates': 'SA',
    'pos.view': 'SAMFP', 'pos.order': 'SAMP', 'pos.discount': 'SAM', 'pos.void': 'SAM', 'pos.menu': 'SAM',
    'rates.view': 'SAMF', 'rates.manage': 'SAM',
    'channels.updates': 'SAMF', 'channels.view': 'SAM', 'channels.manage': 'SAM',
    'reports.view': 'SAMC', 'reports.financial': 'SAMC', 'reports.export': 'SAMC',
    'night_audit.view': 'SAMC', 'night_audit.run': 'SAM', 'night_audit.rollback': 'SAM',
    'night_audit.force': 'SA',
    'notifications.templates': 'SAM', 'notifications.logs': 'SAM', 'notifications.send': 'SAM',
}

# Endpoint access that changed on purpose: 'route METHOD' -> who reaches it now.
INTENDED_CHANGES = {
    # Django groups / permissions are global: system admin only (unused by the apps)
    'auth/permissions/ GET': 'S',
    'auth/roles/ GET': 'S', 'auth/roles/ POST': 'S',
    'auth/roles/<int:pk>/ GET': 'S', 'auth/roles/<int:pk>/ PATCH': 'S', 'auth/roles/<int:pk>/ DELETE': 'S',
    # property create / delete: system admin only
    'properties/ POST': 'S', 'properties/<int:pk>/ DELETE': 'S',
    # global master data (no property): system admin only
    'rooms/amenities/ POST': 'S', 'rooms/amenities/<int:pk>/ PUT': 'S', 'rooms/amenities/<int:pk>/ PATCH': 'S',
    'rooms/amenities/<int:pk>/ DELETE': 'S',
    'billing/charge-codes/ POST': 'S', 'billing/charge-codes/<int:pk>/ PUT': 'S',
    'billing/charge-codes/<int:pk>/ PATCH': 'S', 'billing/charge-codes/<int:pk>/ DELETE': 'S',
    'channels/channels/ POST': 'S', 'channels/available/ POST': 'S',
    # SPEC: front desk no longer edits rooms / room types / room images / type amenities
    'rooms/<int:pk>/ PUT': 'SAM', 'rooms/<int:pk>/ PATCH': 'SAM',
    'rooms/types/ POST': 'SAM', 'rooms/type-amenities/ POST': 'SAM', 'rooms/images/ POST': 'SAM',
    # status log entries are written by status changes (rooms.status), not typed in by front desk
    'rooms/status-logs/ POST': 'SAMH',
    # SPEC: loyalty points are given by managers (loyalty.adjust); front desk keeps redeem
    'guests/loyalty/transactions/ POST': 'SAM', 'guests/<int:guest_id>/loyalty/earn/ POST': 'SAM',
    # SPEC: maintenance staff do not delete requests
    'maintenance/requests/<int:pk>/ DELETE': 'SAM',
    # SPEC "no POS menu create": menu categories need pos.menu (managers)
    'pos/outlets/<int:outlet_id>/categories/ POST': 'SAM', 'pos/categories/ POST': 'SAM',
    # one permission for both room-move endpoints (front desk could already move rooms)
    'frontdesk/room-moves/ GET': 'SAMF', 'frontdesk/room-moves/ POST': 'SAMF',
    'frontdesk/room-moves/<int:pk>/ GET': 'SAMF', 'frontdesk/room-moves/<int:pk>/ PUT': 'SAMF',
    'frontdesk/room-moves/<int:pk>/ PATCH': 'SAMF',
    # one permission for both "create request" endpoints (front desk could already report)
    'maintenance/requests/create/ POST': 'SAMFT',
    # SPEC additions: accountant reports, night audit view, guest / reservation lookup
    'reports/daily-stats/ GET': 'SAMC', 'reports/daily-stats/<int:pk>/ GET': 'SAMC',
    'reports/monthly-stats/ GET': 'SAMC', 'reports/monthly-stats/<int:pk>/ GET': 'SAMC',
    'reports/summary/ GET': 'SAMC', 'reports/guests/ GET': 'SAMC', 'reports/dashboard/ GET': 'SAMC',
    'reports/advanced-analytics/ GET': 'SAMC', 'reports/occupancy/ GET': 'SAMC', 'reports/daily/ GET': 'SAMC',
    'reports/revenue/ GET': 'SAMC', 'reports/revenue-forecast/ GET': 'SAMC',
    'reports/night-audits/ GET': 'SAMC', 'reports/night-audits/<int:pk>/ GET': 'SAMC',
    'reports/night-audit/ GET': 'SAMC',
    'reservations/ GET': 'SAMFC', 'reservations/<int:pk>/ GET': 'SAMFC', 'reservations/arrivals/ GET': 'SAMFC',
    'reservations/departures/ GET': 'SAMFC', 'reservations/check-availability/ POST': 'SAMFC',
    'reservations/availability-calendar/ GET': 'SAMFC', 'reservations/calculate-price/ POST': 'SAMFC',
    'reservations/compare-rates/ POST': 'SAMFC', 'reservations/groups/ GET': 'SAMFC',
    'reservations/groups/<int:pk>/ GET': 'SAMFC', 'properties/taxes/active/ GET': 'SAMFC',
    'guests/ GET': 'SAMFC', 'guests/<int:pk>/ GET': 'SAMFC', 'guests/search/ GET': 'SAMFC',
    'guests/preferences/ GET': 'SAMFC', 'guests/preferences/<int:pk>/ GET': 'SAMFC',
    'guests/<int:guest_id>/preferences/ GET': 'SAMFC', 'guests/companies/ GET': 'SAMFC',
    'guests/companies/active/ GET': 'SAMFC',
    # read-only harmonised: whoever sees a list may open its items (one "view" per module)
    'guests/companies/<int:pk>/ GET': 'SAMFC',
    'maintenance/assets/<int:pk>/ GET': 'SAMT',
    'billing/folios/<int:pk>/charges/ GET': 'SAMFC', 'billing/folios/<int:pk>/export/ GET': 'SAMFC',
    'billing/charge-codes/ GET': 'SAMFC', 'billing/charge-codes/<int:pk>/ GET': 'SAMFC',
    'billing/invoices/ GET': 'SAMFC', 'billing/invoices/<int:pk>/ GET': 'SAMFC', 'billing/payments/ GET': 'SAMFC',
    'billing/payments/<int:pk>/ GET': 'SAMFC', 'billing/folio-charges/ GET': 'SAMFC',
    'pos/categories/<int:pk>/ GET': 'SAMFP', 'pos/menu-items/<int:pk>/ GET': 'SAMFP',
    'pos/menu-items/category/<int:category_id>/ GET': 'SAMFP', 'pos/menu-items/available/ GET': 'SAMFP',
    'pos/orders/open/ GET': 'SAMFP', 'pos/orders/<int:order_id>/items/ GET': 'SAMFP',
    'pos/dashboard/ GET': 'SAMFP', 'pos/outlets/<int:pk>/ GET': 'SAMFP', 'pos/outlets/<int:pk>/menu/ GET': 'SAMFP',
    # rooms.view for housekeeping and maintenance (they already listed rooms; the
    # apps open room details), read-only
    'properties/floors/ GET': 'SAMFHT', 'rooms/<int:pk>/ GET': 'SAMFHT', 'rooms/<int:room_id>/images/ GET': 'SAMFHT',
    'rooms/<int:room_id>/images/<int:image_id>/ GET': 'SAMFHT', 'rooms/types/ GET': 'SAMFHT',
    'rooms/types/<int:pk>/ GET': 'SAMFHT', 'rooms/types/active/ GET': 'SAMFHT', 'rooms/amenities/ GET': 'SAMFHT',
    'rooms/amenities/<int:pk>/ GET': 'SAMFHT', 'rooms/amenities/active/ GET': 'SAMFHT',
    'rooms/type-amenities/ GET': 'SAMFHT', 'rooms/type-amenities/<int:pk>/ GET': 'SAMFHT',
    'rooms/type-amenities/room-type/<int:room_type_id>/ GET': 'SAMFHT', 'rooms/images/ GET': 'SAMFHT',
    'rooms/images/<int:pk>/ GET': 'SAMFHT', 'rooms/images/room/<int:room_id>/ GET': 'SAMFHT',
    'rooms/status-logs/ GET': 'SAMFHT', 'rooms/status-logs/<int:pk>/ GET': 'SAMFHT',
    'rooms/status-logs/room/<int:room_id>/ GET': 'SAMFHT', 'rooms/config-stats/ GET': 'SAMFHT',
    'rooms/blocks/ GET': 'SAMFHT', 'rooms/blocks/<int:pk>/ GET': 'SAMFHT', 'rooms/blocks/by-date/ GET': 'SAMFHT',
    'rooms/blocks/active/ GET': 'SAMFHT', 'rooms/blocks/stats/ GET': 'SAMFHT', 'rooms/availability/ GET': 'SAMFHT',
    'rooms/available/ GET': 'SAMFHT',
}


def _walk(resolver, prefix=''):
    for p in resolver.url_patterns:
        if isinstance(p, URLResolver):
            yield from _walk(p, prefix + str(p.pattern))
        else:
            yield prefix + str(p.pattern), p


def routed_views():
    """[(route below api/v1/, METHOD, view class)] - first URL pattern wins, like Django."""
    seen, out = set(), []
    for route, p in _walk(get_resolver()):
        if not route.startswith('api/v1/'):
            continue
        cls = p.callback.cls
        for m in cls.http_method_names:
            if m in ('options', 'head') or not hasattr(cls, m):
                continue
            key = (route[len('api/v1/'):], m.upper())
            if key not in seen:
                seen.add(key)
                out.append((key[0], key[1], cls))
    return out


def _probe_users():
    prop = Property(name='probe', disabled_modules=[])   # (payroll is off at first)
    users = {}
    for r in ROLES:
        u = User(email=f'{r.lower()}@probe.test', role='ADMIN' if r == 'SUPERUSER' else r,
                 is_superuser=(r == 'SUPERUSER'), is_active=True)
        u.assigned_property = prop
        users[r] = u
    return users


def current_access():
    users = _probe_users()
    now, missing = {}, []
    for route, method, cls in routed_views():
        policy = P.view_policy(cls(), method)
        if policy is P._MISSING:
            missing.append(f'{route} {method} ({cls.__module__}.{cls.__name__})')
            continue
        now[f'{route} {method}'] = ''.join(LETTER[r] for r in ROLES if P.check_policy(users[r], policy)[0])
    return now, missing


@pytest.mark.parametrize('code', sorted(ALL_CODES))
def test_defaults_matrix(code):
    users = _probe_users()
    have = ''.join(LETTER[r] for r in ROLES if P.has_perm(users[r], code))
    assert have == DEFAULTS_MATRIX[code], f'{code}: defaults give {have}, intended {DEFAULTS_MATRIX[code]}'


def test_matrix_covers_catalogue():
    assert set(DEFAULTS_MATRIX) == set(ALL_CODES)


def test_role_defaults_are_closed_under_implication():
    for role, codes in ROLE_DEFAULTS.items():
        assert P.expand(codes) == set(codes), f'{role} defaults miss implied codes: {P.expand(codes) - set(codes)}'


def test_every_endpoint_has_a_permission_rule():
    _now, missing = current_access()
    assert not missing, 'Endpoints without a permission rule (add them to api/endpoint_perms.py):\n' + \
        '\n'.join(missing)


def test_endpoint_access_equals_before_except_intended_changes():
    before = json.loads((Path(__file__).parent / 'data' / 'perm_route_access_before.json').read_text())
    now, _missing = current_access()
    unexpected = []
    for key, roles in sorted(now.items()):
        if key not in before:
            continue   # new endpoints (e.g. /permissions/) are tested elsewhere
        expected = INTENDED_CHANGES.get(key, before[key])
        if roles != expected:
            unexpected.append(f'{key}: now {roles}, expected {expected} (before {before[key]})')
    assert not unexpected, '\n'.join(unexpected)
    stale = [k for k in INTENDED_CHANGES if k not in now]
    assert not stale, stale


def test_every_view_uses_the_engine_or_is_an_explicit_opt_out():
    """A view's permission classes must ask the engine (HasPerm) unless its rule is AUTH / PUBLIC."""
    from api.endpoint_perms import AUTH, PUBLIC
    offenders = []
    for route, method, cls in routed_views():
        view = cls()
        policy = P.view_policy(view, method)
        if policy in (AUTH, PUBLIC):
            continue

        class _Req:
            pass
        req = _Req()
        req.method = method
        view.request = req
        try:
            classes = view.get_permissions()
        except Exception:
            classes = [k() for k in view.permission_classes]
        if not any(isinstance(c, P.HasPerm) for c in classes):
            offenders.append(f'{route} {method} {cls.__name__}: {[type(c).__name__ for c in classes]}')
    assert not offenders, '\n'.join(offenders)
