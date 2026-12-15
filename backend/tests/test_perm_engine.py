"""Permission engine (api/perms.py): who has what, caching, granting rules."""
import pytest

from api import perms as P
from api.permission_registry import (
    ALL_CODES, CONFIGURABLE_ROLE_CODES, IMPLIES, MODULES, PERMISSIONS, ROLE_DEFAULTS, SWITCHABLE_MODULES,
    module_of,
)
from apps.accounts.models import CustomRole, RolePermissionSet, User
from apps.properties.models import Property


@pytest.fixture
def hotel(db):
    return Property.objects.create(name='Engine Hotel', code='ENG1', disabled_modules=[])   # payroll on too


@pytest.fixture
def other(db):
    return Property.objects.create(name='Other Hotel', code='ENG2', disabled_modules=[])


def mk(prop, email, role, **extra):
    return User.objects.create_user(email=email, password='x-pass-123', first_name='A', last_name='B',
                                    role=role, assigned_property=prop, **extra)


def fresh(user):
    return User.objects.get(pk=user.pk)


# ── catalogue sanity ──────────────────────────────────────────────────────────

def test_catalogue_is_consistent():
    codes = [p[0] for p in PERMISSIONS]
    assert len(codes) == len(set(codes)), 'duplicate permission code'
    for code, label, description in PERMISSIONS:
        assert module_of(code) in MODULES, code
        assert label and description, code
    for code, implied in IMPLIES.items():
        assert code in ALL_CODES, code
        for c in implied:
            assert c in ALL_CODES, (code, c)
    for role, codes_ in ROLE_DEFAULTS.items():
        assert role in CONFIGURABLE_ROLE_CODES
        assert set(codes_) <= ALL_CODES, role


def test_implications_are_transitive():
    assert P.expand(['rooms.delete']) == {'rooms.delete', 'rooms.edit', 'rooms.view'}
    assert P.expand(['housekeeping.manage']) >= {'housekeeping.tasks', 'housekeeping.work', 'housekeeping.view',
                                                 'housekeeping.inventory', 'housekeeping.stock'}
    assert P.expand(['nonsense.code']) == set()


# ── who has what ──────────────────────────────────────────────────────────────

def test_superuser_has_everything_even_without_property(db):
    root = User.objects.create_superuser(email='root@e.test', password='x-pass-123')
    assert P.effective_permissions(root) == ALL_CODES


@pytest.mark.parametrize('role', ['ADMIN', 'MANAGER', 'FRONT_DESK', 'ACCOUNTANT'])
def test_no_property_means_no_permissions(db, role):
    assert P.effective_permissions(mk(None, f'{role}@e.test', role)) == frozenset()


def test_guest_and_inactive_have_nothing(hotel):
    assert P.effective_permissions(mk(hotel, 'g@e.test', 'GUEST')) == frozenset()
    assert P.effective_permissions(mk(hotel, 'off@e.test', 'MANAGER', is_active=False)) == frozenset()
    root = User.objects.create_superuser(email='root@e.test', password='x-pass-123')
    root.is_active = False
    assert P.effective_permissions(root) == frozenset()


def test_owner_has_everything_but_switched_off_modules(hotel):
    owner = mk(hotel, 'own@e.test', 'ADMIN')
    assert P.effective_permissions(owner) == ALL_CODES
    hotel.disabled_modules = ['pos', 'channels']
    hotel.save()
    owner = fresh(owner)
    have = P.effective_permissions(owner)
    assert not any(module_of(c) in ('pos', 'channels') for c in have)
    assert 'rooms.view' in have
    assert P.is_property_admin(owner)


def test_core_modules_cannot_be_switched_off(hotel):
    hotel.disabled_modules = ['users', 'roles', 'nonsense']
    hotel.save()
    assert P.disabled_modules(hotel) == []
    assert set(SWITCHABLE_MODULES).isdisjoint({'users', 'roles', 'property', 'audit'})


@pytest.mark.parametrize('role', CONFIGURABLE_ROLE_CODES)
def test_staff_get_role_defaults(hotel, role):
    u = mk(hotel, f'{role}@e.test', role)
    assert P.effective_permissions(u) == P.expand(ROLE_DEFAULTS[role])


def test_property_role_set_replaces_defaults(hotel, other):
    RolePermissionSet.objects.create(property=hotel, role_code='FRONT_DESK', permissions=['rooms.view'])
    here = mk(hotel, 'fd@e.test', 'FRONT_DESK')
    there = mk(other, 'fd2@e.test', 'FRONT_DESK')
    assert P.effective_permissions(here) == {'rooms.view'}
    assert 'reservations.view' in P.effective_permissions(there)


def test_custom_role_replaces_role_and_is_property_bound(hotel, other):
    cr = CustomRole.objects.create(property=hotel, name='Night', base_role='FRONT_DESK',
                                   permissions=['night_audit.run'])
    u = mk(hotel, 'n@e.test', 'HOUSEKEEPING', custom_role=cr)
    assert P.effective_permissions(u) == {'night_audit.run', 'night_audit.view'}
    # a custom role of another property is ignored (role defaults apply)
    foreign = mk(other, 'f@e.test', 'HOUSEKEEPING', custom_role=cr)
    assert P.effective_permissions(foreign) == P.expand(ROLE_DEFAULTS['HOUSEKEEPING'])


def test_owner_ignores_custom_role(hotel):
    cr = CustomRole.objects.create(property=hotel, name='Tiny', base_role='POS_STAFF', permissions=['pos.view'])
    owner = mk(hotel, 'own@e.test', 'ADMIN', custom_role=cr)
    assert P.effective_permissions(owner) == ALL_CODES


def test_module_switch_also_limits_custom_roles(hotel):
    cr = CustomRole.objects.create(property=hotel, name='Bar', base_role='POS_STAFF',
                                   permissions=['pos.order', 'rooms.view'])
    hotel.disabled_modules = ['pos']
    hotel.save()
    u = mk(hotel, 'b@e.test', 'POS_STAFF', custom_role=cr)
    assert P.effective_permissions(u) == {'rooms.view'}


# ── caching ───────────────────────────────────────────────────────────────────

def test_answer_is_cached_and_forgotten_on_change(hotel, django_assert_num_queries):
    u = mk(hotel, 'c@e.test', 'FRONT_DESK')
    u = User.objects.select_related('assigned_property').get(pk=u.pk)
    P.effective_permissions(u)
    with django_assert_num_queries(0):
        for _ in range(5):
            P.has_perm(u, 'reservations.view')
    RolePermissionSet.objects.create(property=hotel, role_code='FRONT_DESK', permissions=['rooms.view'])
    # the save bumped the generation: the same object re-reads
    assert not P.has_perm(u, 'reservations.view')
    assert P.has_perm(u, 'rooms.view')


def test_cache_follows_role_change_on_same_object(hotel):
    u = mk(hotel, 'r@e.test', 'POS_STAFF')
    assert not P.has_perm(u, 'reservations.view')
    u.role = 'FRONT_DESK'
    assert P.has_perm(u, 'reservations.view')


# ── granting rules ────────────────────────────────────────────────────────────

def test_may_grant(hotel, other):
    owner = mk(hotel, 'own@e.test', 'ADMIN')
    mgr = mk(hotel, 'mgr@e.test', 'MANAGER')
    fd = mk(hotel, 'fd@e.test', 'FRONT_DESK')
    assert P.may_grant(owner, ['roles.manage', 'pos.void'])
    assert P.may_grant(mgr, ['pos.void'])
    assert not P.may_grant(mgr, ['roles.manage'])
    assert P.may_grant(fd, ['reservations.edit'])
    assert not P.may_grant(fd, ['rooms.delete'])
    # nobody grants at another property but the system admin
    assert not P.may_grant(owner, ['rooms.view'], prop=other)
    root = User.objects.create_superuser(email='root@e.test', password='x-pass-123')
    assert P.may_grant(root, list(ALL_CODES), prop=other)
    # the owner cannot give switched-off modules
    hotel.disabled_modules = ['pos']
    hotel.save()
    assert not P.may_grant(fresh(owner), ['pos.view'])


def test_may_manage_user(hotel, other):
    root = User.objects.create_superuser(email='root@e.test', password='x-pass-123')
    owner = mk(hotel, 'own@e.test', 'ADMIN')
    owner2 = mk(hotel, 'own2@e.test', 'ADMIN')
    mgr = mk(hotel, 'mgr@e.test', 'MANAGER')
    mgr2 = mk(hotel, 'mgr2@e.test', 'MANAGER')
    fd = mk(hotel, 'fd@e.test', 'FRONT_DESK')
    acc = mk(hotel, 'acc@e.test', 'ACCOUNTANT')
    foreign = mk(other, 'fd@other.test', 'FRONT_DESK')

    assert P.may_manage_user(root, owner)
    assert not P.may_manage_user(owner, root)
    assert not P.may_manage_user(owner, owner)          # never yourself
    assert not P.may_manage_user(owner, owner2)         # ADMINs: system admin only
    assert P.may_manage_user(owner, mgr)
    assert not P.may_manage_user(owner, foreign)        # other property
    assert P.may_manage_user(mgr, fd)
    # the accountant sees salaries, the manager does not: with his account he would
    assert not P.may_manage_user(mgr, acc)
    hotel.disabled_modules = ['payroll']
    hotel.save()
    assert P.may_manage_user(*(User.objects.get(pk=u.pk) for u in (mgr, acc)))
    hotel.disabled_modules = []
    hotel.save()
    assert not P.may_manage_user(mgr, mgr2)             # peers who manage people
    assert not P.may_manage_user(mgr, owner)
    assert not P.may_manage_user(fd, acc)               # no users.manage

    # a delegate only manages people whose permissions are within his own
    cr = CustomRole.objects.create(property=hotel, name='Desk lead', base_role='FRONT_DESK',
                                   permissions=['users.manage', 'reservations.view'])
    lead = mk(hotel, 'lead@e.test', 'FRONT_DESK', custom_role=cr)
    assert not P.may_manage_user(lead, fd)              # fd has more than reservations.view
    weak = mk(hotel, 'weak@e.test', 'POS_STAFF', custom_role=CustomRole.objects.create(
        property=hotel, name='Viewer', base_role='POS_STAFF', permissions=['reservations.view']))
    assert P.may_manage_user(lead, weak)


def test_acting_property_never_saved(hotel, other):
    """A system admin's X-Property-Id selection lives in memory only."""
    root = User.objects.create_superuser(email='root@e.test', password='x-pass-123')
    root._real_assigned_property_id = None
    root.assigned_property = other
    root._acting_property_id = other.pk
    root.first_name = 'Changed'
    root.save()
    assert root.assigned_property_id == other.pk          # still acting in memory
    db_row = User.objects.get(pk=root.pk)
    assert db_row.assigned_property_id is None and db_row.first_name == 'Changed'


# ── DRF helpers ───────────────────────────────────────────────────────────────

def test_required_perms_and_perm_required_on_views(hotel):
    from rest_framework.response import Response
    from rest_framework.test import APIRequestFactory, force_authenticate
    from rest_framework.views import APIView

    class Declared(APIView):
        required_perms = {'GET': 'rooms.view', 'POST': 'rooms.edit'}

        def get(self, request):
            return Response({'ok': 1})

        def post(self, request):
            return Response({'ok': 2})

    class Decorated(APIView):
        @P.perm_required('billing.charge')
        def post(self, request):
            return Response({'ok': 3})

    class Undeclared(APIView):
        def get(self, request):
            return Response({'ok': 4})

    rf = APIRequestFactory()
    fd = mk(hotel, 'fd@e.test', 'FRONT_DESK')
    acc = mk(hotel, 'acc@e.test', 'ACCOUNTANT')

    def call(view, method, user):
        req = getattr(rf, method)('/x/')
        force_authenticate(req, user=user)
        return view.as_view()(req)

    assert call(Declared, 'get', fd).status_code == 200
    resp = call(Declared, 'post', fd)
    assert resp.status_code == 403 and resp.data['permission'] == 'rooms.edit'
    assert call(Decorated, 'post', acc).status_code == 200
    resp = call(Decorated, 'post', fd)
    assert resp.status_code == 403 and resp.data['permission'] == 'billing.charge'
    # no rule anywhere: refused (fail closed, default permission classes)
    resp = call(Undeclared, 'get', mk(hotel, 'own@e.test', 'ADMIN'))
    assert resp.status_code == 403 and resp.data['code'] == 'permission_denied'
