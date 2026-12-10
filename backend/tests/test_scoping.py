"""Tests for the central property-scoping rule (api/scoping.py)."""
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.properties.models import Building, Floor, Property
from api.scoping import property_path
from apps.guests.models import Guest


@pytest.fixture
def two_hotels():
    a = Property.objects.create(name='Grand Plaza', code='GPH', total_rooms=5)
    b = Property.objects.create(name='Twin Palm', code='TPV', total_rooms=5)
    return a, b


def client_for(hotel, role='MANAGER', email='mgr@example.com'):
    u = User.objects.create_user(email=email, password='x-pass-123', first_name='A',
                                 last_name='B', role=role, assigned_property=hotel)
    c = APIClient()
    c.force_authenticate(user=u)
    return c


def test_cannot_create_floor_in_other_hotels_building(two_hotels):
    a, b = two_hotels
    foreign = Building.objects.create(property=b, name='Villa', code='V1')
    resp = client_for(a).post('/api/v1/properties/floors/',
                              {'building': foreign.id, 'number': 1, 'name': 'Ground'},
                              format='json')
    assert resp.status_code == 400
    assert 'building' in resp.data
    assert not Floor.objects.exists()


def test_can_create_floor_in_own_building(two_hotels):
    a, _ = two_hotels
    own = Building.objects.create(property=a, name='Main', code='M1')
    resp = client_for(a).post('/api/v1/properties/floors/',
                              {'building': own.id, 'number': 1, 'name': 'Ground'},
                              format='json')
    assert resp.status_code == 201, resp.data


def test_cannot_move_building_to_other_hotel(two_hotels):
    a, b = two_hotels
    own = Building.objects.create(property=a, name='Main', code='M1')
    resp = client_for(a).patch(f'/api/v1/properties/buildings/{own.id}/',
                               {'property': b.id, 'name': 'Renamed'}, format='json')
    assert resp.status_code == 200
    own.refresh_from_db()
    assert own.property == a
    assert own.name == 'Renamed'


def test_superuser_is_not_restricted(two_hotels):
    a, b = two_hotels
    foreign = Building.objects.create(property=b, name='Villa', code='V1')
    root = User.objects.create_superuser(email='root@example.com', password='x-pass-123')
    root.assigned_property = a
    root.save()
    c = APIClient()
    c.force_authenticate(user=root)
    resp = c.post('/api/v1/properties/floors/',
                  {'building': foreign.id, 'number': 2, 'name': 'First'}, format='json')
    assert resp.status_code == 201, resp.data


def test_inferred_paths():
    from apps.frontdesk.models import CheckIn
    from apps.accounts.models import StaffProfile
    assert property_path(Floor) == 'building__property'
    assert property_path(CheckIn) == 'reservation__hotel'
    assert property_path(StaffProfile) == 'user__assigned_property'
    assert property_path(Guest) == 'home_property'
