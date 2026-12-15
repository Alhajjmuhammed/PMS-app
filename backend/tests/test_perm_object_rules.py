"""
Object- and field-level permission rules (Dec 2026, api/object_perms.py) and
cross-property write attempts for the modules they touch.
"""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import CustomRole, RolePermissionSet, User
from apps.billing.models import CashierShift
from apps.guests.models import Guest
from apps.housekeeping.models import HousekeepingTask, StockMovement
from apps.maintenance.models import MaintenanceLog, MaintenanceRequest
from apps.notifications.models import EmailLog, SMSLog
from apps.properties.models import Property
from apps.reports.models import ReportTemplate
from apps.reservations.models import GroupBooking, Reservation
from apps.rooms.models import Room, RoomType
from api.permission_registry import ROLE_DEFAULTS


# ── fixtures ──────────────────────────────────────────────────────────────────

def _user(prop, email, role, **kw):
    return User.objects.create(email=email, role=role, assigned_property=prop, first_name=email[:3], **kw)


def _client(user, **headers):
    c = APIClient()
    c.force_authenticate(user)
    if headers:
        c.credentials(**headers)
    return c


def _room(prop, number):
    rt, _ = RoomType.objects.get_or_create(hotel=prop, code=f'S{prop.code}',
                                           defaults={'name': 'Std', 'max_occupancy': 2, 'base_rate': 90})
    return Room.objects.create(hotel=prop, room_type=rt, room_number=number, status='VD', is_active=True)


def _ids(resp):
    data = resp.data
    rows = data['results'] if isinstance(data, dict) and 'results' in data else data
    return {r['id'] for r in rows}



@pytest.fixture(autouse=True)
def _fresh_throttle_cache():
    """Many requests per test: keep the rate limits / throttles (cache based) from
    leaking into later tests (user ids repeat in the in-memory test database)."""
    from django.core.cache import cache
    cache.clear()
    yield
    cache.clear()

@pytest.fixture
def h(db):
    a = Property.objects.create(name='Hotel A', code='HA')
    b = Property.objects.create(name='Hotel B', code='HB')
    ns = type('NS', (), {})()
    ns.a, ns.b = a, b
    ns.admin = _user(a, 'owner@a.test', 'ADMIN')
    ns.mgr = _user(a, 'mgr@a.test', 'MANAGER')
    ns.fd = _user(a, 'fd@a.test', 'FRONT_DESK')
    ns.hk1 = _user(a, 'hk1@a.test', 'HOUSEKEEPING')
    ns.hk2 = _user(a, 'hk2@a.test', 'HOUSEKEEPING')
    ns.mt1 = _user(a, 'mt1@a.test', 'MAINTENANCE')
    ns.mt2 = _user(a, 'mt2@a.test', 'MAINTENANCE')
    ns.acc = _user(a, 'acc@a.test', 'ACCOUNTANT')
    ns.pos1 = _user(a, 'pos1@a.test', 'POS_STAFF')
    ns.pos2 = _user(a, 'pos2@a.test', 'POS_STAFF')
    ns.mgr_b = _user(b, 'mgr@b.test', 'MANAGER')
    ns.mt_b = _user(b, 'mt@b.test', 'MAINTENANCE')
    ns.hk_b = _user(b, 'hk@b.test', 'HOUSEKEEPING')
    ns.root = User.objects.create(email='root@x.test', role='ADMIN', is_superuser=True, is_staff=True)
    ns.r101, ns.r102, ns.r103 = _room(a, '101'), _room(a, '102'), _room(a, '103')
    return ns


def _grant(prop, role, *codes):
    RolePermissionSet.objects.update_or_create(property=prop, role_code=role,
                                               defaults={'permissions': sorted(set(ROLE_DEFAULTS[role]) | set(codes))})


# ── housekeeping ──────────────────────────────────────────────────────────────

class TestHousekeepingOwnTasks:
    def _tasks(self, h):
        own = HousekeepingTask.objects.create(room=h.r101, task_type='CLEANING', assigned_to=h.hk1)
        other = HousekeepingTask.objects.create(room=h.r102, task_type='CLEANING', assigned_to=h.hk2)
        free = HousekeepingTask.objects.create(room=h.r103, task_type='CLEANING')
        return own, other, free

    def test_housekeeper_works_on_own_tasks_only(self, h):
        own, other, _free = self._tasks(h)
        c = _client(h.hk1)
        assert c.post(f'/api/v1/housekeeping/tasks/{own.id}/start/').status_code == 200
        assert c.post(f'/api/v1/housekeeping/tasks/{own.id}/complete/').status_code == 200
        assert c.patch(f'/api/v1/housekeeping/tasks/{own.id}/', {'notes': 'ok'}, format='json').status_code == 200
        for url in (f'/api/v1/housekeeping/tasks/{other.id}/start/', f'/api/v1/housekeeping/tasks/{other.id}/complete/'):
            r = c.post(url)
            assert r.status_code == 403, url
            assert r.data['permission'] == 'housekeeping.supervise'
        assert c.patch(f'/api/v1/housekeeping/tasks/{other.id}/', {'notes': 'x'}, format='json').status_code == 403
        assert c.delete(f'/api/v1/housekeeping/tasks/{other.id}/').status_code == 403
        other.refresh_from_db()
        assert other.status == 'PENDING' and other.notes != 'x'

    def test_starting_an_unassigned_task_takes_it(self, h):
        _own, _other, free = self._tasks(h)
        assert _client(h.hk1).post(f'/api/v1/housekeeping/tasks/{free.id}/start/').status_code == 200
        free.refresh_from_db()
        assert free.assigned_to_id == h.hk1.pk
        # now it is hk1's: hk2 cannot complete it
        assert _client(h.hk2).post(f'/api/v1/housekeeping/tasks/{free.id}/complete/').status_code == 403

    def test_manager_and_supervisor_work_on_everybody(self, h):
        _own, other, _free = self._tasks(h)
        assert _client(h.mgr).post(f'/api/v1/housekeeping/tasks/{other.id}/start/').status_code == 200
        _grant(h.a, 'HOUSEKEEPING', 'housekeeping.supervise')
        assert _client(h.hk1).post(f'/api/v1/housekeeping/tasks/{other.id}/complete/').status_code == 200

    def test_room_list_limited_for_housekeepers(self, h):
        self._tasks(h)
        assert _ids(_client(h.hk1).get('/api/v1/rooms/')) == {h.r101.id}
        assert _ids(_client(h.fd).get('/api/v1/rooms/')) == {h.r101.id, h.r102.id, h.r103.id}
        assert _ids(_client(h.mt1).get('/api/v1/rooms/')) == {h.r101.id, h.r102.id, h.r103.id}
        _grant(h.a, 'HOUSEKEEPING', 'housekeeping.supervise')
        assert len(_ids(_client(h.hk1).get('/api/v1/rooms/'))) == 3

    def test_room_list_custom_role_with_front_desk_sees_all(self, h):
        self._tasks(h)
        cr = CustomRole.objects.create(property=h.a, name='FD + HK', base_role='HOUSEKEEPING',
                                       permissions=['rooms.view', 'housekeeping.work', 'frontdesk.view'])
        u = _user(h.a, 'mix@a.test', 'HOUSEKEEPING', custom_role=cr)
        assert len(_ids(_client(u).get('/api/v1/rooms/'))) == 3

    def test_stock_movements_own_only(self, h):
        m1 = StockMovement.objects.create(property=h.a, movement_type='ADJUST', quantity=1, balance_after=1,
                                          created_by=h.hk1)
        m2 = StockMovement.objects.create(property=h.a, movement_type='ADJUST', quantity=1, balance_after=1,
                                          created_by=h.hk2)
        c = _client(h.hk1)
        assert _ids(c.get('/api/v1/housekeeping/inventory/movements/')) == {m1.id}
        assert c.get(f'/api/v1/housekeeping/inventory/movements/{m2.id}/').status_code == 404
        assert _ids(_client(h.mgr).get('/api/v1/housekeeping/inventory/movements/')) == {m1.id, m2.id}

    def test_dashboard_own_scope(self, h):
        self._tasks(h)
        assert _client(h.hk1).get('/api/v1/housekeeping/dashboard/').data['pending_tasks'] == 1
        assert _client(h.mgr).get('/api/v1/housekeeping/dashboard/').data['pending_tasks'] == 3

    def test_the_dashboard_counts_the_open_work(self, h):
        """These two figures of the first page were always 0."""
        for state in ('PENDING', 'ON_HOLD', 'COMPLETED', 'CANCELLED'):
            MaintenanceRequest.objects.create(property=h.a, request_number=f'MR-{state}', title=state, description='x',
                                              request_type='GENERAL', status=state)
        Room.objects.filter(hotel=h.a).update(status='VC')
        Room.objects.filter(pk=Room.objects.filter(hotel=h.a).first().pk).update(status='VD')
        figures = _client(h.mgr).get('/api/v1/frontdesk/dashboard-stats/').data
        assert (figures['pending_maintenance'], figures['housekeeping_pending']) == (2, 1)

    def test_urgent_work_comes_first_and_finished_work_last(self, h):
        room = Room.objects.filter(hotel=h.a).first()
        for priority, state in (('LOW', 'PENDING'), ('URGENT', 'COMPLETED'), ('HIGH', 'PENDING'), ('URGENT', 'PENDING'),
                                ('LOW', 'IN_PROGRESS')):
            HousekeepingTask.objects.create(room=room, priority=priority, status=state, scheduled_date=date.today())
        rows = _client(h.mgr).get('/api/v1/housekeeping/tasks/').data
        assert [(x['priority'], x['status']) for x in rows.get('results', rows)] == [
            ('LOW', 'IN_PROGRESS'), ('URGENT', 'PENDING'), ('HIGH', 'PENDING'), ('LOW', 'PENDING'), ('URGENT', 'COMPLETED')]

    def test_own_rooms_are_those_with_work_now(self, h):
        own, _other, _free = self._tasks(h)
        rooms = lambda: _client(h.hk1).get('/api/v1/housekeeping/dashboard/').data['total_rooms']
        assert rooms() == 1
        own.status, own.completed_at = 'COMPLETED', timezone.now() - timedelta(days=3)
        own.save()
        assert rooms() == 0

    def test_cross_property(self, h):
        own, _other, _free = self._tasks(h)
        assert _client(h.hk_b).post(f'/api/v1/housekeeping/tasks/{own.id}/start/').status_code == 404
        assert _client(h.mgr_b).patch(f'/api/v1/housekeeping/tasks/{own.id}/', {'notes': 'x'},
                                      format='json').status_code == 404
        assert _client(h.mgr_b).delete(f'/api/v1/housekeeping/tasks/{own.id}/').status_code == 404
        assert HousekeepingTask.objects.filter(pk=own.pk).exists()


class TestRoomStatus:
    def test_front_office_status_needs_rooms_edit(self, h):
        r = _client(h.hk1).post(f'/api/v1/rooms/{h.r101.id}/status/', {'status': 'VC', 'fo_status': 'OCCUPIED'},
                                format='json')
        assert r.status_code in (400, 403)
        if r.status_code == 403:
            assert r.data['permission'] == 'rooms.edit'
        assert _client(h.hk1).post(f'/api/v1/rooms/{h.r101.id}/status/', {'status': 'VC'},
                                   format='json').status_code == 200

    def test_cross_property(self, h):
        assert _client(h.hk_b).post(f'/api/v1/rooms/{h.r101.id}/status/', {'status': 'VC'},
                                    format='json').status_code == 404


class TestAssignableStaff:
    def test_maintenance_picker(self, h):
        r = _client(h.mgr).get('/api/v1/maintenance/assignable-staff/')
        assert r.status_code == 200
        ids = {row['id'] for row in r.data}
        assert {h.mt1.pk, h.mt2.pk, h.mgr.pk} <= ids
        assert h.fd.pk not in ids and h.mt_b.pk not in ids and h.hk1.pk not in ids
        assert _client(h.mt1).get('/api/v1/maintenance/assignable-staff/').status_code == 403
        assert _client(h.fd).get('/api/v1/maintenance/assignable-staff/').status_code == 403

    def test_housekeeping_picker(self, h):
        r = _client(h.mgr).get('/api/v1/housekeeping/assignable-staff/')
        assert r.status_code == 200
        ids = {row['id'] for row in r.data}
        assert {h.hk1.pk, h.hk2.pk} <= ids and h.fd.pk not in ids and h.hk_b.pk not in ids
        assert set(r.data[0]) == {'id', 'name', 'email', 'role'}
        assert _client(h.fd).get('/api/v1/housekeeping/assignable-staff/').status_code == 403


# ── maintenance ───────────────────────────────────────────────────────────────

class TestMaintenance:
    def _reqs(self, h):
        n = iter(range(1, 100))

        def mk(**kw):
            return MaintenanceRequest.objects.create(property=kw.pop('prop', h.a), title='t', description='d',
                                                     request_number=f'MR-T{next(n):04d}', **kw)
        return {
            'mine': mk(assigned_to=h.mt1, status='ASSIGNED'),
            'reported': mk(reported_by=h.mt1),
            'pool': mk(),
            'theirs': mk(assigned_to=h.mt2, status='ASSIGNED'),
            'b': mk(prop=h.b),
        }

    def test_lists_are_own_plus_pool(self, h):
        r = self._reqs(h)
        mine = {r['mine'].id, r['reported'].id, r['pool'].id}
        assert _ids(_client(h.mt1).get('/api/v1/maintenance/requests/')) == mine
        assert _ids(_client(h.mt1).get('/api/v1/maintenance/')) == mine
        assert _ids(_client(h.mgr).get('/api/v1/maintenance/requests/')) == mine | {r['theirs'].id}
        assert _client(h.mt1).get(f"/api/v1/maintenance/requests/{r['theirs'].id}/").status_code == 404
        assert _client(h.mt1).get(f"/api/v1/maintenance/{r['theirs'].id}/").status_code == 404

    def test_work_only_on_own(self, h):
        r = self._reqs(h)
        c = _client(h.mt1)
        assert c.patch(f"/api/v1/maintenance/requests/{r['mine'].id}/", {'title': 'new'},
                       format='json').status_code == 200
        for url in (f"/api/v1/maintenance/requests/{r['theirs'].id}/complete/",
                    f"/api/v1/maintenance/requests/{r['theirs'].id}/start/",
                    f"/api/v1/maintenance/{r['theirs'].id}/start/",
                    f"/api/v1/maintenance/{r['theirs'].id}/complete/",
                    f"/api/v1/maintenance/{r['theirs'].id}/resolve/"):
            resp = c.post(url, {'resolution_notes': 'x', 'notes': 'x'}, format='json')
            assert resp.status_code == 403, url
            assert resp.data['permission'] == 'maintenance.supervise'
        assert c.post('/api/v1/maintenance/logs/', {'request': r['theirs'].id, 'action': 'x'},
                      format='json').status_code == 403
        # starting a pool request takes it
        assert c.post(f"/api/v1/maintenance/{r['pool'].id}/start/").status_code == 200
        r['pool'].refresh_from_db()
        assert r['pool'].assigned_to_id == h.mt1.pk

    def test_assigned_to_needs_maintenance_assign(self, h):
        r = self._reqs(h)
        resp = _client(h.mt1).patch(f"/api/v1/maintenance/requests/{r['mine'].id}/",
                                    {'assigned_to': h.mt2.id}, format='json')
        assert resp.status_code == 403 and resp.data['permission'] == 'maintenance.assign'
        r['mine'].refresh_from_db()
        assert r['mine'].assigned_to_id == h.mt1.pk

        resp = _client(h.mgr).patch(f"/api/v1/maintenance/requests/{r['pool'].id}/",
                                    {'assigned_to': h.mt2.id}, format='json')
        assert resp.status_code == 200, resp.data
        r['pool'].refresh_from_db()
        assert r['pool'].assigned_to_id == h.mt2.pk and r['pool'].status == 'ASSIGNED'
        assert MaintenanceLog.objects.filter(request=r['pool']).exists()
        # assignee of another property
        resp = _client(h.mgr).patch(f"/api/v1/maintenance/requests/{r['pool'].id}/",
                                    {'assigned_to': h.mt_b.id}, format='json')
        assert resp.status_code == 400

    def test_assign_on_create(self, h):
        c = _client(h.fd)
        body = {'title': 'Leak', 'description': 'x', 'assigned_to': h.mt1.id}
        resp = c.post('/api/v1/maintenance/requests/', body, format='json')
        assert resp.status_code == 403 and resp.data['permission'] == 'maintenance.assign'
        assert c.post('/api/v1/maintenance/requests/', {'title': 'Leak', 'description': 'x'},
                      format='json').status_code == 201
        resp = _client(h.mt1).post('/api/v1/maintenance/requests/', body, format='json')
        assert resp.status_code == 201   # a technician may take his own report

    def test_assign_endpoint(self, h):
        r = self._reqs(h)
        url = f"/api/v1/maintenance/requests/{r['pool'].id}/assign/"
        resp = _client(h.mt1).post(url, {'assigned_to': h.mt1.id}, format='json')
        assert resp.status_code == 403 and resp.data['permission'] == 'maintenance.assign'
        assert _client(h.mgr).post(url, {'assigned_to': h.mt1.id}, format='json').status_code == 200
        assert _client(h.mgr_b).post(url, {'assigned_to': h.mt_b.id}, format='json').status_code == 404

    def test_cross_property(self, h):
        r = self._reqs(h)
        for c in (_client(h.mgr_b), _client(h.mt_b)):
            assert c.patch(f"/api/v1/maintenance/requests/{r['mine'].id}/", {'title': 'x'},
                           format='json').status_code == 404
            assert c.post(f"/api/v1/maintenance/requests/{r['pool'].id}/start/").status_code == 404
        assert _client(h.mgr_b).delete(f"/api/v1/maintenance/requests/{r['mine'].id}/").status_code == 404

    def test_maintenance_staff_cannot_delete(self, h):
        r = self._reqs(h)
        assert _client(h.mt1).delete(f"/api/v1/maintenance/requests/{r['mine'].id}/").status_code == 403


# ── reservations ──────────────────────────────────────────────────────────────

class TestReservationStatus:
    def _res(self, h, prop=None):
        guest = Guest.objects.create(first_name='G', last_name='X', phone='1', home_property=prop or h.a)
        return Reservation.objects.create(hotel=prop or h.a, guest=guest, adults=1, status='CONFIRMED',
                                          check_in_date=date.today() + timedelta(days=5),
                                          check_out_date=date.today() + timedelta(days=7))

    def test_status_not_editable_by_patch(self, h):
        res = self._res(h)
        c = _client(h.fd)
        for status in ('CHECKED_IN', 'CHECKED_OUT', 'CANCELLED', 'NO_SHOW'):
            resp = c.patch(f'/api/v1/reservations/{res.id}/', {'status': status}, format='json')
            assert resp.status_code == 400 and 'status' in resp.data
        res.refresh_from_db()
        assert res.status == 'CONFIRMED'
        resp = c.patch(f'/api/v1/reservations/{res.id}/', {'status': 'CONFIRMED', 'special_requests': 'quiet'},
                       format='json')
        assert resp.status_code == 200, resp.data

    def test_group_status_not_editable(self, h):
        g = GroupBooking.objects.create(hotel=h.a, name='G', code='GRP1', contact_name='c',
                                        check_in_date=date.today() + timedelta(days=5),
                                        check_out_date=date.today() + timedelta(days=7))
        resp = _client(h.mgr).patch(f'/api/v1/reservations/groups/{g.id}/', {'status': 'CONFIRMED'}, format='json')
        assert resp.status_code == 400

    def test_cross_property(self, h):
        res = self._res(h)
        assert _client(h.mgr_b).patch(f'/api/v1/reservations/{res.id}/', {'special_requests': 'x'},
                                      format='json').status_code == 404


# ── loyalty ───────────────────────────────────────────────────────────────────

class TestLoyaltyLimits:
    def test_limits(self, h):
        g = Guest.objects.create(first_name='L', last_name='Y', phone='2', home_property=h.a)
        c = _client(h.mgr)
        url = '/api/v1/guests/loyalty/transactions/'
        bad = [{'transaction_type': 'ADJUST', 'points': 0},
               {'transaction_type': 'ADJUST', 'points': 1_000_001},
               {'transaction_type': 'EXPIRE', 'points': 5},
               {'transaction_type': 'REDEEM', 'points': 5},
               {'transaction_type': 'ADJUST', 'points': -5}]   # would go below 0
        for body in bad:
            assert c.post(url, dict(body, guest=g.id, description='x'), format='json').status_code == 400, body
        resp = c.post(url, {'guest': g.id, 'transaction_type': 'ADJUST', 'points': 50, 'description': 'x',
                            'balance_after': 999999}, format='json')
        assert resp.status_code == 201, resp.data
        g.refresh_from_db()
        assert g.loyalty_points == 50 and resp.data['balance_after'] == 50
        assert c.post(f'/api/v1/guests/{g.id}/loyalty/earn/', {'points': 1_000_001},
                      format='json').status_code == 400
        # front desk: redeem yes, adjust / earn no
        fd = _client(h.fd)
        assert fd.post(url, {'guest': g.id, 'transaction_type': 'ADJUST', 'points': 5, 'description': 'x'},
                       format='json').status_code == 403
        assert fd.post(f'/api/v1/guests/{g.id}/loyalty/earn/', {'points': 5}, format='json').status_code == 403
        assert fd.post(f'/api/v1/guests/{g.id}/loyalty/redeem/', {'points': 5}, format='json').status_code == 201

    def test_cross_property(self, h):
        g = Guest.objects.create(first_name='L', last_name='Y', phone='2', home_property=h.a)
        c = _client(h.mgr_b)
        assert c.post('/api/v1/guests/loyalty/transactions/',
                      {'guest': g.id, 'transaction_type': 'ADJUST', 'points': 5, 'description': 'x'},
                      format='json').status_code == 400
        assert c.post(f'/api/v1/guests/{g.id}/loyalty/earn/', {'points': 5}, format='json').status_code == 404
        g.refresh_from_db()
        assert g.loyalty_points == 0


# ── cashier / reports / night audit ───────────────────────────────────────────

class TestCashierClose:
    def _shift(self, h, user, prop=None):
        return CashierShift.objects.create(user=user, property=prop or h.a, shift_start=timezone.now(),
                                           opening_balance=Decimal('100'))

    def test_close_others_shift(self, h):
        s = self._shift(h, h.pos1)
        url = f'/api/v1/billing/cashier-shifts/{s.id}/close/'
        resp = _client(h.pos2).post(url, {'closing_balance': '100'}, format='json')
        assert resp.status_code == 403 and resp.data['permission'] == 'cashier.close_others'
        assert _client(h.mgr).post(url, {'closing_balance': '100'}, format='json').status_code == 403
        assert _client(h.admin).post(url, {'closing_balance': '100'}, format='json').status_code == 200

    def test_own_shift_and_grant(self, h):
        s = self._shift(h, h.pos1)
        assert _client(h.pos1).post(f'/api/v1/billing/cashier-shifts/{s.id}/close/', {'closing_balance': '100'},
                                    format='json').status_code == 200
        s2 = self._shift(h, h.pos2)
        _grant(h.a, 'MANAGER', 'cashier.close_others')
        assert _client(h.mgr).post(f'/api/v1/billing/cashier-shifts/{s2.id}/close/', {'closing_balance': '1'},
                                   format='json').status_code == 200

    def test_cross_property(self, h):
        s = self._shift(h, h.pos1)
        assert _client(h.mgr_b).post(f'/api/v1/billing/cashier-shifts/{s.id}/close/', {'closing_balance': '1'},
                                     format='json').status_code == 404


class TestReportTemplates:
    def test_shared_template_only_system_admin(self, h):
        t = ReportTemplate.objects.create(property=None, name='Shared', report_type='DAILY')
        url = f'/api/v1/reports/templates/{t.id}/'
        resp = _client(h.admin).patch(url, {'name': 'x'}, format='json')
        assert resp.status_code == 403 and resp.data['permission'] == 'system_admin'
        assert _client(h.root).patch(url, {'name': 'y'}, format='json').status_code == 200

    def test_cross_property(self, h):
        t = ReportTemplate.objects.create(property=h.a, name='Mine', report_type='DAILY')
        assert _client(h.mgr_b).patch(f'/api/v1/reports/templates/{t.id}/', {'name': 'x'},
                                      format='json').status_code == 404


class TestNightAuditForce:
    def test_force_needs_permission(self, h, monkeypatch):
        import apps.core.business_date as bd
        from api.v1.reports.serializers import night_audit_date_error
        early = timezone.now().replace(hour=0, minute=30)
        monkeypatch.setattr(bd, 'property_now', lambda prop, now=None: early)
        monkeypatch.setattr(bd, 'night_audit_cutoff_hour', lambda: 2)
        today = early.date()
        assert night_audit_date_error(h.a, today, h.admin, force=True) is None
        assert night_audit_date_error(h.a, today, h.root, force=True) is None
        assert night_audit_date_error(h.a, today, h.mgr, force=True) is not None
        assert night_audit_date_error(h.a, today, h.admin, force=False) is not None
        _grant(h.a, 'MANAGER', 'night_audit.force')
        h.mgr.refresh_from_db()
        assert night_audit_date_error(h.a, today, h.mgr, force=True) is None


# ── system admin working on one property (X-Property-Id) ──────────────────────

class TestActingProperty:
    def test_notification_logs_follow_the_selected_property(self, h):
        ea = EmailLog.objects.create(property=h.a, to_email='a@x.test', subject='A', body='a')
        eb = EmailLog.objects.create(property=h.b, to_email='b@x.test', subject='B', body='b')
        sa = SMSLog.objects.create(property=h.a, to_number='+1', message='a')
        SMSLog.objects.create(property=h.b, to_number='+2', message='b')
        acting = _client(h.root, HTTP_X_PROPERTY_ID=str(h.a.pk))
        assert _ids(acting.get('/api/v1/notifications/emails/')) == {ea.id}
        assert acting.get(f'/api/v1/notifications/emails/{eb.id}/').status_code == 404
        assert _ids(acting.get('/api/v1/notifications/sms/')) == {sa.id}
        fresh_root = User.objects.get(pk=h.root.pk)   # force_authenticate keeps the object between requests
        assert {ea.id, eb.id} <= _ids(_client(fresh_root).get('/api/v1/notifications/emails/'))
        assert _ids(_client(h.mgr_b).get('/api/v1/notifications/emails/')) == {eb.id}

    def test_availability_calendar_uses_selected_property(self, h):
        acting = _client(h.root, HTTP_X_PROPERTY_ID=str(h.a.pk))
        resp = acting.get('/api/v1/reservations/availability-calendar/')
        assert resp.status_code == 200
        day = next(iter(resp.data['calendar'].values()))
        assert day['total_rooms'] == 3
        fresh_root = User.objects.get(pk=h.root.pk)
        assert _client(fresh_root).get('/api/v1/reservations/availability-calendar/').status_code == 400


class TestFormer500s:
    """rooms/amenities/active/, rooms/type-amenities/, reservations/availability-calendar/ (F11)."""

    @pytest.mark.parametrize('url', [
        '/api/v1/rooms/amenities/active/', '/api/v1/rooms/type-amenities/',
        '/api/v1/reservations/availability-calendar/',
        '/api/v1/reservations/availability-calendar/?room_type_id=abc',
        '/api/v1/reservations/availability-calendar/?start_date=xx',
        '/api/v1/rooms/type-amenities/?room_type=abc'])
    def test_no_500(self, h, url):
        for user in (h.mgr, h.fd, h.hk1, h.root):
            c = _client(user)
            c.raise_request_exception = False
            assert c.get(url).status_code < 500, (url, user.email)

    def test_pricing_without_dates_is_400(self, h):
        for url in ('/api/v1/reservations/calculate-price/', '/api/v1/reservations/compare-rates/'):
            assert _client(h.fd).post(url, {}, format='json').status_code == 400
