"""
Guest ID type / number (and the check-in's ID expiry and registration card) are shown
only to people with guests.documents (owner decision, Dec 2026; api/guest_id.py).
Without it: absent from every answer, no search by ID number, edits never change them,
the ID can still be entered when a guest is created or checked in.
"""
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import CustomRole, User
from apps.frontdesk.models import CheckIn
from tests.test_fixes_billing_frontdesk_pos import make_hotel

ID_KEYS = ('id_type', 'id_number', 'id_expiry', 'id_issuing_country', 'passport_number', 'registration_card')
SEES_ID = ('ADMIN', 'MANAGER', 'FRONT_DESK')


@pytest.fixture
def h(db):
    data = make_hotel('GID')
    g = data['guest']
    g.id_type, g.id_number = 'passport', 'PX998877'
    g.save()
    return data


def _user(hotel, email, role, **extra):
    return User.objects.create_user(email=email, password='x-pass-123', first_name='A', last_name='B',
                                    role=role, assigned_property=hotel, **extra)


def _client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def _role(h, role):
    return _client(_user(h['hotel'], f'{role.lower()}@gid.test', role))


def _desk_without_documents(h, email='nodoc@gid.test'):
    """Front-desk-like custom role that can edit guests and check in, but not see IDs."""
    cr = CustomRole.objects.create(property=h['hotel'], name='Desk (no ID)', base_role='FRONT_DESK', permissions=[
        'rooms.view', 'reservations.view', 'guests.view', 'guests.edit',
        'frontdesk.view', 'frontdesk.checkin'])
    return _client(_user(h['hotel'], email, 'FRONT_DESK', custom_role=cr))


def _no_id(d):
    return not any(k in d for k in ID_KEYS)


# ── reading ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('role', SEES_ID)
def test_roles_with_documents_see_id_everywhere(h, role):
    c = _role(h, role)
    gid = h['guest'].pk
    lst = c.get('/api/v1/guests/')
    assert lst.status_code == 200
    row = next(r for r in lst.data['results'] if r['id'] == gid)
    assert row['id_type'] == 'passport' and row['id_number'] == 'PX998877'
    det = c.get(f'/api/v1/guests/{gid}/')
    assert det.data['id_number'] == 'PX998877'
    found = c.get('/api/v1/guests/search/?q=Ann')
    assert found.data['results'][0]['id_number'] == 'PX998877'


def test_accountant_sees_guests_but_not_their_id(h):
    c = _role(h, 'ACCOUNTANT')
    gid = h['guest'].pk
    lst = c.get('/api/v1/guests/')
    assert lst.status_code == 200
    row = next(r for r in lst.data['results'] if r['id'] == gid)
    assert row['first_name'] == 'Ann' and _no_id(row)
    det = c.get(f'/api/v1/guests/{gid}/')
    assert det.status_code == 200 and _no_id(det.data)
    found = c.get('/api/v1/guests/search/?q=Ann')
    assert found.data['results'] and all(_no_id(r) for r in found.data['results'])
    assert b'PX998877' not in lst.content + det.content + found.content


@pytest.mark.parametrize('role', ('HOUSEKEEPING', 'MAINTENANCE', 'POS_STAFF'))
def test_roles_without_guests_view_get_nothing(h, role):
    c = _role(h, role)
    assert c.get('/api/v1/guests/').status_code == 403
    assert c.get(f'/api/v1/guests/{h["guest"].pk}/').status_code == 403
    assert c.get('/api/v1/frontdesk/check-ins/').status_code == 403


def test_search_by_id_number_needs_documents(h):
    acc = _role(h, 'ACCOUNTANT')
    assert acc.get('/api/v1/guests/?search=PX998877').data['results'] == []
    # other search fields still work for him
    assert len(acc.get('/api/v1/guests/?search=Ann').data['results']) == 1
    desk = _role(h, 'FRONT_DESK')
    assert [r['id'] for r in desk.get('/api/v1/guests/?search=PX998877').data['results']] == [h['guest'].pk]


def test_reservation_nested_guest_never_carries_id(h):
    for role in ('FRONT_DESK', 'ACCOUNTANT'):
        resp = _role(h, role).get(f'/api/v1/reservations/{h["res"].pk}/')
        assert resp.status_code == 200
        assert _no_id(resp.data['guest'])


# ── writing a guest ───────────────────────────────────────────────────────────

def test_edit_without_documents_never_wipes_id(h):
    c = _desk_without_documents(h)
    gid = h['guest'].pk
    resp = c.patch(f'/api/v1/guests/{gid}/', {'first_name': 'Anna', 'id_type': '', 'id_number': ''}, format='json')
    assert resp.status_code == 200, resp.data
    assert _no_id(resp.data)
    resp = c.put(f'/api/v1/guests/{gid}/', {
        'first_name': 'Anne', 'last_name': 'GID', 'phone': '1', 'email': 'ann@gid.example.com',
        'id_type': 'national_id', 'id_number': 'x'}, format='json')
    assert resp.status_code == 200, resp.data
    assert _no_id(resp.data)
    g = h['guest']
    g.refresh_from_db()
    assert g.first_name == 'Anne'
    assert (g.id_type, g.id_number) == ('passport', 'PX998877')


def test_edit_with_documents_changes_id(h):
    c = _role(h, 'FRONT_DESK')
    gid = h['guest'].pk
    resp = c.patch(f'/api/v1/guests/{gid}/', {'id_type': 'national_id', 'id_number': 'NID12345'}, format='json')
    assert resp.status_code == 200, resp.data
    assert resp.data['id_number'] == 'NID12345'
    h['guest'].refresh_from_db()
    assert (h['guest'].id_type, h['guest'].id_number) == ('national_id', 'NID12345')
    # and may clear it
    c.patch(f'/api/v1/guests/{gid}/', {'id_number': ''}, format='json')
    h['guest'].refresh_from_db()
    assert h['guest'].id_number == ''


@pytest.mark.parametrize('url', ('/api/v1/guests/', '/api/v1/guests/create/'))
def test_create_without_documents_records_id_but_does_not_echo_it(h, url):
    c = _desk_without_documents(h)
    resp = c.post(url, {'first_name': 'Bob', 'last_name': 'Stone', 'phone': '0712345678',
                        'id_type': 'passport', 'id_number': 'NEW123456'}, format='json')
    assert resp.status_code == 201, resp.data
    assert _no_id(resp.data)
    from apps.guests.models import Guest
    assert Guest.objects.get(pk=resp.data['id']).id_number == 'NEW123456'


def test_create_with_documents_echoes_id(h):
    resp = _role(h, 'FRONT_DESK').post('/api/v1/guests/', {
        'first_name': 'Bob', 'last_name': 'Stone', 'phone': '0712345678',
        'id_type': 'passport', 'id_number': 'NEW123456'}, format='json')
    assert resp.status_code == 201, resp.data
    assert resp.data['id_number'] == 'NEW123456'


# ── check-in records ──────────────────────────────────────────────────────────

def _check_in_payload(h, **extra):
    return {'reservation': h['res'].id, 'room': h['room'].id, 'guest': h['guest'].id,
            'expected_check_out': h['res'].check_out_date.isoformat(), **extra}


def test_check_in_without_documents_records_id_but_hides_it(h):
    c = _desk_without_documents(h)
    resp = c.post('/api/v1/frontdesk/check-ins/', _check_in_payload(
        h, id_type='passport', id_number='CI555555', id_expiry='2030-01-01'), format='json')
    assert resp.status_code == 201, resp.data
    assert _no_id(resp.data)
    ci = CheckIn.objects.get(pk=resp.data['id'])
    assert (ci.id_type, ci.id_number, str(ci.id_expiry)) == ('passport', 'CI555555', '2030-01-01')

    for url in ('/api/v1/frontdesk/check-ins/', '/api/v1/frontdesk/check-ins/today/'):
        rows = c.get(url).data
        rows = rows['results'] if isinstance(rows, dict) else rows
        assert rows and all(_no_id(r) for r in rows)
    det = c.get(f'/api/v1/frontdesk/check-ins/{ci.pk}/')
    assert det.status_code == 200 and _no_id(det.data)
    assert b'CI555555' not in det.content

    # an edit does not change (or wipe) it
    resp = c.patch(f'/api/v1/frontdesk/check-ins/{ci.pk}/', {
        'notes': 'late arrival', 'id_type': '', 'id_number': '', 'id_expiry': None}, format='json')
    assert resp.status_code == 200, resp.data
    assert _no_id(resp.data)
    ci.refresh_from_db()
    assert ci.notes == 'late arrival'
    assert (ci.id_type, ci.id_number, str(ci.id_expiry)) == ('passport', 'CI555555', '2030-01-01')


def test_check_in_with_documents_shows_and_edits_id(h):
    c = _role(h, 'FRONT_DESK')
    resp = c.post('/api/v1/frontdesk/check-ins/', _check_in_payload(
        h, id_type='passport', id_number='CI555555'), format='json')
    assert resp.status_code == 201, resp.data
    assert resp.data['id_number'] == 'CI555555' and 'registration_card' in resp.data
    pk = resp.data['id']
    assert c.get(f'/api/v1/frontdesk/check-ins/{pk}/').data['id_number'] == 'CI555555'
    resp = c.patch(f'/api/v1/frontdesk/check-ins/{pk}/', {'id_number': 'CI666666'}, format='json')
    assert resp.status_code == 200 and resp.data['id_number'] == 'CI666666'
    assert CheckIn.objects.get(pk=pk).id_number == 'CI666666'


def test_id_documents_endpoints_still_need_documents(h):
    acc = _role(h, 'ACCOUNTANT')
    assert acc.get(f'/api/v1/guests/{h["guest"].pk}/documents/').status_code == 403
    assert acc.get('/api/v1/guests/documents/').status_code == 403


def test_serializer_without_request_hides_id(h):
    """Fail closed: a serializer used without a request in its context shows no ID."""
    from api.v1.guests.serializers import GuestSerializer
    assert _no_id(GuestSerializer(h['guest']).data)
