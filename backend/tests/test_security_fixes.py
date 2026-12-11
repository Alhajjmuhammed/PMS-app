"""Regression tests for account / pagination security fixes."""
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.properties.models import Property
from apps.guests.models import Guest


@pytest.fixture
def hotel():
    return Property.objects.create(name='Grand Plaza', code='GPH', total_rooms=5)


def login(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


def mk(hotel, email, role, **kw):
    return User.objects.create_user(email=email, password='x-pass-123', first_name='A',
                                    last_name='B', role=role, assigned_property=hotel, **kw)


class TestRoleEscalation:
    def test_user_cannot_change_own_role_via_profile(self, hotel):
        u = mk(hotel, 'desk@example.com', 'FRONT_DESK')
        resp = login(u).patch('/api/v1/auth/profile/', {'role': 'ADMIN', 'first_name': 'New'},
                              format='json')
        assert resp.status_code == 200
        u.refresh_from_db()
        assert u.role == 'FRONT_DESK'
        assert u.first_name == 'New'  # normal profile edits still work

    def test_user_cannot_deactivate_self_via_profile(self, hotel):
        u = mk(hotel, 'desk@example.com', 'FRONT_DESK')
        login(u).patch('/api/v1/auth/profile/', {'is_active': False}, format='json')
        u.refresh_from_db()
        assert u.is_active is True

    def test_manager_cannot_edit_admin_account(self, hotel):
        admin = mk(hotel, 'admin@example.com', 'ADMIN')
        manager = mk(hotel, 'mgr@example.com', 'MANAGER')
        c = login(manager)
        assert c.patch(f'/api/v1/auth/users/{admin.id}/', {'password': 'hijacked-123'},
                       format='json').status_code == 404
        assert c.delete(f'/api/v1/auth/users/{admin.id}/').status_code == 404
        admin.refresh_from_db()
        assert admin.check_password('x-pass-123')

    def test_manager_can_still_edit_staff(self, hotel):
        staff = mk(hotel, 'hk@example.com', 'HOUSEKEEPING')
        manager = mk(hotel, 'mgr@example.com', 'MANAGER')
        resp = login(manager).patch(f'/api/v1/auth/users/{staff.id}/', {'first_name': 'Felix'},
                                    format='json')
        assert resp.status_code == 200

    def test_admin_cannot_touch_superuser(self, hotel):
        root = User.objects.create_superuser(email='root@example.com', password='x-pass-123')
        admin = mk(hotel, 'admin@example.com', 'ADMIN')
        admin.assigned_property = None
        admin.save()
        resp = login(admin).patch(f'/api/v1/auth/users/{root.id}/', {'is_active': False},
                                  format='json')
        # Dec 2026: an ADMIN without a property has no permissions at all (403)
        assert resp.status_code in (403, 404)
        root.refresh_from_db()
        assert root.is_active

    def test_cannot_delete_self(self, hotel):
        admin = mk(hotel, 'admin@example.com', 'ADMIN')
        assert login(admin).delete(f'/api/v1/auth/users/{admin.id}/').status_code == 403


class TestPagination:
    def test_page_size_param_is_honoured(self, hotel):
        for i in range(60):
            mk(hotel, f'staff{i}@example.com', 'HOUSEKEEPING')
        c = login(mk(hotel, 'admin@example.com', 'ADMIN'))
        default = c.get('/api/v1/auth/users/').data
        assert len(default['results']) == 50 and default['next']
        big = c.get('/api/v1/auth/users/', {'page_size': 1000}).data
        assert len(big['results']) == 61 and big['next'] is None
