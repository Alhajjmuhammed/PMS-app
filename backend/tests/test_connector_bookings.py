"""
Booking rules that protect inventory and tag channel-connector bookings
(e.g. the JamboGo connector account).
"""
from datetime import date, timedelta

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.channels.models import Channel
from apps.properties.models import Property
from apps.reservations.models import Reservation, ReservationRoom
from apps.reservations.services import AvailabilityService
from apps.rooms.models import Room, RoomType

CREATE_URL = '/api/v1/reservations/create/'
AVAIL_URL = '/api/v1/reservations/check-availability/'


@pytest.fixture
def hotel():
    return Property.objects.create(name='Grand Plaza', code='GPH', total_rooms=2)


@pytest.fixture
def room_type(hotel):
    rt = RoomType.objects.create(hotel=hotel, name='Standard', code='STD',
                                 max_occupancy=2, base_rate=90)
    Room.objects.create(hotel=hotel, room_type=rt, room_number='001', status='VC', is_active=True)
    return rt


def make_client(hotel, email, role='MANAGER'):
    user = User.objects.create_user(email=email, password='x-pass-123', first_name='A',
                                    last_name='B', role=role, assigned_property=hotel)
    client = APIClient()
    client.force_authenticate(user=user)
    return client, user


def booking(room_type, check_in, nights=2, **extra):
    payload = {
        'room_type_id': room_type.id,
        'check_in_date': check_in.isoformat(),
        'check_out_date': (check_in + timedelta(days=nights)).isoformat(),
        'adults': 1,
        'guest_first_name': 'Test',
        'guest_last_name': 'Guest',
        'guest_email': 'guest@example.com',
        'guest_phone': '+255700000000',
    }
    payload.update(extra)
    return payload


@pytest.fixture
def stay():
    return date.today() + timedelta(days=10)


class TestNoOverbooking:
    def test_second_booking_for_last_room_is_rejected(self, hotel, room_type, stay):
        client, _ = make_client(hotel, 'desk@example.com')
        first = client.post(CREATE_URL, booking(room_type, stay), format='json')
        assert first.status_code == 201
        # Booking has no room number yet and is PENDING - it must still hold the room
        assert first.data['status'] == 'PENDING'

        second = client.post(CREATE_URL, booking(room_type, stay + timedelta(days=1)), format='json')
        assert second.status_code == 409
        assert second.data['code'] == 'NO_AVAILABILITY'
        assert Reservation.objects.count() == 1

    def test_non_overlapping_dates_are_allowed(self, hotel, room_type, stay):
        client, _ = make_client(hotel, 'desk@example.com')
        assert client.post(CREATE_URL, booking(room_type, stay), format='json').status_code == 201
        # Starts on the first booking's check-out day - no overlap
        nxt = client.post(CREATE_URL, booking(room_type, stay + timedelta(days=2)), format='json')
        assert nxt.status_code == 201

    def test_cancelled_booking_frees_the_room(self, hotel, room_type, stay):
        client, _ = make_client(hotel, 'desk@example.com')
        first = client.post(CREATE_URL, booking(room_type, stay), format='json')
        Reservation.objects.filter(pk=first.data['id']).update(status='CANCELLED')
        assert client.post(CREATE_URL, booking(room_type, stay), format='json').status_code == 201

    def test_room_type_without_rooms_cannot_be_sold(self, hotel, stay):
        empty = RoomType.objects.create(hotel=hotel, name='Deluxe', code='DLX',
                                        max_occupancy=2, base_rate=160)
        client, _ = make_client(hotel, 'desk@example.com')
        resp = client.post(CREATE_URL, booking(empty, stay), format='json')
        assert resp.status_code == 409

    def test_room_type_of_other_property_is_not_found(self, hotel, room_type, stay):
        other = Property.objects.create(name='Other', code='OTH', total_rooms=1)
        client, _ = make_client(other, 'other@example.com')
        resp = client.post(CREATE_URL, booking(room_type, stay), format='json')
        assert resp.status_code == 404

    def test_availability_check_agrees_with_create(self, hotel, room_type, stay):
        client, _ = make_client(hotel, 'desk@example.com')
        query = {'property_id': hotel.id, 'room_type_id': room_type.id,
                 'check_in_date': stay.isoformat(),
                 'check_out_date': (stay + timedelta(days=2)).isoformat()}
        assert client.post(AVAIL_URL, query, format='json').data['available'] is True
        client.post(CREATE_URL, booking(room_type, stay), format='json')
        after = client.post(AVAIL_URL, query, format='json').data
        assert after['available'] is False
        assert after['count'] == 0

    def test_dirty_room_today_is_still_sellable_for_future(self, hotel, room_type, stay):
        Room.objects.filter(room_type=room_type).update(status='VD')
        free = AvailabilityService.room_type_free_count(
            hotel.id, room_type.id, stay, stay + timedelta(days=2))
        assert free == 1

    def test_out_of_order_room_is_not_sold(self, hotel, room_type, stay):
        Room.objects.filter(room_type=room_type).update(status='OOO')
        free = AvailabilityService.room_type_free_count(
            hotel.id, room_type.id, stay, stay + timedelta(days=2))
        assert free == 0


class TestConnectorBookings:
    @pytest.fixture
    def connector(self, hotel):
        client, user = make_client(hotel, 'pms-connector@jambogo.africa')
        channel = Channel.objects.create(name='JamboGo', code='JAMBOGO', channel_type='OTA',
                                         connector_user=user)
        return client, channel

    def test_connector_booking_is_tagged(self, hotel, room_type, stay, connector):
        client, channel = connector
        resp = client.post(CREATE_URL, booking(room_type, stay, external_id='JG-1001'), format='json')
        assert resp.status_code == 201
        assert resp.data['source'] == 'OTA'
        assert resp.data['channel'] == channel.id
        assert resp.data['channel_name'] == 'JamboGo'
        assert resp.data['external_id'] == 'JG-1001'
        res = Reservation.objects.get(pk=resp.data['id'])
        assert 'JamboGo' in res.internal_notes

    def test_alternative_reference_field_names(self, hotel, room_type, stay, connector):
        client, _ = connector
        resp = client.post(CREATE_URL, booking(room_type, stay, booking_reference='JG-2002'),
                           format='json')
        assert resp.data['external_id'] == 'JG-2002'

    def test_retry_returns_same_booking(self, hotel, room_type, stay, connector):
        client, _ = connector
        first = client.post(CREATE_URL, booking(room_type, stay, external_id='JG-3003'), format='json')
        again = client.post(CREATE_URL, booking(room_type, stay, external_id='JG-3003'), format='json')
        assert first.status_code == 201
        assert again.status_code == 200
        assert again.data['id'] == first.data['id']
        assert Reservation.objects.count() == 1

    def test_front_desk_booking_is_not_tagged(self, hotel, room_type, stay, connector):
        client, _ = make_client(hotel, 'jane@example.com', role='FRONT_DESK')
        resp = client.post(CREATE_URL, booking(room_type, stay, source='PHONE'), format='json')
        assert resp.status_code == 201
        assert resp.data['source'] == 'PHONE'
        assert resp.data['channel'] is None

    def test_guest_matched_by_email_within_property_only(self, hotel, room_type, stay, connector):
        from apps.guests.models import Guest
        other = Property.objects.create(name='Other', code='OTH', total_rooms=1)
        Guest.objects.create(first_name='Elsewhere', last_name='X', phone='1',
                             email='guest@example.com', home_property=other)
        client, _ = connector
        r1 = client.post(CREATE_URL, booking(room_type, stay), format='json')
        r2 = client.post(CREATE_URL, booking(room_type, stay + timedelta(days=5)), format='json')
        assert r1.status_code == 201 and r2.status_code == 201
        # Same email at this hotel -> same guest; the other hotel's guest is not reused
        assert r1.data['guest']['id'] == r2.data['guest']['id']
        assert Guest.objects.get(pk=r1.data['guest']['id']).home_property == hotel
        assert ReservationRoom.objects.count() == 2


class TestDateChangeAvailability:
    def detail(self, pk):
        return f'/api/v1/reservations/{pk}/'

    def test_moving_onto_a_booked_night_is_rejected(self, hotel, room_type, stay):
        client, _ = make_client(hotel, 'desk@example.com')
        a = client.post(CREATE_URL, booking(room_type, stay), format='json').data
        b = client.post(CREATE_URL, booking(room_type, stay + timedelta(days=4)), format='json').data
        # Extend A so it overlaps B
        resp = client.patch(self.detail(a['id']), {
            'check_out_date': (stay + timedelta(days=5)).isoformat()}, format='json')
        assert resp.status_code == 409
        assert resp.data['code'] == 'NO_AVAILABILITY'
        res = Reservation.objects.get(pk=a['id'])
        assert res.check_out_date == stay + timedelta(days=2)  # unchanged
        assert b['id']

    def test_shifting_own_dates_does_not_block_itself(self, hotel, room_type, stay):
        client, _ = make_client(hotel, 'desk@example.com')
        a = client.post(CREATE_URL, booking(room_type, stay), format='json').data
        resp = client.patch(self.detail(a['id']), {
            'check_in_date': (stay + timedelta(days=1)).isoformat(),
            'check_out_date': (stay + timedelta(days=4)).isoformat()}, format='json')
        assert resp.status_code == 200

    def test_price_follows_new_nights(self, hotel, room_type, stay):
        client, user = make_client(hotel, 'desk@example.com')
        a = client.post(CREATE_URL, booking(room_type, stay, nights=2), format='json').data
        assert float(a['total_amount']) == 180.0
        client.patch(self.detail(a['id']), {
            'check_out_date': (stay + timedelta(days=3)).isoformat()}, format='json')
        res = Reservation.objects.get(pk=a['id'])
        assert float(res.total_amount) == 270.0
        assert float(res.rooms.first().total_rate) == 270.0
        assert res.modified_by == user

    def test_status_total_and_hotel_cannot_be_patched(self, hotel, room_type, stay):
        client, _ = make_client(hotel, 'desk@example.com')
        other = Property.objects.create(name='Other', code='OTH', total_rooms=1)
        a = client.post(CREATE_URL, booking(room_type, stay), format='json').data
        Reservation.objects.filter(pk=a['id']).update(status='CANCELLED')
        client.patch(self.detail(a['id']), {
            'status': 'CONFIRMED', 'total_amount': '1.00', 'hotel': other.id}, format='json')
        res = Reservation.objects.get(pk=a['id'])
        assert res.status == 'CANCELLED'
        assert float(res.total_amount) == 180.0
        assert res.hotel == hotel

    def test_checkout_before_checkin_is_rejected(self, hotel, room_type, stay):
        client, _ = make_client(hotel, 'desk@example.com')
        a = client.post(CREATE_URL, booking(room_type, stay), format='json').data
        resp = client.patch(self.detail(a['id']), {
            'check_out_date': (stay - timedelta(days=1)).isoformat()}, format='json')
        assert resp.status_code == 400

    def test_editing_notes_only_is_not_blocked(self, hotel, room_type, stay):
        client, _ = make_client(hotel, 'desk@example.com')
        a = client.post(CREATE_URL, booking(room_type, stay), format='json').data
        # Room becomes out of order - an edit that doesn't touch dates must still save
        Room.objects.filter(room_type=room_type).update(status='OOO')
        resp = client.patch(self.detail(a['id']), {'special_requests': 'Late arrival'}, format='json')
        assert resp.status_code == 200
