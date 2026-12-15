"""
Check-in / check-out with the reservation ID in the URL (used by the mobile app)
must follow the same rules as the main endpoints: folio opened and charged on
check-in, cleaning task and folio handling on check-out, property scoping.
"""
import pytest

from apps.billing.models import Folio, FolioCharge
from apps.frontdesk.models import CheckIn, CheckOut
from apps.housekeeping.models import HousekeepingTask
from apps.reservations.models import Reservation

from tests.test_fixes_billing_frontdesk_pos import make_hotel, client_for

from apps.billing.payments import take_payment


@pytest.fixture
def a(db):
    return make_hotel('AAA')


@pytest.fixture
def b(db):
    return make_hotel('BBB')


def test_check_in_by_reservation_opens_and_charges_folio(a):
    c, _ = client_for(a['hotel'], 'desk@a.example.com', 'FRONT_DESK')
    resp = c.post(f"/api/v1/frontdesk/check-in/{a['res'].id}/", {'room_id': a['room'].id}, format='json')
    assert resp.status_code == 201, resp.data
    a['res'].refresh_from_db(); a['room'].refresh_from_db()
    assert a['res'].status == 'CHECKED_IN'
    assert a['room'].status == 'OC'
    folio = Folio.objects.get(reservation=a['res'])
    assert FolioCharge.objects.filter(folio=folio).exists()
    assert resp.data['folio_id'] == folio.id


def test_check_in_by_reservation_other_property_rejected(a, b):
    c, _ = client_for(a['hotel'], 'desk@a.example.com', 'FRONT_DESK')
    resp = c.post(f"/api/v1/frontdesk/check-in/{b['res'].id}/", {'room_id': a['room'].id}, format='json')
    assert resp.status_code in (400, 404)
    b['res'].refresh_from_db()
    assert b['res'].status == 'CONFIRMED'


def test_check_out_by_reservation_creates_cleaning_task(a):
    c, _ = client_for(a['hotel'], 'desk@a.example.com', 'FRONT_DESK')
    assert c.post(f"/api/v1/frontdesk/check-in/{a['res'].id}/", {'room_id': a['room'].id},
                  format='json').status_code == 201
    # the first night is on the bill: it has to be paid first
    resp = c.post(f"/api/v1/frontdesk/check-out/{a['res'].id}/", {}, format='json')
    assert resp.status_code == 409 and resp.data['code'] == 'UNPAID_BALANCE'
    folio = Folio.objects.get(reservation=a['res'])
    take_payment(folio, amount=folio.balance, method='CASH')
    resp = c.post(f"/api/v1/frontdesk/check-out/{a['res'].id}/", {}, format='json')
    assert resp.status_code == 201, resp.data
    a['res'].refresh_from_db(); a['room'].refresh_from_db()
    assert a['res'].status == 'CHECKED_OUT'
    assert a['room'].status == 'VD'
    assert HousekeepingTask.objects.filter(room=a['room']).exists()
    again = c.post(f"/api/v1/frontdesk/check-out/{a['res'].id}/", {}, format='json')
    assert again.status_code == 400


def test_check_out_by_reservation_other_property_not_found(a, b):
    CheckIn.objects.create(reservation=b['res'], room=b['room'], guest=b['guest'],
                           expected_check_out=b['res'].check_out_date, registration_number='REG-B')
    Reservation.objects.filter(pk=b['res'].pk).update(status='CHECKED_IN')
    c, _ = client_for(a['hotel'], 'desk@a.example.com', 'FRONT_DESK')
    resp = c.post(f"/api/v1/frontdesk/check-out/{b['res'].id}/", {}, format='json')
    assert resp.status_code == 404
    assert not CheckOut.objects.exists()


@pytest.mark.parametrize('role,allowed', [('MAINTENANCE', True), ('HOUSEKEEPING', True),
                                          ('ACCOUNTANT', False), ('POS_STAFF', False)])
def test_room_list_access_by_role(a, role, allowed):
    """Maintenance staff report issues by room, so they may list rooms (read-only)."""
    c, _ = client_for(a['hotel'], f'{role.lower()}@a.example.com', role)
    resp = c.get('/api/v1/rooms/')
    assert (resp.status_code == 200) is allowed
    if allowed and role == 'MAINTENANCE':
        assert c.post('/api/v1/rooms/create/', {'room_number': '999'}, format='json').status_code == 403
