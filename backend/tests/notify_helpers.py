"""Small hotels for the notification, email and channel tests."""
from datetime import date, timedelta
from decimal import Decimal

from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.guests.models import Guest
from apps.properties.models import Property
from apps.reservations.models import Reservation, ReservationRoom
from apps.rooms.models import Room, RoomType


def make_hotel(code, **fields):
    hotel = Property.objects.create(**{
        'name': f'Hotel {code}', 'code': code, 'address': 'Beach Road 1', 'city': 'Dar es Salaam',
        'country': 'Tanzania', 'phone': '+255700000001', 'email': f'info@{code.lower()}.test',
        'currency': 'TZS', 'timezone': 'Africa/Dar_es_Salaam', **fields})
    room_type = RoomType.objects.create(hotel=hotel, name='Deluxe', code='DLX', max_occupancy=3, base_rate=100000)
    for number in ('101', '102'):
        Room.objects.create(hotel=hotel, room_type=room_type, room_number=f'{code}{number}', status='VC')
    return hotel, room_type


def person(hotel, email, role='MANAGER', **fields):
    return User.objects.create_user(email=email, password='x-pass-123', first_name=email.split('@')[0],
                                    last_name='Staff', role=role, assigned_property=hotel, **fields)


def client_of(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def make_booking(hotel, room_type, status='PENDING', email='guest@mail.test', start=10, nights=2, **fields):
    check_in = date.today() + timedelta(days=start)
    guest = Guest.objects.create(first_name='Asha', last_name='Juma', phone='+255711', email=email,
                                 home_property=hotel)
    reservation = Reservation.objects.create(
        hotel=hotel, guest=guest, status=status, check_in_date=check_in, adults=2,
        check_out_date=check_in + timedelta(days=nights), total_amount=Decimal(100000) * nights, **fields)
    ReservationRoom.objects.create(reservation=reservation, room_type=room_type, rate_per_night=100000,
                                   total_rate=100000 * nights)
    return reservation
