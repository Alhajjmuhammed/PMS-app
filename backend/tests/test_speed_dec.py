"""Lists stay quick as a hotel grows, and the guest report works out nights stayed."""
from datetime import date, timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.billing.models import Folio, Payment
from apps.frontdesk.models import CheckIn
from apps.guests.models import Guest
from apps.housekeeping.models import HousekeepingTask
from apps.properties.models import Property
from apps.reservations.models import Reservation, ReservationRoom
from apps.rooms.models import Room, RoomType

TODAY = date.today()


@pytest.fixture
def hotel():
    return Property.objects.create(name='Speed Hotel', code='SPD', total_rooms=50,
                                   address='1 Road', city='Dar', country='TZ')


@pytest.fixture
def client(hotel):
    user = User.objects.create_user(email='speed@hotel.test', password='a-long-pass-123',
                                    first_name='Ann', last_name='Lee', role='ADMIN',
                                    assigned_property=hotel)
    api = APIClient()
    api.force_authenticate(user)
    api.user = user
    return api


def add_bookings(hotel, user, start, count, status='CHECKED_IN', nights=3):
    room_type = RoomType.objects.get_or_create(hotel=hotel, code='STD',
                                               defaults={'name': 'Standard', 'base_rate': 100})[0]
    for n in range(start, start + count):
        room = Room.objects.create(hotel=hotel, room_type=room_type, room_number=str(n), status='VC')
        guest = Guest.objects.create(first_name=f'G{n}', last_name='Test', home_property=hotel)
        arrival = TODAY - timedelta(days=nights)
        booking = Reservation.objects.create(
            confirmation_number=f'SPD{n}', hotel=hotel, guest=guest, status=status,
            check_in_date=arrival, check_out_date=arrival + timedelta(days=nights),
            created_by=user, total_amount=300)
        ReservationRoom.objects.create(reservation=booking, room_type=room_type, room=room)
        CheckIn.objects.create(reservation=booking, room=room, guest=guest, checked_in_by=user,
                               expected_check_out=TODAY, registration_number=f'REG{n}')
        folio = Folio.objects.create(folio_number=f'FOL{n}', reservation=booking, guest=guest)
        Payment.objects.create(payment_number=f'PAY{n}', folio=folio, amount=10,
                               payment_method='CASH', received_by=user)
        HousekeepingTask.objects.create(room=room, task_type='CLEANING', scheduled_date=TODAY,
                                        assigned_to=user, created_by=user)


@pytest.mark.parametrize('path', [
    'frontdesk/in-house/', 'frontdesk/departures/', 'reservations/', 'billing/folios/',
    'billing/payments/', 'guests/', 'rooms/available/', 'housekeeping/tasks/today/',
    'housekeeping/tasks/my-tasks/',
])
def test_more_rows_do_not_mean_more_queries(client, hotel, path):
    def queries():
        with CaptureQueriesContext(connection) as seen:
            response = client.get(f'/api/v1/{path}')
        assert response.status_code == 200, response.content
        rows = response.data['results'] if 'results' in response.data else response.data
        return len(seen), len(rows)

    add_bookings(hotel, client.user, 100, 2)
    queries()  # fills permission caches
    few, few_rows = queries()
    add_bookings(hotel, client.user, 200, 12)
    many, many_rows = queries()
    assert (few_rows, many_rows) == (2, 14)
    assert many == few


def test_guest_report_gives_average_nights(client, hotel):
    add_bookings(hotel, client.user, 100, 2, status='CHECKED_OUT', nights=2)
    add_bookings(hotel, client.user, 200, 2, status='CHECKED_OUT', nights=5)
    response = client.get('/api/v1/reports/guests/')
    assert response.status_code == 200
    assert response.data['avg_stay_duration'] == 3.5


def test_guest_report_without_departures(client):
    response = client.get('/api/v1/reports/guests/')
    assert response.status_code == 200
    assert response.data['avg_stay_duration'] == 0


def test_payments_come_in_pages(client, hotel):
    add_bookings(hotel, client.user, 100, 3)
    response = client.get('/api/v1/billing/payments/?page_size=2')
    assert response.data['count'] == 3
    assert len(response.data['results']) == 2


def test_folio_list_shows_first_booked_room(client, hotel):
    add_bookings(hotel, client.user, 100, 1)
    booking = Reservation.objects.get(confirmation_number='SPD100')
    extra = Room.objects.create(hotel=hotel, room_type=booking.rooms.first().room_type,
                                room_number='999')
    ReservationRoom.objects.create(reservation=booking, room_type=extra.room_type, room=extra)
    assert client.get('/api/v1/billing/folios/').data['results'][0]['room_number'] == '100'


def test_wrong_date_is_a_clear_message(client):
    assert client.get('/api/v1/rates/date-rates/date/not-a-date/').status_code == 400
    assert client.get(f'/api/v1/rates/date-rates/date/{TODAY}/').status_code == 200
