"""
Two desks, a group and a booking site after the same rooms at the same moment. Only on
PostgreSQL, like test_two_desks.
"""
from datetime import timedelta

import pytest
from django.core.cache import cache
from django.db import connection  # noqa: F401 (skipif)

from apps.accounts.models import User
from apps.billing.models import Payment
from apps.channels.models import Channel, PropertyChannel, RoomTypeMapping
from apps.channels.services import handle_channel_webhook
from apps.frontdesk.services import check_in_guest
from apps.reservations.models import Booking, GroupBooking, GroupRoomHold, Reservation
from apps.reservations.services import AvailabilityService
from apps.rooms.models import RoomType
from tests.money_helpers import client, make_hotel, user_for
from tests.test_two_desks import ROUNDS, ask, codes, together

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.skipif("connection.vendor != 'postgresql'", reason='needs PostgreSQL'),
]
BOOK, GROUPS, ONE = '/reservations/bookings/', '/reservations/groups/', '/reservations/create/'


@pytest.fixture
def h():
    h = make_hotel('RB', rooms=4)
    h['hotel'].currency = 'TZS'
    h['hotel'].save()
    h['sea'] = RoomType.objects.create(hotel=h['hotel'], name='Sea', code='SEA', base_rate=1)
    h['sea'].rooms.bulk_create([type(h['rooms'][0])(hotel=h['hotel'], room_type=h['sea'], room_number=f'2{i}') for i in range(4)])
    h['a'], h['b'] = user_for(h['hotel'], 'ADMIN'), user_for(h['hotel'], 'MANAGER')
    return h


def dates(h, i):
    """Every round has nights of its own."""
    first = h['today'] + timedelta(days=20 + 4 * i)
    return {'check_in_date': str(first), 'check_out_date': str(first + timedelta(days=2))}


def rooms(h, i, n, types=('rt',), **extra):
    return {'guest_id': h['guest'].pk, **dates(h, i), 'rooms': [{'room_type_id': h[t].pk} for t in types for _ in range(n)], **extra}


def one(h, i):
    return {'guest_id': h['guest'].pk, 'room_type_id': h['rt'].pk, **dates(h, i)}


def group(h, i, n):
    return {'name': 'G', 'contact_name': 'c', **dates(h, i), 'cutoff_date': str(h['today'] + timedelta(days=10)),
            'rooms': [{'room_type': h['rt'].pk, 'rooms': n}]}


def taken(h, i, rt='rt'):
    """Rooms booked and kept on the busiest night of this round."""
    first = h['today'] + timedelta(days=20 + 4 * i)
    nights = AvailabilityService.nights(h['hotel'].pk, first, first + timedelta(days=2), [h[rt].pk])
    return max((sum(x) for x in nights.get(h[rt].pk, {}).values()), default=0)


def test_two_bookings_of_several_rooms(h):
    """3 + 3 of 4 rooms, with the room types in another order (no deadlock): one is refused as a whole."""
    for i in range(ROUNDS):
        answers = together(
            ask(h['a'], 'post', BOOK, rooms(h, i, 3, ('rt', 'sea'))),
            ask(h['b'], 'post', BOOK, rooms(h, i, 3, ('sea', 'rt'))))
        assert codes(answers) == {201: 1, 409: 1}
        assert taken(h, i) == taken(h, i, 'sea') == 3
    assert Booking.objects.count() == ROUNDS and Reservation.objects.count() == 6 * ROUNDS


def test_the_same_booking_twice_is_one(h):
    for i in range(ROUNDS):
        sent = rooms(h, i, 2, idempotency_key=f'double-booking-{i}')
        assert codes(together(*[ask(h['a'], 'post', BOOK, sent)] * 3)) == {201: 1, 200: 2}
        assert taken(h, i) == 2


def test_keeping_rooms_against_booking_them(h):
    for i in range(ROUNDS):
        together(ask(h['a'], 'post', GROUPS, group(h, i, 3)), ask(h['b'], 'post', BOOK, rooms(h, i, 2)),
                 ask(h['b'], 'post', ONE, one(h, i)))
        assert taken(h, i) <= 4, taken(h, i)
        assert taken(h, i) >= 3   # something went through


def test_two_groups(h):
    for i in range(ROUNDS):
        answers = together(ask(h['a'], 'post', GROUPS, group(h, i, 3)), ask(h['b'], 'post', GROUPS, group(h, i, 2)))
        assert codes(answers) == {201: 1, 409: 1} and taken(h, i) <= 3
    assert GroupBooking.objects.count() == GroupRoomHold.objects.count() == ROUNDS


def test_the_group_takes_its_rooms_while_others_book(h):
    """Two desks book for the group, two for other guests: the group gets its 2, the others what was free."""
    for i in range(ROUNDS):
        gid = client(h['a']).post(f'/api/v1{GROUPS}', group(h, i, 2), format='json').data['id']
        mine, yours = ask(h['a'], 'post', BOOK, rooms(h, i, 1, group_id=gid)), ask(h['b'], 'post', ONE, one(h, i))
        answers = together(mine, yours, mine, yours, yours)
        assert [answers[0].status_code, answers[2].status_code] == [201, 201]
        assert codes(answers) == {201: 4, 409: 1} and taken(h, i) == 4


def test_cancelling_a_room_of_the_group_never_frees_it_for_others(h):
    """The room goes back to the group; the desk that asks at that moment must not get it."""
    for i in range(ROUNDS * 3):
        cache.clear()   # the limit of cancellations per minute
        gid = client(h['a']).post(f'/api/v1{GROUPS}', group(h, i, 4), format='json').data['id']
        made = client(h['a']).post(f'/api/v1{BOOK}', rooms(h, i, 2, group_id=gid), format='json').data
        ids = [r['id'] for r in made['reservations']]
        answers = together(*[ask(h['a'], 'post', f'/reservations/{pk}/cancel/', {}) for pk in ids],
                           ask(h['b'], 'post', ONE, one(h, i)), ask(h['b'], 'post', ONE, one(h, i)))
        assert [a.status_code for a in answers] == [200, 200, 409, 409], taken(h, i)


def test_group_changed_and_cancelled_while_it_books(h):
    for i in range(ROUNDS):
        gid = client(h['a']).post(f'/api/v1{GROUPS}', group(h, i, 2), format='json').data['id']
        together(ask(h['a'], 'patch', f'{GROUPS}{gid}/', {'rooms': [{'room_type': h['rt'].pk, 'rooms': 4}]}),
                 ask(h['b'], 'post', BOOK, rooms(h, i, 2, group_id=gid)),
                 ask(h['b'], 'post', ONE, one(h, i)),
                 ask(h['a'], 'post', f'{GROUPS}{gid}/cancel/', {'cancel_bookings': True}))
        assert taken(h, i) <= 4
        # a group that is cancelled with its bookings has none left
        assert not Reservation.objects.filter(group_id=gid).exclude(status='CANCELLED').exists()


def test_a_booking_site_against_a_group(h):
    site = PropertyChannel.objects.create(channel=Channel.objects.create(name='S', code='S'), property=h['hotel'],
                                          property_code='1', is_active=True)
    RoomTypeMapping.objects.create(property_channel=site, room_type=h['rt'], channel_room_code='STD', channel_room_name='x')
    for i in range(ROUNDS):
        def sold():
            return handle_channel_webhook(PropertyChannel.objects.get(pk=site.pk), {
                'guest': {'first_name': 'O', 'last_name': 'T'},
                'reservation': {'id': f'B{i}', 'room_type_code': 'STD', 'check_in': dates(h, i)['check_in_date'],
                                'check_out': dates(h, i)['check_out_date'], 'rate_per_night': 1}})
        (_res, outcome), kept = together(sold, ask(h['a'], 'post', GROUPS, group(h, i, 4)))
        # whoever comes second hears it: the group is refused, or the booking needs attention
        assert (outcome, kept.status_code) in (('created', 409), ('overbooked', 201))


def test_adding_rooms_and_cancelling_the_booking(h):
    for i in range(ROUNDS):
        made = client(h['a']).post(f'/api/v1{BOOK}', rooms(h, i, 2), format='json').data['booking']
        together(ask(h['a'], 'post', f"{BOOK}{made['id']}/rooms/", {'rooms': [{'room_type_id': h['rt'].pk}]}),
                 ask(h['b'], 'post', f"{BOOK}{made['id']}/cancel/", {}),
                 ask(h['b'], 'post', f"{BOOK}{made['id']}/confirm/", {}))
        assert taken(h, i) <= 3


def test_one_reservation_becomes_one_booking(h):
    for i in range(ROUNDS):
        pk = client(h['a']).post(f'/api/v1{ONE}', one(h, i), format='json').data['id']
        more = ask(h['a'], 'post', f'/reservations/{pk}/more-rooms/', {'rooms': [{'room_type_id': h['rt'].pk}]})
        answers = together(more, more)
        assert set(codes(answers)) <= {201, 409} and 201 in codes(answers)
        assert Booking.objects.filter(reservations=pk).count() == 1
        assert Booking.objects.count() == i + 1


def test_paying_all_rooms_at_two_desks(h):
    """
    The booking is paid once, whoever is first, also while one bill is paid on its own (the
    total is then smaller than the one on the screen and is asked again: 409).
    """
    made = client(h['a']).post(f'/api/v1{BOOK}', rooms(h, 0, 3), format='json').data['booking']
    Reservation.objects.update(check_in_date=h['today'], check_out_date=h['today'] + timedelta(days=2))
    folios = [check_in_guest(r['id'], room.pk, User.objects.get(pk=h['a'].pk))[1] for r, room in zip(made['rooms'], h['rooms'])]
    url = f"/billing/bookings/{made['id']}/payments/"
    for i in range(ROUNDS):
        total = client(h['a']).get(f'/api/v1{url}').data['amount_due']
        pay = {'amount': total, 'payment_method': 'CASH'}
        answers = together(
            ask(h['a'], 'post', url, {**pay, 'idempotency_key': f'desk-a-{i:04}'}), ask(h['a'], 'post', url, {**pay, 'idempotency_key': f'desk-a-{i:04}'}),
            ask(h['b'], 'post', url, {**pay, 'idempotency_key': f'desk-b-{i:04}'}),
            ask(h['b'], 'post', f'/billing/folios/{folios[i % 3].pk}/payments/', {'amount': '1000', 'payment_method': 'CASH'}))
        assert answers[0].status_code == answers[1].status_code and codes(answers)[200] <= 3
        for folio in folios:
            folio.refresh_from_db()
            paid = sum(p.amount for p in Payment.objects.filter(folio=folio))
            assert folio.total_payments == paid and folio.balance in (0, -1000, 99000, 100000), folio.balance
        Payment.objects.all().delete()
        for folio in folios:
            folio.recalculate_totals()
            type(folio).objects.filter(pk=folio.pk).update(status='OPEN')
