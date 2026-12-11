"""
Deep guest isolation: every guest endpoint and verb, edge cases and data
integrity, across two properties.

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

P1_RAW = [
    {'first_name': 'James', 'last_name': 'Hartley', 'email': 'j.hartley@test.com', 'phone': '0712001001', 'nationality': 'British', 'gender': 'M', 'id_type': 'passport', 'id_number': 'GB10001001', 'city': 'London', 'country': 'United Kingdom'},
    {'first_name': 'Amina', 'last_name': 'Osei', 'email': 'a.osei@test.com', 'phone': '0712001002', 'nationality': 'Ghanaian', 'gender': 'F', 'id_type': 'national_id', 'id_number': 'GH10001002', 'city': 'Accra', 'country': 'Ghana'},
    {'first_name': 'Carlos', 'last_name': 'Mendes', 'email': 'c.mendes@test.com', 'phone': '0712001003', 'nationality': 'Brazilian', 'gender': 'M', 'id_type': 'passport', 'id_number': 'BR10001003', 'city': 'Sao Paulo', 'country': 'Brazil'},
    {'first_name': 'Yuki', 'last_name': 'Tanaka', 'email': 'y.tanaka@test.com', 'phone': '0712001004', 'nationality': 'Japanese', 'gender': 'F', 'id_type': 'passport', 'id_number': 'JP10001004', 'city': 'Tokyo', 'country': 'Japan'},
    {'first_name': 'Erik', 'last_name': 'Hansen', 'email': 'e.hansen@test.com', 'phone': '0712001005', 'nationality': 'Danish', 'gender': 'M', 'id_type': 'passport', 'id_number': 'DK10001005', 'city': 'Copenhagen', 'country': 'Denmark'},
]
P2_RAW = [
    {'first_name': 'Fatima', 'last_name': 'Rashidi', 'email': 'f.rashidi@test.com', 'phone': '0723002001', 'nationality': 'Emirati', 'gender': 'F', 'id_type': 'passport', 'id_number': 'AE20002001', 'city': 'Dubai', 'country': 'UAE'},
    {'first_name': 'Mohammed', 'last_name': 'Yusuf', 'email': 'm.yusuf@test.com', 'phone': '0723002002', 'nationality': 'Nigerian', 'gender': 'M', 'id_type': 'national_id', 'id_number': 'NG20002002', 'city': 'Lagos', 'country': 'Nigeria'},
    {'first_name': 'Sofia', 'last_name': 'Ramirez', 'email': 's.ramirez@test.com', 'phone': '0723002003', 'nationality': 'Mexican', 'gender': 'F', 'id_type': 'passport', 'id_number': 'MX20002003', 'city': 'Mexico City', 'country': 'Mexico'},
    {'first_name': 'Liam', 'last_name': 'Murphy', 'email': 'l.murphy@test.com', 'phone': '0723002004', 'nationality': 'Irish', 'gender': 'M', 'id_type': 'passport', 'id_number': 'IE20002004', 'city': 'Dublin', 'country': 'Ireland'},
    {'first_name': 'Priya', 'last_name': 'Sharma', 'email': 'p.sharma@test.com', 'phone': '0723002005', 'nationality': 'Indian', 'gender': 'F', 'id_type': 'passport', 'id_number': 'IN20002005', 'city': 'Mumbai', 'country': 'India'},
]


def make_client(prop, role):
    user = User.objects.create_user(
        email=f'{role.lower()}-{uuid.uuid4().hex[:8]}@example.com', password='x-pass-123',
        first_name='T', last_name=role, role=role, assigned_property=prop,
    )
    c = APIClient()
    c.force_authenticate(user)
    return c


def ids_of(resp):
    data = resp.data
    rows = data.get('results', data) if isinstance(data, dict) else data
    return [g['id'] for g in rows]


@pytest.fixture
def w(db):
    p1 = Property.objects.create(name='Grand Hotel Demo', code='DEEP1')
    p2 = Property.objects.create(name='Lukman', code='DEEP2')
    w = {
        'p1': p1, 'p2': p2,
        'FD': make_client(p1, 'FRONT_DESK'), 'FD2': make_client(p1, 'FRONT_DESK'),
        'MGR': make_client(p1, 'MANAGER'),
        'ADM': make_client(p2, 'ADMIN'), 'MN': make_client(p2, 'ADMIN'),
        'LMG': make_client(p2, 'MANAGER'),
    }
    w['p1_ids'], w['p2_ids'] = [], []
    for raw, client, out in ((P1_RAW, w['FD'], w['p1_ids']), (P2_RAW, w['ADM'], w['p2_ids'])):
        for g in raw:
            r = client.post('/api/v1/guests/', g, format='json')
            assert r.status_code == 201, r.data
            out.append(r.data['id'])
    return w


# 1. List
@pytest.mark.parametrize('label,own,other', [
    ('FD', 'p1_ids', 'p2_ids'), ('FD2', 'p1_ids', 'p2_ids'), ('MGR', 'p1_ids', 'p2_ids'),
    ('ADM', 'p2_ids', 'p1_ids'), ('MN', 'p2_ids', 'p1_ids'), ('LMG', 'p2_ids', 'p1_ids'),
])
def test_list_shows_only_own_property(w, label, own, other):
    ids = ids_of(w[label].get('/api/v1/guests/'))
    assert all(i in ids for i in w[own])
    assert not any(i in ids for i in w[other])


# 2. Search
@pytest.mark.parametrize('label,query,should_find,should_miss', [
    ('FD', 'James', 'James', None),
    ('FD', 'Fatima', None, 'Fatima'),
    ('ADM', 'Fatima', 'Fatima', None),
    ('ADM', 'James', None, 'James'),
    ('FD', 'Sha', None, 'Sharma'),
    ('ADM', 'Han', None, 'Hansen'),
])
def test_search_is_isolated(w, label, query, should_find, should_miss):
    r = w[label].get(f'/api/v1/guests/search/?q={query}')
    names = [f"{g['first_name']} {g['last_name']}" for g in r.data.get('results', [])]
    if should_find:
        assert any(should_find in n for n in names), names
    if should_miss:
        assert not any(should_miss in n for n in names), names


def test_search_by_other_property_identifiers_finds_nothing(w):
    assert w['FD'].get(f"/api/v1/guests/search/?q={P2_RAW[0]['id_number']}").data.get('results', []) == []
    assert w['ADM'].get(f"/api/v1/guests/search/?q={P1_RAW[1]['phone']}").data.get('results', []) == []


# 3. Filtering & ordering
def test_filtering_and_ordering_stay_isolated(w):
    ids = ids_of(w['FD'].get('/api/v1/guests/?nationality=British'))
    assert ids and all(i in w['p1_ids'] for i in ids)
    assert ids_of(w['FD'].get('/api/v1/guests/?nationality=Nigerian')) == []
    ids = ids_of(w['ADM'].get('/api/v1/guests/?ordering=last_name'))
    assert ids and all(i in w['p2_ids'] for i in ids)


# 4. Detail cross-property -> 404
def test_detail_get_patch_delete_cross_property_404(w):
    for gid in w['p1_ids']:
        assert w['ADM'].get(f'/api/v1/guests/{gid}/').status_code == 404
        assert w['ADM'].patch(f'/api/v1/guests/{gid}/', {'city': 'HACKED'}, format='json').status_code == 404
    for gid in w['p2_ids']:
        assert w['FD'].get(f'/api/v1/guests/{gid}/').status_code == 404
        assert w['FD'].patch(f'/api/v1/guests/{gid}/', {'city': 'HACKED'}, format='json').status_code == 404
        assert w['MGR'].delete(f'/api/v1/guests/{gid}/').status_code == 404
    # 8. Data integrity: nothing was mutated or deleted
    assert Guest.objects.filter(id__in=w['p1_ids'] + w['p2_ids']).count() == 10
    assert not Guest.objects.filter(city='HACKED').exists()


# 5. Own-property CRUD still works
def test_own_property_crud_works(w):
    r = w['FD'].get(f"/api/v1/guests/{w['p1_ids'][0]}/")
    assert r.status_code == 200 and r.data['first_name'] == 'James'

    r = w['MGR'].patch(f"/api/v1/guests/{w['p1_ids'][2]}/", {'city': 'Rio de Janeiro'}, format='json')
    assert r.status_code == 200 and r.data['city'] == 'Rio de Janeiro'

    r = w['ADM'].patch(f"/api/v1/guests/{w['p2_ids'][1]}/", {'city': 'Abuja'}, format='json')
    assert r.status_code == 200 and r.data['city'] == 'Abuja'

    ids = ids_of(w['FD2'].get('/api/v1/guests/'))
    assert all(i in ids for i in w['p1_ids'])

    r = w['LMG'].post('/api/v1/guests/', {'first_name': 'Test', 'last_name': 'LMGCreate', 'phone': '0799999001'},
                      format='json')
    assert r.status_code == 201, r.data
    assert Guest.objects.get(id=r.data['id']).home_property == w['p2']
    assert r.data['id'] not in ids_of(w['FD'].get('/api/v1/guests/'))


# 6. Legacy create endpoint
def test_legacy_create_endpoint_tags_property(w):
    r = w['FD'].post('/api/v1/guests/create/', {'first_name': 'Legacy', 'last_name': 'Create', 'phone': '0799999002'},
                     format='json')
    assert r.status_code == 201, r.data
    new_id = Guest.objects.get(last_name='Create').id
    assert Guest.objects.get(id=new_id).home_property == w['p1']
    assert new_id not in ids_of(w['ADM'].get('/api/v1/guests/'))


# 7. Guest with NULL home_property is visible to no property
def test_null_property_guest_hidden_from_all_properties(w):
    orphan = Guest.objects.create(first_name='Orphan', last_name='NoProperty', phone='0799000999')
    assert orphan.id not in ids_of(w['FD'].get('/api/v1/guests/'))
    assert orphan.id not in ids_of(w['ADM'].get('/api/v1/guests/'))
    assert w['FD'].get(f'/api/v1/guests/{orphan.id}/').status_code == 404
    assert w['ADM'].patch(f'/api/v1/guests/{orphan.id}/', {'city': 'HACKED'}, format='json').status_code == 404
    orphan.refresh_from_db()
    assert orphan.city != 'HACKED'


# 9. Pagination
def test_second_page_is_isolated(w):
    r = w['FD'].get('/api/v1/guests/?page_size=2&page=2')
    assert r.status_code in (200, 404)
    if r.status_code == 200:
        assert not any(i in w['p2_ids'] for i in ids_of(r))
