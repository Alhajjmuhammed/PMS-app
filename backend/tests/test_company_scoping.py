"""
Companies are global records (no property FK). A property may only change or
delete a company that is used by its own records exclusively; one shared with
another property can only be changed by a global admin.
"""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.guests.models import Company, Guest
from apps.properties.models import Property

User = get_user_model()


def _client(prop, email, role):
    user = User.objects.create_user(email=email, password='x-pass-123', role=role, assigned_property=prop)
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.fixture
def s(db):
    a = Property.objects.create(name='Hotel A', code='COA')
    b = Property.objects.create(name='Hotel B', code='COB')
    shared = Company.objects.create(name='Shared Corp', code='SHARED')
    own_a = Company.objects.create(name='A Corp', code='ACORP')
    Guest.objects.create(first_name='G', last_name='A', phone='1', home_property=a, company=shared)
    Guest.objects.create(first_name='G', last_name='B', phone='2', home_property=b, company=shared)
    Guest.objects.create(first_name='G', last_name='A2', phone='3', home_property=a, company=own_a)
    return {'a': a, 'b': b, 'shared': shared, 'own_a': own_a,
            'mgr_a': _client(a, 'mgr@a.example.com', 'MANAGER'),
            'mgr_b': _client(b, 'mgr@b.example.com', 'MANAGER'),
            'desk_a': _client(a, 'desk@a.example.com', 'FRONT_DESK')}


def test_shared_company_cannot_be_edited_or_deleted_by_one_property(s):
    url = f"/api/v1/guests/companies/{s['shared'].id}/"
    assert s['mgr_a'].patch(url, {'name': 'Hijacked'}, format='json').status_code == 403
    assert s['mgr_a'].delete(url).status_code == 403
    s['shared'].refresh_from_db()
    assert s['shared'].name == 'Shared Corp'


def test_company_used_only_by_own_property_is_editable(s):
    resp = s['mgr_a'].patch(f"/api/v1/guests/companies/{s['own_a'].id}/", {'name': 'A Corp Ltd'}, format='json')
    assert resp.status_code == 200, resp.data


def test_other_property_cannot_see_exclusive_company(s):
    url = f"/api/v1/guests/companies/{s['own_a'].id}/"
    assert s['mgr_b'].get(url).status_code == 404
    assert s['mgr_b'].patch(url, {'name': 'x'}, format='json').status_code == 404


def test_front_desk_cannot_edit_companies(s):
    resp = s['desk_a'].patch(f"/api/v1/guests/companies/{s['own_a'].id}/", {'name': 'x'}, format='json')
    assert resp.status_code == 403
