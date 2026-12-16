"""What is shown of a booking: the free rooms per day, the days on the bill, its worth in the lists."""
from datetime import timedelta

import pytest

from apps.billing.documents import build_document
from apps.frontdesk.models import CheckIn
from apps.frontdesk.services import check_in_guest
from apps.reservations.models import Reservation
from tests.money_helpers import D, client, make_guest, make_hotel, make_res, user_for

pytestmark = pytest.mark.django_db


def test_calendar_counts_a_booking_without_a_room_number():
    """Every booking is without one until check-in: the calendar said all rooms were free."""
    h = make_hotel(rooms=3)
    owner = client(user_for(h['hotel'], 'ADMIN'))
    for status in ('CONFIRMED', 'PENDING', 'CANCELLED'):
        res = make_res(h, nights=2, rooms=(0,), guest=make_guest(h['hotel']))
        res.rooms.update(room=None)
        Reservation.objects.filter(pk=res.pk).update(status=status)
    h['rooms'][2].status = 'OOO'
    h['rooms'][2].save()
    today = h['today']
    days = owner.get('/api/v1/reservations/availability-calendar/', {
        'start_date': today.isoformat(), 'end_date': (today + timedelta(days=3)).isoformat()}).data['calendar']
    assert [(d['total_rooms'], d['occupied'], d['available']) for d in days.values()] == [(2, 2, 0), (2, 2, 0), (2, 0, 2)]


def test_the_bill_shows_the_day_the_guest_came():
    h = make_hotel()
    owner = user_for(h['hotel'], 'ADMIN')
    res = make_res(h, nights=3, guest=make_guest(h['hotel']))
    check_in_guest(res.pk, h['rooms'][0].pk, owner)
    came = CheckIn.objects.get(reservation=res)
    Reservation.objects.filter(pk=res.pk).update(check_in_date=h['today'] - timedelta(days=1))
    res.refresh_from_db()
    assert build_document(came.reservation.folio)['stay']['check_in'] == h['today'].isoformat()


@pytest.mark.parametrize('kind', ('RESERVATION', 'PRODUCTION'))
def test_a_cancelled_booking_is_worth_nothing(kind):
    h = make_hotel()
    for n, status in enumerate(('CONFIRMED', 'CANCELLED', 'NO_SHOW')):
        res = make_res(h, nights=1, rooms=(n % len(h['rooms']),), guest=make_guest(h['hotel']))
        Reservation.objects.filter(pk=res.pk).update(status=status, total_amount=100000)
    d = h['today'].isoformat()
    data = client(user_for(h['hotel'], 'ADMIN')).post(
        '/api/v1/reports/generate/', {'report_type': kind, 'start_date': d, 'end_date': d}, format='json').data
    assert data['summary']['total_reservations'] == 3 and D(data['summary']['total_revenue']) == 100000
