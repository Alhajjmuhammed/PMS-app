"""
Regression tests for housekeeping / maintenance / rooms / guests write fixes:
property scoping of related fields and server-controlled workflow fields.
"""
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.guests.models import Company, Guest
from apps.housekeeping.models import AmenityInventory, HousekeepingTask, StockMovement
from apps.maintenance.models import MaintenanceRequest
from apps.properties.models import Property
from apps.rooms.models import Room, RoomType


@pytest.fixture
def hotel():
    return Property.objects.create(name='Grand Plaza', code='GPH', total_rooms=5)


@pytest.fixture
def other():
    return Property.objects.create(name='Twin Palm', code='TPV', total_rooms=5)


def make_room(prop, number='101'):
    rt = RoomType.objects.create(hotel=prop, name=f'Std {prop.code}', code=f'S{prop.code}',
                                 max_occupancy=2, base_rate=90)
    return Room.objects.create(hotel=prop, room_type=rt, room_number=number, status='VC',
                               is_active=True)


def make_user(prop, email, role):
    return User.objects.create_user(email=email, password='x-pass-123', first_name='A',
                                    last_name='B', role=role, assigned_property=prop)


def client_for(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


# ---------------------------------------------------------------- housekeeping

class TestHousekeepingTasks:
    def test_task_for_other_property_room_rejected(self, hotel, other):
        foreign_room = make_room(other, '201')
        c = client_for(make_user(hotel, 'mgr@example.com', 'MANAGER'))
        resp = c.post('/api/v1/housekeeping/tasks/',
                      {'room': foreign_room.id, 'task_type': 'CLEANING'}, format='json')
        assert resp.status_code == 400
        assert 'room' in resp.data
        assert HousekeepingTask.objects.count() == 0

    def test_task_assigned_to_other_property_user_rejected(self, hotel, other):
        room = make_room(hotel)
        outsider = make_user(other, 'hk@other.com', 'HOUSEKEEPING')
        c = client_for(make_user(hotel, 'mgr@example.com', 'MANAGER'))
        resp = c.post('/api/v1/housekeeping/tasks/',
                      {'room': room.id, 'task_type': 'CLEANING', 'assigned_to': outsider.id},
                      format='json')
        assert resp.status_code == 400
        assert 'assigned_to' in resp.data

    def test_task_status_not_patchable(self, hotel):
        room = make_room(hotel)
        task = HousekeepingTask.objects.create(room=room, task_type='CLEANING')
        c = client_for(make_user(hotel, 'mgr@example.com', 'MANAGER'))
        resp = c.patch(f'/api/v1/housekeeping/tasks/{task.id}/',
                       {'status': 'COMPLETED', 'notes': 'x'}, format='json')
        assert resp.status_code == 200
        task.refresh_from_db()
        assert task.status == 'PENDING'
        assert task.notes == 'x'

    def test_start_and_complete_actions_still_work(self, hotel):
        room = make_room(hotel)
        task = HousekeepingTask.objects.create(room=room, task_type='CLEANING')
        c = client_for(make_user(hotel, 'hk@example.com', 'HOUSEKEEPING'))
        assert c.post(f'/api/v1/housekeeping/tasks/{task.id}/start/').status_code == 200
        assert c.post(f'/api/v1/housekeeping/tasks/{task.id}/complete/').status_code == 200
        task.refresh_from_db()
        assert task.status == 'COMPLETED'
        # completing again is refused
        assert c.post(f'/api/v1/housekeeping/tasks/{task.id}/complete/').status_code == 400


class TestInspectionsAndStock:
    def test_inspection_score_is_computed(self, hotel):
        room = make_room(hotel)
        inspector = make_user(hotel, 'mgr@example.com', 'MANAGER')
        c = client_for(inspector)
        resp = c.post('/api/v1/housekeeping/inspections/', {
            'room': room.id, 'inspector': inspector.id,
            'cleanliness_score': 2, 'bed_making_score': 2, 'bathroom_score': 2,
            'amenities_score': 2, 'overall_score': 5, 'passed': True,
        }, format='json')
        assert resp.status_code == 201, resp.data
        assert resp.data['overall_score'] == 2
        assert resp.data['passed'] is False

    def test_stock_movement_on_other_property_inventory_rejected(self, hotel, other):
        foreign = AmenityInventory.objects.create(hotel=other, name='Soap', quantity=10)
        c = client_for(make_user(hotel, 'mgr@example.com', 'MANAGER'))
        resp = c.post('/api/v1/housekeeping/inventory/movements/', {
            'amenity_inventory': foreign.id, 'movement_type': 'ISSUE', 'quantity': 5,
        }, format='json')
        assert resp.status_code == 400
        foreign.refresh_from_db()
        assert foreign.quantity == 10
        assert StockMovement.objects.count() == 0

    def test_stock_movement_cannot_be_deleted(self, hotel):
        item = AmenityInventory.objects.create(hotel=hotel, name='Soap', quantity=10)
        mgr = make_user(hotel, 'mgr@example.com', 'MANAGER')
        mv = StockMovement.objects.create(property=hotel, amenity_inventory=item,
                                          movement_type='RECEIVE', quantity=5, balance_after=15,
                                          created_by=mgr)
        resp = client_for(mgr).delete(f'/api/v1/housekeeping/inventory/movements/{mv.id}/')
        assert resp.status_code == 405
        assert StockMovement.objects.filter(pk=mv.pk).exists()


# ----------------------------------------------------------------- maintenance

class TestMaintenance:
    def payload(self, **extra):
        data = {'title': 'Leak', 'description': 'Tap leaking', 'priority': 'MEDIUM',
                'request_type': 'PLUMBING' if 'PLUMBING' in MaintenanceRequest.RequestType.values
                else MaintenanceRequest.RequestType.values[0]}
        data.update(extra)
        return data

    def test_foreign_assigned_to_rejected(self, hotel, other):
        outsider = make_user(other, 'tech@other.com', 'MAINTENANCE')
        c = client_for(make_user(hotel, 'mgr@example.com', 'MANAGER'))
        resp = c.post('/api/v1/maintenance/requests/', self.payload(assigned_to=outsider.id),
                      format='json')
        assert resp.status_code == 400
        assert MaintenanceRequest.objects.count() == 0

    def test_foreign_room_rejected(self, hotel, other):
        foreign_room = make_room(other, '201')
        c = client_for(make_user(hotel, 'mgr@example.com', 'MANAGER'))
        resp = c.post('/api/v1/maintenance/requests/', self.payload(room=foreign_room.id),
                      format='json')
        assert resp.status_code == 400
        assert 'room' in resp.data

    def test_own_assignee_and_workflow_fields(self, hotel):
        tech = make_user(hotel, 'tech@example.com', 'MAINTENANCE')
        c = client_for(make_user(hotel, 'mgr@example.com', 'MANAGER'))
        resp = c.post('/api/v1/maintenance/requests/',
                      self.payload(assigned_to=tech.id, status='COMPLETED'), format='json')
        assert resp.status_code == 201, resp.data
        req = MaintenanceRequest.objects.get(pk=resp.data['id'])
        assert req.assigned_to == tech and req.status == 'ASSIGNED'
        # status can't be patched directly
        c.patch(f'/api/v1/maintenance/requests/{req.id}/', {'status': 'COMPLETED'}, format='json')
        req.refresh_from_db()
        assert req.status == 'ASSIGNED'

    def test_complete_validates_costs_and_status(self, hotel):
        mgr = make_user(hotel, 'mgr@example.com', 'MANAGER')
        c = client_for(mgr)
        req = MaintenanceRequest.objects.create(property=hotel, request_number='MR-900001',
                                                title='t', description='d', reported_by=mgr)
        url = f'/api/v1/maintenance/requests/{req.id}/complete/'
        bad = c.post(url, {'resolution_notes': 'fixed', 'parts_cost': 'abc'}, format='json')
        assert bad.status_code == 400
        neg = c.post(url, {'resolution_notes': 'fixed', 'labor_hours': -2}, format='json')
        assert neg.status_code == 400
        ok = c.post(url, {'resolution_notes': 'fixed', 'parts_cost': '12.50'}, format='json')
        assert ok.status_code == 200
        again = c.post(url, {'resolution_notes': 'again'}, format='json')
        assert again.status_code == 400


# ----------------------------------------------------------------------- rooms

class TestRooms:
    def test_room_status_read_only_on_patch(self, hotel):
        room = make_room(hotel)
        c = client_for(make_user(hotel, 'mgr@example.com', 'MANAGER'))
        resp = c.patch(f'/api/v1/rooms/{room.id}/',
                       {'status': 'OOO', 'fo_status': 'OCCUPIED', 'notes': 'n'}, format='json')
        assert resp.status_code == 200
        room.refresh_from_db()
        assert room.status == 'VC'
        assert room.notes == 'n'

    def test_room_create_still_accepts_initial_status(self, hotel):
        rt = RoomType.objects.create(hotel=hotel, name='Std', code='STD', max_occupancy=2,
                                     base_rate=90)
        c = client_for(make_user(hotel, 'mgr@example.com', 'MANAGER'))
        resp = c.post('/api/v1/rooms/create/',
                      {'room_number': '305', 'room_type': rt.id, 'status': 'VD'}, format='json')
        assert resp.status_code == 201, resp.data
        assert Room.objects.get(room_number='305').status == 'VD'

    def test_front_desk_cannot_delete_room(self, hotel):
        room = make_room(hotel)
        c = client_for(make_user(hotel, 'desk@example.com', 'FRONT_DESK'))
        assert c.delete(f'/api/v1/rooms/{room.id}/').status_code == 403
        assert Room.objects.filter(pk=room.pk).exists()

    def test_room_type_from_other_property_rejected(self, hotel, other):
        room = make_room(hotel)
        foreign_type = RoomType.objects.create(hotel=other, name='X', code='X',
                                               max_occupancy=2, base_rate=1)
        c = client_for(make_user(hotel, 'mgr@example.com', 'MANAGER'))
        resp = c.patch(f'/api/v1/rooms/{room.id}/', {'room_type': foreign_type.id}, format='json')
        assert resp.status_code == 400

    def test_housekeeping_cannot_set_front_office_status(self, hotel):
        room = make_room(hotel)
        c = client_for(make_user(hotel, 'hk@example.com', 'HOUSEKEEPING'))
        resp = c.post(f'/api/v1/rooms/{room.id}/status/',
                      {'status': 'VD', 'fo_status': 'OCCUPIED'}, format='json')
        assert resp.status_code == 403
        ok = c.post(f'/api/v1/rooms/{room.id}/status/', {'status': 'VD'}, format='json')
        assert ok.status_code == 200

    def test_manager_cannot_edit_global_amenity_catalog(self, hotel):
        c = client_for(make_user(hotel, 'mgr@example.com', 'MANAGER'))
        resp = c.post('/api/v1/rooms/amenities/', {'name': 'WiFi'}, format='json')
        assert resp.status_code == 403


# ---------------------------------------------------------------------- guests

class TestGuests:
    def test_guest_totals_read_only(self, hotel):
        g = Guest.objects.create(first_name='A', last_name='B', phone='1', email='a@b.com',
                                 home_property=hotel)
        c = client_for(make_user(hotel, 'desk@example.com', 'FRONT_DESK'))
        resp = c.patch(f'/api/v1/guests/{g.id}/',
                       {'total_stays': 99, 'total_revenue': '99999.00', 'city': 'Arusha'},
                       format='json')
        assert resp.status_code == 200
        g.refresh_from_db()
        assert g.total_stays == 0 and g.total_revenue == 0
        assert g.city == 'Arusha'

    @pytest.mark.parametrize('points', ['abc', -5, 0, '12.5', None])
    def test_loyalty_bad_points_is_400(self, hotel, points):
        g = Guest.objects.create(first_name='A', last_name='B', phone='1', email='a@b.com',
                                 home_property=hotel)
        # Dec 2026: earning (any number of) points needs loyalty.adjust (managers);
        # front desk keeps redeem
        desk = client_for(make_user(hotel, 'desk@example.com', 'FRONT_DESK'))
        mgr = client_for(make_user(hotel, 'mgr@example.com', 'MANAGER'))
        for action, c in (('earn', mgr), ('redeem', desk)):
            resp = c.post(f'/api/v1/guests/{g.id}/loyalty/{action}/', {'points': points},
                          format='json')
            assert resp.status_code == 400

    def test_loyalty_earn_valid(self, hotel):
        g = Guest.objects.create(first_name='A', last_name='B', phone='1', email='a@b.com',
                                 home_property=hotel)
        desk = client_for(make_user(hotel, 'desk@example.com', 'FRONT_DESK'))
        resp = desk.post(f'/api/v1/guests/{g.id}/loyalty/earn/', {'points': '25'}, format='json')
        assert resp.status_code == 403   # Dec 2026: loyalty.adjust (managers) only
        c = client_for(make_user(hotel, 'mgr@example.com', 'MANAGER'))
        resp = c.post(f'/api/v1/guests/{g.id}/loyalty/earn/', {'points': '25'}, format='json')
        assert resp.status_code == 201
        g.refresh_from_db()
        assert g.loyalty_points == 25

    def test_loyalty_transaction_for_other_property_guest_rejected(self, hotel, other):
        foreign = Guest.objects.create(first_name='F', last_name='G', phone='1',
                                       email='f@g.com', home_property=other)
        c = client_for(make_user(hotel, 'mgr@example.com', 'MANAGER'))
        resp = c.post('/api/v1/guests/loyalty/transactions/', {
            'guest': foreign.id, 'transaction_type': 'EARN', 'points': 100,
        }, format='json')
        assert resp.status_code in (400, 403)
        foreign.refresh_from_db()
        assert foreign.loyalty_points == 0

    def test_shared_company_cannot_be_edited_by_one_property(self, hotel, other):
        company = Company.objects.create(name='Acme', code='ACME')
        Guest.objects.create(first_name='A', last_name='B', phone='1', email='a@b.com',
                             home_property=hotel, company=company)
        Guest.objects.create(first_name='C', last_name='D', phone='1', email='c@d.com',
                             home_property=other, company=company)
        c = client_for(make_user(hotel, 'mgr@example.com', 'MANAGER'))
        assert c.patch(f'/api/v1/guests/companies/{company.id}/', {'name': 'Hacked'},
                       format='json').status_code == 403
        assert c.delete(f'/api/v1/guests/companies/{company.id}/').status_code == 403
        company.refresh_from_db()
        assert company.name == 'Acme'

    def test_exclusive_company_can_be_edited(self, hotel):
        company = Company.objects.create(name='Acme', code='ACME')
        Guest.objects.create(first_name='A', last_name='B', phone='1', email='a@b.com',
                             home_property=hotel, company=company)
        c = client_for(make_user(hotel, 'mgr@example.com', 'MANAGER'))
        resp = c.patch(f'/api/v1/guests/companies/{company.id}/', {'name': 'Acme Ltd'},
                       format='json')
        assert resp.status_code == 200
