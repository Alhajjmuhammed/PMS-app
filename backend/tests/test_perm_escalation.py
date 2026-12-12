"""
Escalation and tenancy cases through the API: nobody gives more than he has, nobody
changes his own role / permissions, ADMIN accounts belong to the system admin,
accounts without a property can do nothing, properties are the system admin's.
"""
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import ActivityLog, CustomRole, User
from apps.properties.models import Property
from apps.reservations.models import Reservation
from apps.rooms.models import Room, RoomType

from tests.test_perm_defaults import routed_views


@pytest.fixture
def hotel(db):
    return Property.objects.create(name='Esc Hotel', code='ESC1')


@pytest.fixture
def other(db):
    return Property.objects.create(name='Esc Other', code='ESC2')


def mk(prop, email, role, **extra):
    return User.objects.create_user(email=email, password='x-pass-123', first_name='A', last_name='B',
                                    role=role, assigned_property=prop, **extra)


def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def root():
    return User.objects.create_superuser(email='root@esc.test', password='x-pass-123')


# ── 403 body ──────────────────────────────────────────────────────────────────

def test_forbidden_body_names_the_permission(hotel):
    resp = client(mk(hotel, 'hk@esc.test', 'HOUSEKEEPING')).get('/api/v1/reservations/')
    assert resp.status_code == 403
    assert resp.data['code'] == 'permission_denied'
    assert resp.data['permission'] == 'reservations.view'
    assert 'View reservations' in resp.data['detail']


def test_anonymous_gets_401_not_403(db):
    assert APIClient().get('/api/v1/reservations/').status_code == 401


# ── fail closed ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize('role', ['ADMIN', 'MANAGER', 'FRONT_DESK', 'ACCOUNTANT'])
def test_account_without_property_reaches_nothing(db, role):
    from api.endpoint_perms import AUTH, PUBLIC
    from api.perms import view_policy
    c = client(mk(None, f'{role.lower()}@nowhere.test', role))
    checked = 0
    for route, method, cls in routed_views():
        if method != 'GET' or '<' in route or view_policy(cls(), 'GET') in (AUTH, PUBLIC):
            continue
        resp = c.get('/api/v1/' + route)
        assert resp.status_code == 403, f'{route}: {resp.status_code}'
        checked += 1
    assert checked > 100
    me = c.get('/api/v1/auth/me/').data
    assert me['permissions'] == [] and me['modules'] == []


def test_superuser_sees_all_and_can_pick_a_property(hotel, other):
    rt = RoomType.objects.create(hotel=other, name='Std', code='STD', max_occupancy=2, base_rate=10)
    Room.objects.create(hotel=other, room_type=rt, room_number='9', status='VC')
    c = client(root())
    assert c.get('/api/v1/rooms/').data['count'] == 1
    # with X-Property-Id the system admin works on that property only
    assert c.get('/api/v1/rooms/', HTTP_X_PROPERTY_ID=str(hotel.pk)).data['count'] == 0
    assert c.get('/api/v1/rooms/', HTTP_X_PROPERTY_ID=str(other.pk)).data['count'] == 1
    me = c.get('/api/v1/auth/me/', HTTP_X_PROPERTY_ID=str(other.pk)).data
    assert me['acting_property'] == {'id': other.pk, 'name': other.name}
    assert c.get('/api/v1/rooms/', HTTP_X_PROPERTY_ID='999999').status_code == 400
    # the selection is never saved into the account
    assert User.objects.get(email='root@esc.test').assigned_property_id is None


def test_property_header_is_ignored_for_staff(hotel, other):
    rt = RoomType.objects.create(hotel=other, name='Std', code='STD', max_occupancy=2, base_rate=10)
    Room.objects.create(hotel=other, room_type=rt, room_number='9', status='VC')
    c = client(mk(hotel, 'fd@esc.test', 'FRONT_DESK'))
    assert c.get('/api/v1/rooms/', HTTP_X_PROPERTY_ID=str(other.pk)).data['count'] == 0


# ── user management ───────────────────────────────────────────────────────────

def test_manager_cannot_create_manager_or_admin(hotel):
    c = client(mk(hotel, 'mgr@esc.test', 'MANAGER'))
    for role in ('ADMIN', 'MANAGER'):
        resp = c.post('/api/v1/auth/users/', {'email': f'{role}@new.test', 'password': 'x-pass-123',
                                              'role': role}, format='json')
        assert resp.status_code == 403, role
    resp = c.post('/api/v1/auth/users/', {'email': 'fd@new.test', 'password': 'x-pass-123',
                                          'role': 'FRONT_DESK'}, format='json')
    assert resp.status_code == 201
    assert User.objects.get(email='fd@new.test').assigned_property_id == hotel.pk


def test_only_system_admin_creates_owner_accounts(hotel):
    owner = mk(hotel, 'own@esc.test', 'ADMIN')
    resp = client(owner).post('/api/v1/auth/users/', {'email': 'own2@new.test', 'password': 'x-pass-123',
                                                      'role': 'ADMIN'}, format='json')
    assert resp.status_code == 403
    resp = client(root()).post('/api/v1/auth/users/', {'email': 'own2@new.test', 'password': 'x-pass-123',
                                                       'role': 'ADMIN', 'assigned_property': hotel.pk},
                               format='json')
    assert resp.status_code == 201


def test_no_propertyless_accounts(hotel):
    sa = client(root())
    resp = sa.post('/api/v1/auth/users/', {'email': 'lost@new.test', 'password': 'x-pass-123',
                                           'role': 'FRONT_DESK'}, format='json')
    assert resp.status_code == 400
    fd = mk(hotel, 'fd@esc.test', 'FRONT_DESK')
    resp = sa.patch(f'/api/v1/auth/users/{fd.pk}/', {'assigned_property': None}, format='json')
    assert resp.status_code == 400
    fd.refresh_from_db()
    assert fd.assigned_property_id == hotel.pk


def test_owner_cannot_move_staff_to_another_property(hotel, other):
    fd = mk(hotel, 'fd@esc.test', 'FRONT_DESK')
    resp = client(mk(hotel, 'own@esc.test', 'ADMIN')).patch(
        f'/api/v1/auth/users/{fd.pk}/', {'assigned_property': other.pk}, format='json')
    # the property field is read-only for staff on update (api/scoping.py): ignored
    assert resp.status_code in (200, 400, 403)
    fd.refresh_from_db()
    assert fd.assigned_property_id == hotel.pk


def test_nobody_changes_own_role_or_status(hotel):
    owner = mk(hotel, 'own@esc.test', 'ADMIN')
    mgr = mk(hotel, 'mgr@esc.test', 'MANAGER')
    cr = CustomRole.objects.create(property=hotel, name='Big', base_role='MANAGER', permissions=['users.manage'])
    for user, change in ((mgr, {'role': 'ADMIN'}), (mgr, {'custom_role': cr.pk}), (owner, {'is_active': False}),
                         (mgr, {'is_active': False})):
        resp = client(user).patch(f'/api/v1/auth/users/{user.pk}/', change, format='json')
        assert resp.status_code == 403, (user.email, change)
    # harmless self edits still work
    assert client(mgr).patch(f'/api/v1/auth/users/{mgr.pk}/', {'first_name': 'Me'},
                             format='json').status_code == 200
    mgr.refresh_from_db()
    assert mgr.role == 'MANAGER' and mgr.custom_role_id is None


def test_owner_cannot_touch_other_owner(hotel):
    owner = mk(hotel, 'own@esc.test', 'ADMIN')
    owner2 = mk(hotel, 'own2@esc.test', 'ADMIN')
    resp = client(owner).patch(f'/api/v1/auth/users/{owner2.pk}/', {'is_active': False}, format='json')
    assert resp.status_code == 403
    assert client(owner).delete(f'/api/v1/auth/users/{owner2.pk}/').status_code == 403
    owner2.refresh_from_db()
    assert owner2.is_active


def test_delegate_cannot_give_more_than_he_has(hotel):
    # a front-desk lead allowed to manage staff, but without billing.charge (he has the
    # FRONT_DESK defaults: the stored role of the accounts he creates is checked too)
    from api.permission_registry import ROLE_DEFAULTS
    cr = CustomRole.objects.create(property=hotel, name='Desk lead', base_role='FRONT_DESK',
                                   permissions=sorted(set(ROLE_DEFAULTS['FRONT_DESK'])
                                                      | {'users.manage', 'reservations.edit', 'guests.edit'}))
    lead = mk(hotel, 'lead@esc.test', 'FRONT_DESK', custom_role=cr)
    c = client(lead)
    # accountant defaults include billing.charge -> refused
    resp = c.post('/api/v1/auth/users/', {'email': 'acc@new.test', 'password': 'x-pass-123',
                                          'role': 'ACCOUNTANT'}, format='json')
    assert resp.status_code == 403
    assert not User.objects.filter(email='acc@new.test').exists()
    # a role within his permissions is fine
    weak = CustomRole.objects.create(property=hotel, name='Desk junior', base_role='FRONT_DESK',
                                     permissions=['reservations.view'])
    resp = c.post('/api/v1/auth/users/', {'email': 'jr@new.test', 'password': 'x-pass-123',
                                          'role': 'FRONT_DESK', 'custom_role': weak.pk}, format='json')
    assert resp.status_code == 201, resp.data
    jr = User.objects.get(email='jr@new.test')
    # ... but he cannot then promote that person
    resp = c.patch(f'/api/v1/auth/users/{jr.pk}/', {'custom_role': None, 'role': 'ACCOUNTANT'}, format='json')
    assert resp.status_code == 403
    jr.refresh_from_db()
    assert jr.custom_role_id == weak.pk and jr.role == 'FRONT_DESK'


def test_manager_cannot_edit_or_delete_stronger_accounts(hotel):
    mgr = mk(hotel, 'mgr@esc.test', 'MANAGER')
    mgr2 = mk(hotel, 'mgr2@esc.test', 'MANAGER')
    c = client(mgr)
    assert c.patch(f'/api/v1/auth/users/{mgr2.pk}/', {'password': 'hijack-123'}, format='json').status_code == 403
    assert c.delete(f'/api/v1/auth/users/{mgr2.pk}/').status_code == 403
    mgr2.refresh_from_db()
    assert mgr2.check_password('x-pass-123')


def test_user_changes_are_audited(hotel):
    owner = mk(hotel, 'own@esc.test', 'ADMIN')
    fd = mk(hotel, 'fd@esc.test', 'FRONT_DESK')
    c = client(owner)
    assert c.patch(f'/api/v1/auth/users/{fd.pk}/', {'role': 'ACCOUNTANT'}, format='json').status_code == 200
    log = ActivityLog.objects.filter(action='PERMISSIONS', object_id=str(fd.pk)).latest('timestamp')
    assert log.user == owner and log.property == hotel
    assert log.extra['changes']['role'] == ['FRONT_DESK', 'ACCOUNTANT']
    assert c.delete(f'/api/v1/auth/users/{fd.pk}/').status_code == 204
    assert ActivityLog.objects.filter(action='DELETE', model_name='User', property=hotel).exists()


def test_login_logout_password_audited(hotel):
    fd = mk(hotel, 'fd@esc.test', 'FRONT_DESK')
    c = APIClient()
    assert c.post('/api/v1/auth/login/', {'email': 'fd@esc.test', 'password': 'wrong-pass'},
                  format='json').status_code == 401
    resp = c.post('/api/v1/auth/login/', {'email': 'fd@esc.test', 'password': 'x-pass-123'}, format='json')
    assert resp.status_code == 200
    assert 'reservations.view' in resp.data['user']['permissions']
    c.credentials(HTTP_AUTHORIZATION='Token ' + resp.data['token'])
    assert c.post('/api/v1/auth/change-password/', {'old_password': 'x-pass-123',
                                                    'new_password': 'N3w-pass-word!',
                                                    'confirm_password': 'N3w-pass-word!'},
                  format='json').status_code == 200
    actions = set(ActivityLog.objects.filter(property=hotel).values_list('action', flat=True))
    assert {'LOGIN_FAILED', 'LOGIN', 'PASSWORD'} <= actions
    assert not ActivityLog.objects.filter(action='LOGIN_FAILED', user__isnull=False).exists()
    fd.refresh_from_db()
    c2 = client(fd)
    assert c2.post('/api/v1/auth/logout/').status_code == 200
    assert ActivityLog.objects.filter(action='LOGOUT', user=fd).exists()


def test_activity_log_cannot_be_written_by_clients(hotel):
    c = client(mk(hotel, 'own@esc.test', 'ADMIN'))
    resp = c.post('/api/v1/accounts/activity-logs/', {'action': 'LOGIN', 'description': 'forged'}, format='json')
    assert resp.status_code == 405
    assert not ActivityLog.objects.filter(description='forged').exists()


def test_email_change_needs_current_password(hotel):
    fd = mk(hotel, 'fd@esc.test', 'FRONT_DESK')
    c = client(fd)
    assert c.patch('/api/v1/auth/me/', {'email': 'new@esc.test'}, format='json').status_code == 400
    assert c.patch('/api/v1/auth/me/', {'email': 'new@esc.test', 'current_password': 'x-pass-123'},
                   format='json').status_code == 200
    fd.refresh_from_db()
    assert fd.email == 'new@esc.test'
    # role stays read-only on the profile
    c.patch('/api/v1/auth/me/', {'role': 'ADMIN'}, format='json')
    fd.refresh_from_db()
    assert fd.role == 'FRONT_DESK'


# ── properties ────────────────────────────────────────────────────────────────

def test_property_create_delete_deactivate_system_admin_only(hotel):
    owner = mk(hotel, 'own@esc.test', 'ADMIN')
    mgr = mk(hotel, 'mgr@esc.test', 'MANAGER')
    for u in (owner, mgr):
        c = client(u)
        assert c.post('/api/v1/properties/', {'name': 'X', 'address': 'a'}, format='json').status_code == 403
        assert c.patch(f'/api/v1/properties/{hotel.pk}/', {'is_active': False}, format='json').status_code == 403
        assert c.delete(f'/api/v1/properties/{hotel.pk}/').status_code == 403
        # editing details stays allowed (property.settings)
        resp = c.patch(f'/api/v1/properties/{hotel.pk}/', {'phone': '123'}, format='json')
        assert resp.status_code == 200
    hotel.refresh_from_db()
    assert hotel.is_active and hotel.code == 'ESC1'
    sa = client(root())
    assert sa.patch(f'/api/v1/properties/{hotel.pk}/', {'is_active': False}, format='json').status_code == 200


def test_property_delete_is_a_clean_400_when_in_use(hotel, other):
    mk(hotel, 'fd@esc.test', 'FRONT_DESK')
    sa = client(root())
    resp = sa.delete(f'/api/v1/properties/{hotel.pk}/')
    assert resp.status_code == 400 and resp.data['code'] == 'property_in_use'
    # protected data (reservations) also answers 400, not 500
    from apps.guests.models import Guest
    import datetime
    rt = RoomType.objects.create(hotel=other, name='Std', code='STD', max_occupancy=2, base_rate=10)
    g = Guest.objects.create(first_name='G', last_name='H', email='g@h.test', phone='1', home_property=other)
    Reservation.objects.create(hotel=other, guest=g, check_in_date=datetime.date.today(),
                               check_out_date=datetime.date.today() + datetime.timedelta(days=1), adults=1)
    resp = sa.delete(f'/api/v1/properties/{other.pk}/')
    assert resp.status_code in (204, 400)
    if resp.status_code == 400:
        assert Property.objects.filter(pk=other.pk).exists()
    empty = Property.objects.create(name='Empty', code='EMPTY1')
    assert sa.delete(f'/api/v1/properties/{empty.pk}/').status_code == 204
    assert ActivityLog.objects.filter(action='DELETE', model_name='Property', object_id=str(empty.pk)).exists()


# ── global master data ────────────────────────────────────────────────────────

@pytest.mark.parametrize('url,body', [
    ('/api/v1/billing/charge-codes/', {'code': 'MINI', 'name': 'Minibar', 'category': 'MINIBAR'}),
    ('/api/v1/channels/channels/', {'name': 'Expedia', 'code': 'EXP', 'channel_type': 'OTA'}),
    ('/api/v1/rooms/amenities/', {'name': 'Safe', 'code': 'SAFE', 'category': 'IN_ROOM'}),
])
def test_global_master_data_writes_system_admin_only(hotel, url, body):
    assert client(mk(hotel, 'own@esc.test', 'ADMIN')).post(url, body, format='json').status_code == 403
    assert client(root()).post(url, body, format='json').status_code in (201, 400)
