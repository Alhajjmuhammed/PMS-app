"""Small builders shared by the test_money_*.py files."""
from datetime import timedelta
from decimal import Decimal

from rest_framework.test import APIClient

from apps.accounts.models import CustomRole, User
from apps.billing.models import ChargeCode, Folio, FolioCharge
from apps.core.business_date import property_today
from apps.guests.models import Guest
from apps.properties.models import Property, TaxConfiguration
from apps.reservations.models import Reservation, ReservationRoom
from apps.rooms.models import Room, RoomType

D = Decimal


def make_hotel(code='HTL', rooms=3, tax=None, base_rate=100000):
    hotel = Property.objects.create(name=f'Hotel {code}', code=code, total_rooms=rooms,
                                    timezone='Africa/Dar_es_Salaam')
    rt = RoomType.objects.create(hotel=hotel, name='Standard', code='STD', max_occupancy=2, base_rate=base_rate)
    room_objs = [Room.objects.create(hotel=hotel, room_type=rt, room_number=str(101 + i), status='VC')
                 for i in range(rooms)]
    if tax:
        TaxConfiguration.objects.create(property=hotel, name='VAT', code=f'VAT-{code}', rate=D(tax),
                                        is_percentage=True, applies_to_room=True, applies_to_services=True)
    return {'hotel': hotel, 'rt': rt, 'rooms': room_objs, 'guest': make_guest(hotel), 'today': property_today(hotel)}


_n = [0]


def make_guest(hotel, **extra):
    _n[0] += 1
    return Guest.objects.create(first_name='Asha', last_name=f'G{_n[0]}', phone='1',
                                email=f'g{_n[0]}@{hotel.code.lower()}.example.com', home_property=hotel, **extra)


def user_for(hotel, role='MANAGER', perms=None):
    _n[0] += 1
    u = User.objects.create_user(email=f'u{_n[0]}@{hotel.code.lower()}.example.com', password='x-pass-123',
                                 first_name=role.title(), last_name='User', role=role, assigned_property=hotel)
    if perms is not None:
        u.custom_role = CustomRole.objects.create(property=hotel, name=f'Role {_n[0]}', base_role=role,
                                                  permissions=list(perms))
        u.save()
    return u


def client(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


def make_res(h, nights=2, start=0, status='CONFIRMED', rate=100000, rooms=(0,), guest=None, assign=True):
    """A reservation starting ``start`` days from today, with a folio when it is in house."""
    ci = h['today'] + timedelta(days=start)
    res = Reservation.objects.create(hotel=h['hotel'], guest=guest or h['guest'], status=status,
                                     check_in_date=ci, check_out_date=ci + timedelta(days=nights))
    for i in rooms:
        ReservationRoom.objects.create(reservation=res, room_type=h['rt'], rate_per_night=rate,
                                       total_rate=rate * nights, room=h['rooms'][i] if assign else None)
    return res


def make_folio(h, amount=None, res=None, guest=None, code='OTHER', category='OTHER'):
    _n[0] += 1
    folio = Folio.objects.create(folio_number=f'F-{_n[0]}', reservation=res,
                                 guest=guest or (res.guest if res else h['guest']))
    if amount:
        charge(folio, amount, code, category)
    return folio


def charge(folio, amount, code='OTHER', category='OTHER', **extra):
    cc, _ = ChargeCode.objects.get_or_create(code=code, defaults={'name': code.title(), 'category': category})
    return FolioCharge.objects.create(folio=folio, charge_code=cc, description=code.title(), quantity=1,
                                      unit_price=D(amount), **extra)


def pay_url(folio):
    return f'/api/v1/billing/folios/{folio.pk}/payments/'
