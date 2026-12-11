"""
Per-property guest isolation for every role at both properties.

(Formerly a script that ran against the developer database at import time;
now a normal pytest test with its own data.)
"""
import uuid

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.guests.models import Guest
from apps.properties.models import Property

User = get_user_model()

ROLES = ['FRONT_DESK', 'MANAGER', 'ACCOUNTANT', 'HOUSEKEEPING', 'MAINTENANCE', 'POS_STAFF', 'GUEST', 'ADMIN']


def make_client(prop, role):
    user = User.objects.create_user(
        email=f'{role.lower()}-{uuid.uuid4().hex[:8]}@example.com', password='x-pass-123',
        first_name='T', last_name=role, role=role, assigned_property=prop,
    )
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.fixture
def world(db):
    p1 = Property.objects.create(name='Grand Hotel Demo', code='ISO1')
    p2 = Property.objects.create(name='Lukman', code='ISO2')
    # Seed guests are created through the API so home_property tagging is tested too
    r1 = make_client(p1, 'FRONT_DESK').post(
        '/api/v1/guests/', {'first_name': 'Seed', 'last_name': 'GrandHotel', 'phone': '0799100001'}, format='json')
    assert r1.status_code == 201, r1.data
    r2 = make_client(p2, 'ADMIN').post(
        '/api/v1/guests/', {'first_name': 'Seed', 'last_name': 'Lukman', 'phone': '0799200002'}, format='json')
    assert r2.status_code == 201, r2.data
    g1, g2 = r1.data['id'], r2.data['id']
    assert Guest.objects.get(id=g1).home_property == p1
    assert Guest.objects.get(id=g2).home_property == p2
    return {'P1': (p1, g1, g2), 'P2': (p2, g2, g1)}


@pytest.mark.parametrize('prop_tag', ['P1', 'P2'])
@pytest.mark.parametrize('role', ROLES)
def test_role_cannot_see_or_delete_other_property_guest(world, role, prop_tag):
    prop, own, other = world[prop_tag]
    c = make_client(prop, role)

    r = c.get('/api/v1/guests/')
    if r.status_code == 200:
        data = r.data
        ids = [g['id'] for g in (data.get('results', data) if isinstance(data, dict) else data)]
        assert other not in ids
        assert own in ids
    else:
        assert r.status_code in (403, 404)

    assert c.get(f'/api/v1/guests/{other}/').status_code in (403, 404)
    assert c.delete(f'/api/v1/guests/{other}/').status_code in (403, 404, 405)
    assert Guest.objects.filter(id=other).exists()
