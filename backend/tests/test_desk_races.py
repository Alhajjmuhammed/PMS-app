"""Two people at once (PostgreSQL)."""
import threading
from datetime import timedelta
import pytest
from django.db import connection
from apps.billing.models import Payment
from apps.frontdesk.models import CheckIn, RoomMove
from apps.frontdesk.services import check_in_guest
from apps.guests.models import Guest, LoyaltyProgram, LoyaltyTransaction
from apps.rates.models import DateRate, RatePlan, RoomRate, Season
from apps.reservations.models import Reservation
from apps.rooms.models import Room
from tests.money_helpers import client, make_hotel, make_res, user_for
pytestmark = [pytest.mark.django_db(transaction=True),
              pytest.mark.skipif("connection.vendor != 'postgresql'", reason='needs PostgreSQL')]

def at_once(*calls):
    gate, out = threading.Barrier(len(calls)), [None]*len(calls)
    def run(i, f):
        try:
            gate.wait(); out[i] = f()
        finally: connection.close()
    ts = [threading.Thread(target=run, args=x) for x in enumerate(calls)]
    [t.start() for t in ts]; [t.join(60) for t in ts]
    assert all(r is not None for r in out), out
    return sorted(r.status_code for r in out), out

W = '/api/v1/frontdesk/walk-ins/check-in/'
def guest(n): return {'first_name': 'G', 'last_name': 'ABCDE'[n], 'phone': f'07120000{n:02d}'}

@pytest.mark.parametrize('again', range(4))
def test_walk_in(again):
    h = make_hotel(tax='18'); u = user_for(h['hotel']); r0, r1 = h['rooms'][0].pk, h['rooms'][1].pk
    def go(n, room, **kw): return lambda: client(u).post(W, {'guest': guest(n), 'room_id': room, 'nights': 1, 'adults': 1, 'payment': {'amount': '1000', 'payment_method': 'CASH'}, **kw}, format='json')
    codes, out = at_once(go(1, r0), go(2, r0))                       # the same room
    assert codes[0] == 201 and codes[1] in (400, 409), [o.data for o in out]
    assert (Reservation.objects.count(), CheckIn.objects.count(), Payment.objects.count(), Guest.objects.filter(first_name='G').count()) == (1, 1, 1, 1)
    codes, out = at_once(*[go(3, r1, idempotency_key='same-key-0001')]*3)   # pressed three times
    assert CheckIn.objects.count() == 2 and Payment.objects.count() == 2 and set(codes) <= {200, 201, 409}, (codes, [o.data for o in out])

def test_walk_in_against_booking_of_the_last_room():
    h = make_hotel(rooms=1, tax='18'); u = user_for(h['hotel'])
    codes, out = at_once(lambda: client(u).post(W, {'guest': guest(1), 'room_id': h['rooms'][0].pk, 'nights': 2, 'adults': 1}, format='json'),
        lambda: client(u).post('/api/v1/reservations/', {'guest_id': h['guest'].pk, 'room_type_id': h['rt'].pk, 'adults': 1, 'check_in_date': str(h['today']), 'check_out_date': str(h['today']+timedelta(2))}, format='json'))
    assert Reservation.objects.count() == 1 and codes[0] == 201 and codes[1] in (400, 409), [o.data for o in out]

@pytest.mark.parametrize('again', range(4))
def test_moves(again):
    h = make_hotel(rooms=4, tax='18'); u = user_for(h['hotel']); stays = []
    for i in range(2):
        res = make_res(h, nights=3, assign=False); stays.append(check_in_guest(res.pk, h['rooms'][i].pk, u)[0])
    def mv(stay, room, **kw): return lambda: client(u).post('/api/v1/frontdesk/room-move/', {'check_in_id': stay.pk, 'new_room_id': room.pk, 'reason': 'x', **kw}, format='json')
    codes, out = at_once(mv(stays[0], h['rooms'][2]), mv(stays[1], h['rooms'][2]))
    assert codes == [200, 400] and RoomMove.objects.count() == 1, [o.data for o in out]
    assert CheckIn.objects.filter(room=h['rooms'][2]).count() == 1
    # swap against each other, both refused, and no deadlock
    a, b = CheckIn.objects.order_by('pk')
    codes, _ = at_once(mv(a, Room.objects.get(pk=b.room_id)), mv(b, Room.objects.get(pk=a.room_id)))
    assert codes == [400, 400]
    codes, out = at_once(*[mv(a, h['rooms'][3], idempotency_key='move-key-01')]*3)
    assert RoomMove.objects.count() == 2, [o.data for o in out]

def test_points_programs_rates():
    h = make_hotel(tax='18'); u = user_for(h['hotel']); g = h['guest']
    L = '/api/v1/guests/loyalty/programs/'
    codes, out = at_once(*[lambda n=n: client(u).post(L, {'name': f'P{n}'}, format='json') for n in range(3)])
    assert codes == [201, 400, 400] and LoyaltyProgram.objects.count() == 1, [o.data for o in out]
    at_once(*[lambda: client(u).post(f'/api/v1/guests/{g.pk}/loyalty/join/', {}, format='json')]*3)
    at_once(*[lambda: client(u).post(f'/api/v1/guests/{g.pk}/loyalty/earn/', {'points': 50, 'idempotency_key': 'points-key-1'}, format='json')]*3)
    g.refresh_from_db(); assert g.loyalty_points == 50 and g.loyalty_number and LoyaltyTransaction.objects.count() == 1
    codes, _ = at_once(*[lambda: client(u).post(f'/api/v1/guests/{g.pk}/loyalty/redeem/', {'points': 40}, format='json')]*3)
    g.refresh_from_db(); assert codes == [201, 400, 400] and g.loyalty_points == 10
    R = '/api/v1/rates/'; day = str(h['today'])
    plan = RatePlan.objects.create(property=h['hotel'], name='S', code='S')
    for url, body, model in (('seasons/', {'name': 'Eid', 'start_date': day, 'end_date': day}, Season),
                             ('room-rates/', {'rate_plan': plan.pk, 'room_type': h['rt'].pk, 'single_rate': 1, 'double_rate': 2}, RoomRate),
                             ('date-rates/', {'room_type': h['rt'].pk, 'date': day, 'rate': 5}, DateRate)):
        codes, out = at_once(*[lambda: client(u).post(R + url, body, format='json')]*3)
        assert codes == [201, 400, 400] and model.objects.count() == 1, (url, [o.data for o in out])
    at_once(*[lambda: client(u).post(R + 'date-rates/range/', {'room_types': [h['rt'].pk], 'start_date': day, 'end_date': str(h['today']+timedelta(9)), 'rate': 7}, format='json')]*4)
    assert DateRate.objects.count() == 10
