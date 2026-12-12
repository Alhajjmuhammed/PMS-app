"""
Review findings (Dec 2026) on the permission administration: delegates (managers with
users.manage / roles.manage), previews, staff profiles, malformed input. Each test was a
failing probe of a confirmed bug before the fix.
"""
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import ActivityLog, CustomRole, RolePermissionSet, StaffProfile, User
from apps.properties.models import Property


@pytest.fixture
def hotel(db):
    return Property.objects.create(name='Probe Hotel', code='PRB1')


@pytest.fixture
def other(db):
    return Property.objects.create(name='Probe Other', code='PRB2')


def mk(prop, email, role, **extra):
    return User.objects.create_user(email=email, password='x-pass-123', first_name='A', last_name='B',
                                    role=role, assigned_property=prop, **extra)


def client(user, **headers):
    c = APIClient(**headers)
    c.force_authenticate(user)
    return c


def root():
    return User.objects.create_superuser(email='root@prb.test', password='x-pass-123')


def fresh(u):
    return User.objects.get(pk=u.pk)


# ── 500s on malformed input ───────────────────────────────────────────────────

def test_assign_custom_role_non_numeric_id_is_not_500(hotel):
    owner = client(mk(hotel, 'own@prb.test', 'ADMIN'))
    fd = mk(hotel, 'fd@prb.test', 'FRONT_DESK')
    resp = owner.post(f'/api/v1/permissions/users/{fd.pk}/custom-role/', {'custom_role': 'abc'}, format='json')
    assert resp.status_code in (400, 404)


def test_preview_non_numeric_custom_role_is_not_500(hotel):
    owner = client(mk(hotel, 'own@prb.test', 'ADMIN'))
    fd = mk(hotel, 'fd@prb.test', 'FRONT_DESK')
    resp = owner.get(f'/api/v1/permissions/users/{fd.pk}/preview/?custom_role=abc')
    assert resp.status_code in (400, 404)


def test_role_set_unhashable_code_is_not_500(hotel):
    owner = client(mk(hotel, 'own@prb.test', 'ADMIN'))
    resp = owner.put('/api/v1/permissions/roles/FRONT_DESK/', {'permissions': [['rooms.view']]}, format='json')
    assert resp.status_code == 400


def test_custom_role_non_string_name_is_not_500(hotel):
    owner = client(mk(hotel, 'own@prb.test', 'ADMIN'))
    resp = owner.post('/api/v1/permissions/custom-roles/', {'name': 123, 'base_role': 'FRONT_DESK',
                                                            'permissions': []}, format='json')
    assert resp.status_code == 400


def test_custom_role_non_string_description_is_not_500(hotel):
    owner = client(mk(hotel, 'own@prb.test', 'ADMIN'))
    resp = owner.post('/api/v1/permissions/custom-roles/', {'name': 'D', 'description': 5,
                                                            'base_role': 'FRONT_DESK', 'permissions': []},
                      format='json')
    assert resp.status_code in (201, 400)


def test_custom_role_list_base_role_is_not_500(hotel):
    owner = client(mk(hotel, 'own@prb.test', 'ADMIN'))
    resp = owner.post('/api/v1/permissions/custom-roles/', {'name': 'L', 'base_role': ['FRONT_DESK'],
                                                            'permissions': []}, format='json')
    assert resp.status_code == 400


def test_modules_unhashable_entry_is_not_500(hotel):
    su = client(root(), HTTP_X_PROPERTY_ID=str(hotel.pk))
    resp = su.put('/api/v1/permissions/modules/', {'disabled_modules': [{'a': 1}]}, format='json')
    assert resp.status_code == 400


def test_superuser_out_of_range_property_header_is_400(hotel):
    su = client(root(), HTTP_X_PROPERTY_ID='99999999999999999999999')
    resp = su.get('/api/v1/auth/me/')
    assert resp.status_code == 400


def test_superuser_out_of_range_property_param_is_400(hotel):
    su = client(root())
    resp = su.get('/api/v1/permissions/roles/?property=99999999999999999999999')
    assert resp.status_code == 400


# ── delegates ─────────────────────────────────────────────────────────────────

def _delegate_with_roles_manage(hotel, owner):
    """A MANAGER whose role set got roles.manage from the owner, minus pos.void."""
    mgr_perms = owner.get('/api/v1/permissions/roles/MANAGER/').data['permissions']
    perms = [p for p in mgr_perms + ['roles.manage'] if p != 'pos.void']
    assert owner.put('/api/v1/permissions/roles/MANAGER/', {'permissions': perms}, format='json').status_code == 200
    return mk(hotel, 'mgr@prb.test', 'MANAGER')


def test_delegate_cannot_delete_custom_role_with_permissions_he_lacks(hotel):
    """reset_role_set refuses to take away what the delegate lacks; deleting a custom role must too."""
    owner = client(mk(hotel, 'own@prb.test', 'ADMIN'))
    mgr = _delegate_with_roles_manage(hotel, owner)
    big = CustomRole.objects.create(property=hotel, name='Voider', base_role='POS_STAFF',
                                    permissions=['pos.void'])
    holder = mk(hotel, 'pos@prb.test', 'POS_STAFF', custom_role=big)
    assert 'pos.void' in client(holder).get('/api/v1/auth/me/').data['permissions']
    resp = client(mgr).delete(f'/api/v1/permissions/custom-roles/{big.pk}/')
    assert resp.status_code == 403, 'delegate took pos.void (which he lacks) away from the holders'
    assert 'pos.void' in client(fresh(holder)).get('/api/v1/auth/me/').data['permissions']


def test_delegate_cannot_make_dormant_manager_via_role_change(hotel):
    """A delegate (users.manage) must not give the MANAGER role (which manages people) to anybody,
    even while a custom role masks it."""
    owner = mk(hotel, 'own@prb.test', 'ADMIN')
    mgr = mk(hotel, 'mgr@prb.test', 'MANAGER')
    cr = CustomRole.objects.create(property=hotel, name='Desk', base_role='FRONT_DESK',
                                   permissions=['rooms.view'])
    fd = mk(hotel, 'fd@prb.test', 'FRONT_DESK', custom_role=cr)
    resp = client(mgr).patch(f'/api/v1/auth/users/{fd.pk}/', {'role': 'MANAGER'}, format='json')
    assert resp.status_code == 403, 'delegate gave the MANAGER role (users.manage) behind a custom role'


def test_delegate_cannot_create_manager_account_behind_custom_role(hotel):
    mgr = mk(hotel, 'mgr@prb.test', 'MANAGER')
    cr = CustomRole.objects.create(property=hotel, name='Desk', base_role='FRONT_DESK',
                                   permissions=['rooms.view'])
    resp = client(mgr).post('/api/v1/auth/users/', {
        'email': 'new@prb.test', 'first_name': 'N', 'last_name': 'M', 'password': 'x-pass-1234',
        'role': 'MANAGER', 'custom_role': cr.pk}, format='json')
    assert resp.status_code == 403, 'delegate created a MANAGER-role account (users.manage once the custom role goes)'


def test_dormant_manager_becomes_full_manager_when_custom_role_deleted(hotel):
    """Consequence: after the delegate's change, deleting the harmless custom role gives users.manage."""
    owner = mk(hotel, 'own@prb.test', 'ADMIN')
    mgr = mk(hotel, 'mgr@prb.test', 'MANAGER')
    cr = CustomRole.objects.create(property=hotel, name='Desk', base_role='FRONT_DESK',
                                   permissions=['rooms.view'])
    fd = mk(hotel, 'fd@prb.test', 'FRONT_DESK', custom_role=cr)
    client(mgr).patch(f'/api/v1/auth/users/{fd.pk}/', {'role': 'MANAGER'}, format='json')
    client(owner).delete(f'/api/v1/permissions/custom-roles/{cr.pk}/')
    assert 'users.manage' not in client(fresh(fd)).get('/api/v1/auth/me/').data['permissions']


def test_delegate_cannot_preview_owner(hotel):
    """Delegates do not see owner accounts in the user list; the preview must not reveal them either."""
    owner = mk(hotel, 'own@prb.test', 'ADMIN')
    mgr = mk(hotel, 'mgr@prb.test', 'MANAGER')
    assert client(mgr).get(f'/api/v1/auth/users/{owner.pk}/').status_code == 404
    resp = client(mgr).get(f'/api/v1/permissions/users/{owner.pk}/preview/')
    assert resp.status_code in (403, 404)


def test_delegate_cannot_preview_system_admin(hotel):
    su = User.objects.create_superuser(email='root2@prb.test', password='x-pass-123')
    su.assigned_property = hotel
    su.save()
    mgr = mk(hotel, 'mgr@prb.test', 'MANAGER')
    resp = client(mgr).get(f'/api/v1/permissions/users/{su.pk}/preview/')
    assert resp.status_code in (403, 404)


def test_manager_cannot_edit_owner_staff_profile(hotel):
    owner = mk(hotel, 'own@prb.test', 'ADMIN')
    mgr = mk(hotel, 'mgr@prb.test', 'MANAGER')
    sp = StaffProfile.objects.get(user=owner)
    sp.job_title = 'Owner'
    sp.save()
    resp = client(mgr).patch(f'/api/v1/accounts/staff-profiles/{sp.pk}/', {'job_title': 'Fired', 'notes': 'x'},
                             format='json')
    assert resp.status_code in (403, 404), resp.status_code
    sp.refresh_from_db()
    assert sp.job_title == 'Owner'


def test_manager_cannot_attach_staff_profile_to_propertyless_superuser(hotel):
    mgr = mk(hotel, 'mgr@prb.test', 'MANAGER')
    su = root()
    StaffProfile.objects.filter(user=su).delete()
    resp = client(mgr).post('/api/v1/accounts/staff-profiles/', {'user': su.pk, 'employee_id': 'E-SU'}, format='json')
    assert resp.status_code in (400, 403, 404)


# ── system admin acting property ──────────────────────────────────────────────

def test_superuser_acting_profile_edit_keeps_real_property(hotel):
    su = root()
    c = client(su, HTTP_X_PROPERTY_ID=str(hotel.pk))
    assert c.patch('/api/v1/auth/me/', {'first_name': 'Root'}, format='json').status_code == 200
    assert fresh(su).assigned_property_id is None


def test_module_switch_applies_immediately(hotel):
    owner = mk(hotel, 'own@prb.test', 'ADMIN')
    su = client(root(), HTTP_X_PROPERTY_ID=str(hotel.pk))
    resp = su.put('/api/v1/permissions/modules/', {'disabled_modules': ['pos']}, format='json')
    assert resp.status_code == 200
    me = client(fresh(owner)).get('/api/v1/auth/me/').data
    assert not any(p.startswith('pos.') for p in me['permissions'])
    assert 'pos' not in me['modules']
    assert ActivityLog.objects.filter(action='PERMISSIONS', property=hotel).exists()


def test_system_admin_moving_user_clears_custom_role(hotel, other):
    """Moving an account with a custom role to another property drops the custom role
    (it belongs to the old property) instead of failing with "Custom role not found"."""
    cr = CustomRole.objects.create(property=hotel, name='Desk', base_role='FRONT_DESK',
                                   permissions=['rooms.view'])
    fd = mk(hotel, 'fd@prb.test', 'FRONT_DESK', custom_role=cr)
    resp = client(root()).patch(f'/api/v1/auth/users/{fd.pk}/', {'assigned_property': other.pk}, format='json')
    assert resp.status_code == 200, resp.data
    fd = fresh(fd)
    assert fd.assigned_property_id == other.pk and fd.custom_role_id is None
    assert ActivityLog.objects.filter(action='PERMISSIONS', description__contains='custom_role').exists()


def test_delegate_cannot_unassign_custom_role_hiding_a_manager_role(hotel):
    """Taking a custom role away gives the stored role back: checked against the delegate."""
    mgr = mk(hotel, 'mgr@prb.test', 'MANAGER')
    cr = CustomRole.objects.create(property=hotel, name='Desk', base_role='FRONT_DESK',
                                   permissions=['rooms.view'])
    dormant = mk(hotel, 'dm@prb.test', 'MANAGER', custom_role=cr)
    resp = client(mgr).post(f'/api/v1/permissions/users/{dormant.pk}/custom-role/', {'custom_role': None},
                            format='json')
    assert resp.status_code == 403
    assert fresh(dormant).custom_role_id == cr.pk


def test_users_manage_holder_may_read_role_sets(hotel):
    """The staff screens show the role sets to users.manage holders (read only)."""
    mgr = client(mk(hotel, 'mgr@prb.test', 'MANAGER'))   # users.manage, no roles.manage
    assert mgr.get('/api/v1/permissions/roles/').status_code == 200
    assert mgr.put('/api/v1/permissions/roles/FRONT_DESK/', {'permissions': ['rooms.view']},
                   format='json').status_code == 403
