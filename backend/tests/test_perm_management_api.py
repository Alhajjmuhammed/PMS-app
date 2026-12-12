"""
/api/v1/permissions/ and permissions in action: custom roles / role sets really open and
close endpoints, module switches close them for the owner too, reading never writes,
delegates stay within their own permissions, every change is audited.
"""
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import ActivityLog, CustomRole, RolePermissionSet, User
from apps.properties.models import Property


@pytest.fixture
def hotel(db):
    return Property.objects.create(name='Mgmt Hotel', code='MGT1')


@pytest.fixture
def other(db):
    return Property.objects.create(name='Mgmt Other', code='MGT2')


def mk(prop, email, role, **extra):
    return User.objects.create_user(email=email, password='x-pass-123', first_name='A', last_name='B',
                                    role=role, assigned_property=prop, **extra)


def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def counts():
    return (RolePermissionSet.objects.count(), CustomRole.objects.count(), ActivityLog.objects.count())


# ── permissions open and close endpoints ──────────────────────────────────────

def test_custom_role_grants_and_removing_blocks(hotel):
    owner = client(mk(hotel, 'own@m.test', 'ADMIN'))
    hk = mk(hotel, 'hk@m.test', 'HOUSEKEEPING')
    c = client(hk)
    assert c.get('/api/v1/reservations/').status_code == 403
    resp = owner.post('/api/v1/permissions/custom-roles/', {
        'name': 'HK + bookings', 'base_role': 'HOUSEKEEPING',
        'permissions': ['housekeeping.work', 'reservations.view']}, format='json')
    assert resp.status_code == 201, resp.data
    cr_id = resp.data['id']
    assert set(resp.data['permissions']) >= {'housekeeping.view', 'reservations.view'}
    resp = owner.post(f'/api/v1/permissions/users/{hk.pk}/custom-role/', {'custom_role': cr_id}, format='json')
    assert resp.status_code == 200, resp.data
    hk = User.objects.get(pk=hk.pk)
    c = client(hk)
    assert c.get('/api/v1/reservations/').status_code == 200
    assert 'reservations.view' in c.get('/api/v1/auth/me/').data['permissions']
    # take it away again
    resp = owner.put(f'/api/v1/permissions/custom-roles/{cr_id}/', {'permissions': ['housekeeping.work']},
                     format='json')
    assert resp.status_code == 200
    c = client(User.objects.get(pk=hk.pk))
    assert c.get('/api/v1/reservations/').status_code == 403
    assert c.get('/api/v1/housekeeping/tasks/').status_code == 200


def test_role_set_removes_a_default_ability_and_reset_restores(hotel):
    owner = client(mk(hotel, 'own@m.test', 'ADMIN'))
    fd = mk(hotel, 'fd@m.test', 'FRONT_DESK')
    assert client(fd).get('/api/v1/guests/').status_code == 200
    base = owner.get('/api/v1/permissions/roles/FRONT_DESK/').data
    assert base['is_default'] is True
    keep = [c for c in base['permissions'] if not c.startswith('guests.')]
    resp = owner.put('/api/v1/permissions/roles/FRONT_DESK/', {'permissions': keep}, format='json')
    assert resp.status_code == 200 and resp.data['is_default'] is False
    assert client(User.objects.get(pk=fd.pk)).get('/api/v1/guests/').status_code == 403
    assert owner.delete('/api/v1/permissions/roles/FRONT_DESK/').status_code == 200
    assert client(User.objects.get(pk=fd.pk)).get('/api/v1/guests/').status_code == 200
    events = ActivityLog.objects.filter(action='PERMISSIONS', property=hotel)
    assert events.count() == 2
    assert 'guests.view' in events.order_by('timestamp').first().extra['removed']


def test_role_set_can_add_an_ability_the_role_lacks(hotel):
    owner = client(mk(hotel, 'own@m.test', 'ADMIN'))
    pos = mk(hotel, 'pos@m.test', 'POS_STAFF')
    assert client(pos).get('/api/v1/rooms/').status_code == 403
    cur = owner.get('/api/v1/permissions/roles/POS_STAFF/').data['permissions']
    owner.put('/api/v1/permissions/roles/POS_STAFF/', {'permissions': cur + ['rooms.view']}, format='json')
    assert client(User.objects.get(pk=pos.pk)).get('/api/v1/rooms/').status_code == 200


def test_module_switch_blocks_the_owner_too(hotel):
    owner = mk(hotel, 'own@m.test', 'ADMIN')
    assert client(owner).get('/api/v1/pos/outlets/').status_code == 200
    root = User.objects.create_superuser(email='root@m.test', password='x-pass-123')
    # only the system admin switches modules
    resp = client(owner).put('/api/v1/permissions/modules/', {'disabled_modules': ['pos']}, format='json')
    assert resp.status_code == 403
    resp = client(root).put(f'/api/v1/permissions/modules/?property={hotel.pk}',
                            {'disabled_modules': ['pos']}, format='json')
    assert resp.status_code == 200, resp.data
    owner = User.objects.get(pk=owner.pk)
    resp = client(owner).get('/api/v1/pos/outlets/')
    assert resp.status_code == 403
    assert 'switched off' in resp.data['detail']
    me = client(owner).get('/api/v1/auth/me/').data
    assert 'pos' not in me['modules'] and not any(p.startswith('pos.') for p in me['permissions'])
    assert me['is_property_admin'] is True
    # core modules cannot be switched off
    resp = client(root).put(f'/api/v1/permissions/modules/?property={hotel.pk}',
                            {'disabled_modules': ['users']}, format='json')
    assert resp.status_code == 400
    assert ActivityLog.objects.filter(action='PERMISSIONS', property=hotel,
                                      description__startswith='Modules changed').count() == 1


# ── reading never writes ──────────────────────────────────────────────────────

def test_get_endpoints_never_write(hotel):
    owner = mk(hotel, 'own@m.test', 'ADMIN')
    fd = mk(hotel, 'fd@m.test', 'FRONT_DESK')
    cr = CustomRole.objects.create(property=hotel, name='X', base_role='FRONT_DESK', permissions=['rooms.view'])
    c = client(owner)
    before = counts()
    for url in ('/api/v1/permissions/catalogue/', '/api/v1/permissions/me/', '/api/v1/permissions/roles/',
                '/api/v1/permissions/roles/MANAGER/', '/api/v1/permissions/custom-roles/',
                f'/api/v1/permissions/custom-roles/{cr.pk}/', f'/api/v1/permissions/users/{fd.pk}/preview/',
                f'/api/v1/permissions/users/{fd.pk}/preview/?role=ACCOUNTANT&custom_role=none',
                '/api/v1/permissions/modules/', '/api/v1/auth/me/', '/api/v1/properties/settings/'):
        resp = c.get(url)
        assert resp.status_code == 200, (url, resp.status_code)
    assert counts() == before
    from apps.properties.models import SystemSetting
    assert not SystemSetting.objects.exists()


def test_catalogue_shape(hotel):
    data = client(mk(hotel, 'fd@m.test', 'FRONT_DESK')).get('/api/v1/permissions/catalogue/').data
    codes = {p['code'] for p in data['permissions']}
    assert 'rooms.view' in codes and data['implies']['rooms.delete'] == ['rooms.edit']
    assert {r['code'] for r in data['roles']} == {'MANAGER', 'FRONT_DESK', 'HOUSEKEEPING', 'MAINTENANCE',
                                                  'ACCOUNTANT', 'POS_STAFF'}


def test_preview_does_not_change_the_user(hotel):
    owner = client(mk(hotel, 'own@m.test', 'ADMIN'))
    fd = mk(hotel, 'fd@m.test', 'FRONT_DESK')
    resp = owner.get(f'/api/v1/permissions/users/{fd.pk}/preview/?role=ACCOUNTANT')
    assert 'billing.charge' in resp.data['permissions']
    fd.refresh_from_db()
    assert fd.role == 'FRONT_DESK'


# ── who may manage ────────────────────────────────────────────────────────────

def test_staff_cannot_use_management_endpoints(hotel):
    c = client(mk(hotel, 'fd@m.test', 'FRONT_DESK'))
    assert c.get('/api/v1/permissions/roles/').status_code == 403
    assert c.post('/api/v1/permissions/custom-roles/', {'name': 'x', 'base_role': 'FRONT_DESK',
                                                        'permissions': []}, format='json').status_code == 403
    assert c.put('/api/v1/permissions/roles/FRONT_DESK/', {'permissions': []}, format='json').status_code == 403


def test_manager_has_no_roles_manage_by_default(hotel):
    c = client(mk(hotel, 'mgr@m.test', 'MANAGER'))
    # users.manage may read the role sets and custom roles (Dec 2026), not change them
    assert c.get('/api/v1/permissions/roles/').status_code == 200
    assert c.get('/api/v1/permissions/roles/FRONT_DESK/').status_code == 403
    assert c.put('/api/v1/permissions/roles/FRONT_DESK/', {'permissions': []}, format='json').status_code == 403
    assert c.get('/api/v1/permissions/custom-roles/').status_code == 200


def test_delegate_ceiling_on_role_sets_and_custom_roles(hotel):
    owner = client(mk(hotel, 'own@m.test', 'ADMIN'))
    # the owner lets managers manage roles
    mgr_perms = owner.get('/api/v1/permissions/roles/MANAGER/').data['permissions']
    resp = owner.put('/api/v1/permissions/roles/MANAGER/', {'permissions': mgr_perms + ['roles.manage']},
                     format='json')
    assert resp.status_code == 200
    # ... and takes pos.void away from managers
    resp = owner.put('/api/v1/permissions/roles/MANAGER/',
                     {'permissions': [p for p in mgr_perms + ['roles.manage'] if p != 'pos.void']}, format='json')
    assert resp.status_code == 200
    mgr = mk(hotel, 'mgr@m.test', 'MANAGER')
    c = client(mgr)
    assert c.get('/api/v1/permissions/roles/').status_code == 200
    # cannot change his own role
    assert c.put('/api/v1/permissions/roles/MANAGER/', {'permissions': mgr_perms}, format='json').status_code == 403
    # cannot give what he lacks
    pos = c.get('/api/v1/permissions/roles/POS_STAFF/').data['permissions']
    resp = c.put('/api/v1/permissions/roles/POS_STAFF/', {'permissions': pos + ['pos.void']}, format='json')
    assert resp.status_code == 403 and resp.data['permission'] == 'pos.void'
    # cannot hand out the power to manage people
    resp = c.put('/api/v1/permissions/roles/POS_STAFF/', {'permissions': pos + ['users.manage']}, format='json')
    assert resp.status_code == 403
    # can give what he has
    resp = c.put('/api/v1/permissions/roles/POS_STAFF/', {'permissions': pos + ['rooms.view']}, format='json')
    assert resp.status_code == 200
    # custom roles: same ceiling
    resp = c.post('/api/v1/permissions/custom-roles/', {'name': 'Voider', 'base_role': 'POS_STAFF',
                                                        'permissions': ['pos.void']}, format='json')
    assert resp.status_code == 403
    resp = c.post('/api/v1/permissions/custom-roles/', {'name': 'Bar', 'base_role': 'POS_STAFF',
                                                        'permissions': ['pos.order']}, format='json')
    assert resp.status_code == 201
    # the owner's custom role with a permission the manager lacks: he cannot edit it away
    big = owner.post('/api/v1/permissions/custom-roles/', {'name': 'Big', 'base_role': 'POS_STAFF',
                                                           'permissions': ['pos.void']}, format='json').data
    resp = c.put(f"/api/v1/permissions/custom-roles/{big['id']}/", {'permissions': ['pos.view']}, format='json')
    assert resp.status_code == 200
    assert 'pos.void' in resp.data['permissions']   # kept: not his to take away
    # nor give it to someone
    pos_user = mk(hotel, 'pos@m.test', 'POS_STAFF')
    resp = c.post(f'/api/v1/permissions/users/{pos_user.pk}/custom-role/', {'custom_role': big['id']},
                  format='json')
    assert resp.status_code == 403
    assert User.objects.get(pk=pos_user.pk).custom_role_id is None


def test_cannot_assign_own_custom_role(hotel):
    owner = mk(hotel, 'own@m.test', 'ADMIN')
    cr = CustomRole.objects.create(property=hotel, name='X', base_role='FRONT_DESK', permissions=['rooms.view'])
    resp = client(owner).post(f'/api/v1/permissions/users/{owner.pk}/custom-role/', {'custom_role': cr.pk},
                              format='json')
    assert resp.status_code == 403


def test_cross_property_management_is_not_found(hotel, other):
    owner = client(mk(hotel, 'own@m.test', 'ADMIN'))
    foreign_cr = CustomRole.objects.create(property=other, name='F', base_role='FRONT_DESK', permissions=[])
    foreign_user = mk(other, 'fd@other.test', 'FRONT_DESK')
    assert owner.get(f'/api/v1/permissions/custom-roles/{foreign_cr.pk}/').status_code == 404
    assert owner.delete(f'/api/v1/permissions/custom-roles/{foreign_cr.pk}/').status_code == 404
    assert owner.post(f'/api/v1/permissions/users/{foreign_user.pk}/custom-role/', {'custom_role': None},
                      format='json').status_code == 404
    local = mk(hotel, 'fd@m.test', 'FRONT_DESK')
    assert owner.post(f'/api/v1/permissions/users/{local.pk}/custom-role/', {'custom_role': foreign_cr.pk},
                      format='json').status_code == 404


def test_bad_input_is_400(hotel):
    owner = client(mk(hotel, 'own@m.test', 'ADMIN'))
    assert owner.put('/api/v1/permissions/roles/FRONT_DESK/', {'permissions': ['nope.nope']},
                     format='json').status_code == 400
    assert owner.put('/api/v1/permissions/roles/ADMIN/', {'permissions': []}, format='json').status_code == 404
    assert owner.post('/api/v1/permissions/custom-roles/', {'name': 'X', 'base_role': 'ADMIN',
                                                            'permissions': []}, format='json').status_code == 400
    owner.post('/api/v1/permissions/custom-roles/', {'name': 'Dup', 'base_role': 'FRONT_DESK',
                                                     'permissions': []}, format='json')
    assert owner.post('/api/v1/permissions/custom-roles/', {'name': 'dup', 'base_role': 'FRONT_DESK',
                                                            'permissions': []}, format='json').status_code == 400


def test_deleting_custom_role_sends_holders_back_to_their_role(hotel):
    owner = client(mk(hotel, 'own@m.test', 'ADMIN'))
    cr = CustomRole.objects.create(property=hotel, name='R', base_role='FRONT_DESK', permissions=['rooms.view'])
    fd = mk(hotel, 'fd@m.test', 'FRONT_DESK', custom_role=cr)
    assert client(fd).get('/api/v1/reservations/').status_code == 403
    assert owner.delete(f'/api/v1/permissions/custom-roles/{cr.pk}/').status_code == 204
    assert client(User.objects.get(pk=fd.pk)).get('/api/v1/reservations/').status_code == 200
    assert ActivityLog.objects.filter(description__contains='deleted', model_name='CustomRole').exists()


def test_system_admin_needs_a_property_choice(hotel):
    root = client(User.objects.create_superuser(email='root@m.test', password='x-pass-123'))
    assert root.get('/api/v1/permissions/roles/').status_code == 400
    assert root.get('/api/v1/permissions/roles/', HTTP_X_PROPERTY_ID=str(hotel.pk)).status_code == 200
    assert root.get(f'/api/v1/permissions/roles/?property={hotel.pk}').status_code == 200
