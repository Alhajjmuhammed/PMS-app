import pytest
from datetime import date
from rest_framework.test import APIClient
from apps.accounts.models import User
from apps.properties.models import Property


@pytest.fixture
def client_user(db):
    prop = Property.objects.create(name='Smoke Hotel', code='SMK')
    user = User.objects.create_user(email='smoke@x.com', password='x', first_name='S', last_name='M',
                                    role='MANAGER', assigned_property=prop)
    c = APIClient(); c.force_authenticate(user)
    return c, prop


@pytest.mark.django_db
def test_active_amenities_list_works(client_user):
    c, _ = client_user
    assert c.get('/api/v1/rooms/amenities/active/').status_code == 200


@pytest.mark.django_db
def test_type_amenities_list_works(client_user):
    c, _ = client_user
    assert c.get('/api/v1/rooms/type-amenities/').status_code == 200


@pytest.mark.django_db
def test_availability_calendar_defaults_and_scoping(client_user):
    c, prop = client_user
    other = Property.objects.create(name='Other', code='OTH')
    r = c.get('/api/v1/reservations/availability-calendar/', {'hotel_id': other.id})
    assert r.status_code == 200
    assert r.data['start_date'] == date.today().isoformat()
    r = c.get('/api/v1/reservations/availability-calendar/', {'start_date': '2027-01-10', 'end_date': '2027-01-01'})
    assert r.status_code == 400
