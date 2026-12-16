"""A guest without a booking: price, room, booking, bill and payment in one request, or nothing."""
from datetime import timedelta
from decimal import Decimal as D

import pytest

from apps.billing.exchange import set_rate
from apps.billing.models import Folio, FolioCharge, Payment
from apps.frontdesk.models import CheckIn, WalkIn
from apps.guests.models import Guest
from apps.rates.models import DateRate, RatePlan, RoomRate, Season
from apps.reservations.models import Reservation
from apps.rooms.models import Room, RoomType
from tests.money_helpers import client, make_hotel, make_res, user_for

pytestmark = pytest.mark.django_db
URL = '/api/v1/frontdesk/walk-ins/check-in/'
JUMA = {'first_name': 'Juma', 'last_name': 'Ali', 'phone': '0712 345 678'}


@pytest.fixture
def h():
    return make_hotel(tax='18')


@pytest.fixture
def c(h):
    return client(user_for(h['hotel']))


def press(c, h, **body):
    return c.post(URL, {'guest': JUMA, 'room_id': h['rooms'][0].pk, 'nights': 2, 'adults': 2, **body}, format='json')


def nothing_happened():
    return not any(m.objects.exists() for m in (Reservation, CheckIn, WalkIn, Folio, Payment)) and not (
        Guest.objects.filter(first_name='Juma').exists()) and not Room.objects.exclude(fo_status='VACANT').exists()


def test_everything_at_once(h, c):
    offer = c.get(URL, {'nights': 2, 'adults': 2}).data
    row = offer['types'][0]
    assert row['price'] | {'nights': 0} == {'nights': 0, 'subtotal': '200000.00', 'tax': '36000.00', 'total': '236000.00'}
    assert (row['free'], [r['room_number'] for r in row['rooms']]) == (3, ['101', '102', '103'])
    r = press(c, h, expected_total=row['price']['total'], id_type='PASSPORT', id_number='AB123456',
              payment={'amount': '236000', 'payment_method': 'CASH'})
    assert r.status_code == 201, r.data
    res = Reservation.objects.get()
    assert (res.status, res.source, res.guest.first_name, res.guest.home_property) == (
        'CHECKED_IN', 'WALK_IN', 'Juma', h['hotel'])
    assert (res.check_in_date, res.check_out_date, res.total_amount) == (
        h['today'], h['today'] + timedelta(2), D('200000'))
    folio = Folio.objects.get()
    assert (folio.total_charges, folio.total_taxes, folio.total_payments) == (D('100000'), D('18000'), D('236000'))
    assert r.data['folio_id'] == folio.pk and r.data['room_number'] == '101'
    stay = CheckIn.objects.get()
    assert stay.room.status == 'OC' and (stay.id_type, res.guest.id_number) == ('PASSPORT', 'AB123456')
    walk = WalkIn.objects.get()
    assert walk.is_converted and walk.reservation == res


def test_the_price_is_that_of_every_night(h, c):
    """Season, weekday and single-day prices count as for every booking."""
    plan = RatePlan.objects.create(property=h['hotel'], name='BAR', code='BAR')
    high = Season.objects.create(property=h['hotel'], name='High', start_date=h['today'],
                                 end_date=h['today'] + timedelta(1))
    RoomRate.objects.create(rate_plan=plan, room_type=h['rt'], single_rate=80000, double_rate=90000)
    RoomRate.objects.create(rate_plan=plan, room_type=h['rt'], season=high, single_rate=120000, double_rate=150000)
    DateRate.objects.create(room_type=h['rt'], date=h['today'] + timedelta(1), rate=200000)
    r = press(c, h, nights=3)
    assert r.status_code == 201, r.data
    assert Reservation.objects.get().total_amount == 150000 + 200000 + 90000
    assert FolioCharge.objects.get().unit_price == 150000


def test_price_changed_meanwhile(h, c):
    r = press(c, h, expected_total='200000')
    assert r.status_code == 409 and r.data['code'] == 'PRICE_CHANGED' and r.data['total'] == '236000.00'
    assert nothing_happened()


def test_agreed_price(h, c):
    offer = c.get(URL, {'nights': 2, 'adults': 2, 'rate': '80000'}).data['types'][0]['price']
    assert offer['total'] == '188800.00'
    assert press(c, h, rate='80000', expected_total=offer['total']).status_code == 201
    assert FolioCharge.objects.get().unit_price == 80000
    assert press(c, h, rate='-5').status_code == 400


def test_refused_payment_leaves_nothing(h, c):
    r = press(c, h, payment={'amount': '1000', 'payment_method': 'M_PESA'})   # no reference
    assert r.status_code == 400 and r.data['code'] == 'REFERENCE_REQUIRED' and nothing_happened()
    for method in ('LOYALTY', 'CITY_LEDGER', 'VOUCHER'):
        assert press(c, h, payment={'amount': '1000', 'payment_method': method}).data['code'] == 'METHOD'
    assert nothing_happened()
    assert 'LOYALTY' not in [m['value'] for m in c.get(URL, {'nights': 1}).data['methods']]


def test_pays_in_dollars(h, c):
    rate, _ = set_rate(h['hotel'], second_currency='USD', unit_currency='USD', rate=D('2500'))
    second = c.get(URL, {'nights': 2}).data['types'][0]['second_currency']
    assert (second['currency'], second['balance'], second['rate_id']) == ('USD', '94.40', rate.pk)
    r = press(c, h, payment={'amount': '94.40', 'currency': 'USD', 'rate_id': rate.pk, 'payment_method': 'CASH'})
    assert r.status_code == 201, r.data
    paid = Payment.objects.get()
    assert (paid.received_currency, paid.received_amount, paid.amount) == ('USD', D('94.40'), D('236000'))


def test_the_whole_stay_in_dollars_leaves_no_shillings(h, c):
    """236,236 is 94.49 dollars, and 94.49 x 2,500 is 236,225: the guest owes nothing in the end."""
    rate, _ = set_rate(h['hotel'], second_currency='USD', unit_currency='USD', rate=D('2500'))
    r = press(c, h, rate='100100', payment={'amount': '94.49', 'currency': 'USD', 'rate_id': rate.pk,
                                            'payment_method': 'CASH'})
    assert r.status_code == 201, r.data
    assert Payment.objects.get().amount == D('236236')


def test_pressed_twice(h, c):
    key = {'idempotency_key': 'walk-in-key-1'}
    first, again = press(c, h, **key), press(c, h, **key)
    assert first.status_code == 201 and again.data['replayed'] and again.data['id'] == first.data['id']
    assert Reservation.objects.count() == 1
    # after a refusal the same key may try again
    key = {'idempotency_key': 'walk-in-key-2', 'same_phone_ok': True}
    assert press(c, h, **key).status_code == 400   # the room is taken
    assert press(c, h, room_id=h['rooms'][1].pk, **key).status_code == 201


def test_known_phone_number_is_a_question(h, c):
    known = Guest.objects.create(first_name='Juma', last_name='A.', phone='+255712345678', home_property=h['hotel'])
    Guest.objects.create(first_name='Other', last_name='Hotel', phone='0712345678',
                         home_property=make_hotel('OTH')['hotel'])
    r = press(c, h)
    assert r.status_code == 409 and r.data['code'] == 'GUEST_KNOWN'
    assert [m['id'] for m in r.data['matches']] == [known.pk] and not Reservation.objects.exists()
    assert press(c, h, guest=None, guest_id=known.pk).status_code == 201
    assert Reservation.objects.get().guest == known and Guest.objects.filter(home_property=h['hotel']).count() == 2
    assert press(c, h, room_id=h['rooms'][1].pk, same_phone_ok=True).status_code == 201
    found = c.get('/api/v1/guests/search/', {'q': '0712-345-678'}).data['results']
    assert len(found) == 2


def test_id_on_file_is_not_replaced(h, c):
    known = Guest.objects.create(first_name='Juma', last_name='A.', phone='1', home_property=h['hotel'],
                                 id_type='PASSPORT', id_number='OLD12345')
    press(c, h, guest=None, guest_id=known.pk, id_type='NATIONAL_ID', id_number='NEW12345')
    known.refresh_from_db()
    assert known.id_number == 'OLD12345' and CheckIn.objects.get().id_number == 'NEW12345'


def test_guest_and_stay_have_to_make_sense(h, c):
    for body in ({'guest': None}, {'guest_id': h['guest'].pk}, {'nights': 0}, {'nights': 400}, {'adults': 0},
                 {'guest': {**JUMA, 'phone': ''}}, {'guest': {**JUMA, 'first_name': '  '}}):
        assert press(c, h, **body).status_code == 400, body
    assert nothing_happened()


def test_rooms_that_are_sold_or_not_clean(h, c):
    for _ in range(3):   # tomorrow every room is booked, without a number
        make_res(h, start=1, assign=False)
    r = press(c, h)
    assert r.status_code == 409 and r.data['code'] == 'NO_AVAILABILITY'
    assert c.get(URL, {'nights': 2}).data['types'][0]['free'] == 0
    assert c.get(URL, {'nights': 1}).data['types'][0]['free'] == 3
    Room.objects.filter(pk=h['rooms'][0].pk).update(status='VD')
    rooms = c.get(URL, {'nights': 1}).data['types'][0]['rooms']
    assert [(x['room_number'], x['clean']) for x in rooms] == [('102', True), ('103', True), ('101', False)]
    assert press(c, h, nights=1).data['code'] == 'ROOM_NOT_CLEAN' and not CheckIn.objects.exists()
    assert press(c, h, nights=1, dirty_ok=True).status_code == 201


def test_closed_day_and_no_price(h, c):
    DateRate.objects.create(room_type=h['rt'], date=h['today'], is_closed=True)
    assert 'closed' in c.get(URL, {'nights': 1}).data['types'][0]['no_price']
    assert press(c, h).data['code'] == 'CLOSED'
    DateRate.objects.all().delete()
    RoomType.objects.update(base_rate=0)
    assert press(c, h).data['code'] == 'NO_PRICE' and nothing_happened()
    assert press(c, h, rate='50000').status_code == 201


def test_other_hotels_rooms_and_guests(h, c):
    other = make_hotel('OTH')
    assert press(c, h, room_id=other['rooms'][0].pk).status_code == 404
    assert press(c, h, guest=None, guest_id=other['guest'].pk).status_code == 404
    assert not Reservation.objects.exists()


def test_permissions(h):
    desk = ['frontdesk.checkin', 'reservations.create']
    c = client(user_for(h['hotel'], 'FRONT_DESK', perms=desk))
    assert press(c, h, payment={'amount': '1000', 'payment_method': 'CASH'}).status_code == 403
    assert press(client(user_for(h['hotel'], 'FRONT_DESK', perms=desk[:1])), h).status_code == 403
    assert client(user_for(h['hotel'], 'ACCOUNTANT')).get(URL, {'nights': 1}).status_code == 403
    assert nothing_happened()
    assert press(c, h).status_code == 201
    assert press(client(user_for(h['hotel'], 'FRONT_DESK')), h, room_id=h['rooms'][1].pk, same_phone_ok=True
                 ).status_code == 201   # the front desk as delivered


def test_hotel_without_billing(h, c):
    h['hotel'].disabled_modules = ['billing']
    h['hotel'].save()
    r = press(c, h)
    assert r.status_code == 201 and r.data['folio_id'] is None and not Folio.objects.exists()


def test_converted_walk_in_is_not_deleted(h, c):
    press(c, h)
    assert c.delete(f'/api/v1/frontdesk/walk-ins/{WalkIn.objects.get().pk}/').status_code == 400
