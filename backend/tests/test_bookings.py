"""One booking for several rooms: made together or not at all, seen, confirmed, cancelled and paid together."""
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.core import mail
from django.utils import timezone

from apps.billing.exchange import set_rate
from apps.billing.models import CashierShift, CompanyAccount, Payment
from apps.frontdesk.services import check_in_guest
from apps.guests.models import Company, Guest
from apps.notifications.models import EmailLog, GuestEmailSettings, Notification
from apps.reservations.models import Booking, Reservation
from apps.reservations.services import AvailabilityService, mark_no_shows
from apps.rooms.models import Room, RoomType
from tests.money_helpers import charge, client, make_folio, make_hotel, make_res, user_for

pytestmark = pytest.mark.django_db
URL = '/api/v1/reservations/bookings/'


@pytest.fixture
def h():
    h = make_hotel('BK', rooms=4)
    h['hotel'].currency = 'TZS'
    h['hotel'].save()
    h['sea'] = RoomType.objects.create(hotel=h['hotel'], name='Sea view', code='SEA', base_rate=200000)
    for i in range(2):
        Room.objects.create(hotel=h['hotel'], room_type=h['sea'], room_number=str(201 + i), status='VC')
    h['user'] = user_for(h['hotel'], 'MANAGER')
    h['api'] = client(h['user'])
    return h


def body(h, rooms, nights=2, start=3, **extra):
    day = h['today'] + timedelta(days=start)
    return {'guest_id': h['guest'].pk, 'check_in_date': str(day), 'check_out_date': str(day + timedelta(days=nights)),
            'rooms': rooms, **extra}


def two_types(h):
    return [{'room_type_id': h['rt'].pk, 'adults': 2}, {'room_type_id': h['rt'].pk, 'adults': 1, 'guest_name': 'Juma Ali Said'},
            {'room_type_id': h['sea'].pk, 'adults': 2, 'children': 1, 'room_rate': '150000'}]


def book(h, rooms=None, **extra):
    resp = h['api'].post(URL, body(h, rooms or two_types(h), **extra), format='json')
    assert resp.status_code == 201, resp.data
    return resp.data


class TestMaking:
    def test_three_rooms_under_one_code(self, h):
        data = book(h)
        rooms = Reservation.objects.order_by('pk')
        assert rooms.count() == 3 and Booking.objects.count() == 1
        assert {r.booking_id for r in rooms} == {data['booking']['id']}
        assert all(r.rooms.count() == 1 and r.status == 'PENDING' for r in rooms)
        assert [r.total_amount for r in rooms] == [200000, 200000, 300000]
        assert [(r.adults, r.children) for r in rooms] == [(2, 0), (1, 0), (2, 1)]
        booking = data['booking']
        assert booking['code'].startswith('BK-') and booking['totals']['rooms'] == 3
        assert booking['totals']['price'] == '700000.00'
        assert data['reservations'][0]['booking'] == {'id': booking['id'], 'code': booking['code'], 'rooms': 3}
        # the person in the room has a name of his own; the others are the guest who booked
        assert rooms[1].guest.full_name == 'Juma Ali Said' and rooms[1].guest.home_property == h['hotel']
        assert (rooms[1].guest.first_name, rooms[1].guest.last_name) == ('Juma Ali', 'Said')
        assert {rooms[0].guest, rooms[2].guest} == {h['guest']}

    def test_all_or_nothing(self, h):
        """Three sea view rooms when there are two: no room, no booking and no guest is left behind."""
        guests = Guest.objects.count()
        rooms = [{'room_type_id': h['rt'].pk, 'guest_name': 'New Person'}] + [{'room_type_id': h['sea'].pk}] * 3
        resp = h['api'].post(URL, body(h, rooms, idempotency_key='one-try-only'), format='json')
        assert (resp.status_code, resp.data['code'], resp.data['available']) == (409, 'NO_AVAILABILITY', 2)
        assert not Reservation.objects.exists() and not Booking.objects.exists() and Guest.objects.count() == guests
        # the same key may be used for the corrected booking
        assert h['api'].post(URL, body(h, rooms[:3], idempotency_key='one-try-only'), format='json').status_code == 201

    def test_sent_twice_is_one(self, h):
        sent = body(h, two_types(h), idempotency_key='booking-key-1')
        first, second = (h['api'].post(URL, sent, format='json') for _ in range(2))
        assert (first.status_code, second.status_code) == (201, 200) and second.data['replayed'] is True
        assert second.data['booking']['id'] == first.data['booking']['id'] and Reservation.objects.count() == 3

    def test_one_room_is_a_plain_reservation(self, h):
        data = book(h, [{'room_type_id': h['rt'].pk}])
        assert data['booking'] is None and not Booking.objects.exists()
        assert data['reservations'][0]['booking'] is None

    def test_refusals(self, h):
        other = make_hotel('OT')
        for rooms, code in (([], 400), ([{'room_type_id': other['rt'].pk}], 404), ([{'room_type_id': h['rt'].pk, 'adults': 0}], 400),
                            ([{'room_type_id': h['rt'].pk, 'room_rate': '-1'}], 400),
                            ([{'room_type_id': h['rt'].pk, 'rate_plan_id': 999}], 400)):
            assert h['api'].post(URL, body(h, rooms), format='json').status_code == code
        assert h['api'].post(URL, body(h, two_types(h), guest_id=other['guest'].pk), format='json').status_code == 404
        assert h['api'].post(URL, body(h, two_types(h), group_id=999), format='json').status_code == 404
        assert not Reservation.objects.exists()

    def test_a_room_type_without_a_price_is_named(self, h):
        h['sea'].base_rate = 0
        h['sea'].save()
        resp = h['api'].post(URL, body(h, [{'room_type_id': h['rt'].pk}, {'room_type_id': h['sea'].pk}]), format='json')
        assert (resp.status_code, resp.data['code']) == (400, 'NO_PRICE') and 'Sea view' in resp.data['error']


class TestTogether:
    def test_found_by_the_code(self, h):
        code = book(h)['booking']['code']
        assert h['api'].get(f'/api/v1/reservations/?search={code}').data['count'] == 3
        assert h['api'].get(f"/api/v1/reservations/?booking={Booking.objects.get().pk}").data['count'] == 3

    def test_confirm_and_cancel_all(self, h):
        data = book(h)['booking']
        url = f"{URL}{data['id']}/"
        resp = h['api'].post(f'{url}confirm/')
        assert resp.status_code == 200 and len(resp.data['confirmed']) == 3
        assert h['api'].post(f'{url}confirm/').data['code'] == 'NOTHING_TO_DO'
        first, second, third = Reservation.objects.order_by('pk')
        Reservation.objects.update(check_in_date=h['today'], check_out_date=h['today'] + (first.check_out_date - first.check_in_date))
        check_in_guest(first.pk, h['rooms'][0].pk, h['user'])
        page = h['api'].get(url).data
        assert [r['can_cancel'] for r in page['rooms']] == [False, True, True]
        assert page['rooms'][0]['room_number'] == '101' and page['rooms'][0]['bill']['balance'] == '100000.00'
        resp = h['api'].post(f'{url}cancel/', {'reason': 'rain'}, format='json')
        assert resp.data['cancelled'] == [second.pk, third.pk]
        assert resp.data['kept'] == [{'id': first.pk, 'status': 'CHECKED_IN'}]
        second.refresh_from_db()
        assert (second.status, second.cancellation_reason, second.cancelled_by) == ('CANCELLED', 'rain', h['user'])
        assert resp.data['totals']['rooms'] == 1 and resp.data['totals']['price'] == '200000.00'
        assert h['api'].post(f'{url}cancel/').data['code'] == 'NOTHING_TO_DO'

    def test_take_one_off_and_add_one(self, h):
        data = book(h)['booking']
        last = data['rooms'][2]['id']
        assert h['api'].post(f'/api/v1/reservations/{last}/cancel/').status_code == 200
        assert h['api'].get(f"{URL}{data['id']}/").data['totals']['rooms'] == 2
        sent = {'rooms': [{'room_type_id': h['rt'].pk, 'guest_name': 'Neema'}], 'idempotency_key': 'add-room-1'}
        for code in (201, 200):
            resp = h['api'].post(f"{URL}{data['id']}/rooms/", sent, format='json')
            assert resp.status_code == code, resp.data
        assert resp.data['booking']['totals']['rooms'] == 3 and Reservation.objects.count() == 4
        assert Reservation.objects.last().check_in_date == h['today'] + timedelta(days=3)

    def test_more_rooms_make_a_booking_of_one_reservation(self, h):
        one = make_res(h, start=3, assign=False)
        resp = h['api'].post(f'/api/v1/reservations/{one.pk}/more-rooms/', {'rooms': [{'room_type_id': h['sea'].pk}] * 2}, format='json')
        assert resp.status_code == 201, resp.data
        assert resp.data['booking']['totals']['rooms'] == 3 and [r['id'] for r in resp.data['booking']['rooms']][0] == one.pk
        resp = h['api'].post(f'/api/v1/reservations/{one.pk}/more-rooms/', {'rooms': [{'room_type_id': h['sea'].pk}]}, format='json')
        assert resp.status_code == 409 and Reservation.objects.count() == 3
        Reservation.objects.update(status='CANCELLED')
        resp = h['api'].post(f'/api/v1/reservations/{one.pk}/more-rooms/', {'rooms': [{'room_type_id': h['sea'].pk}]}, format='json')
        assert (resp.status_code, resp.data['code']) == (400, 'BOOKING_OVER')

    def test_a_failed_extra_room_leaves_the_reservation_alone(self, h):
        one = make_res(h, start=3, assign=False)
        resp = h['api'].post(f'/api/v1/reservations/{one.pk}/more-rooms/', {'rooms': [{'room_type_id': h['sea'].pk}] * 3}, format='json')
        one.refresh_from_db()
        assert resp.status_code == 409 and one.booking_id is None and not Booking.objects.exists()

    def test_no_show_and_night_audit_work_per_room(self, h):
        book(h, start=0)
        first = Reservation.objects.order_by('pk').first()
        check_in_guest(first.pk, h['rooms'][0].pk, h['user'])
        assert mark_no_shows(h['hotel'], h['today']) == 2
        assert sorted(Reservation.objects.values_list('status', flat=True)) == ['CHECKED_IN', 'NO_SHOW', 'NO_SHOW']

    def test_permissions_and_other_hotels(self, h):
        data = book(h)['booking']
        url = f"{URL}{data['id']}/"
        stranger = client(user_for(make_hotel('OT')['hotel'], 'MANAGER'))
        for method, path in (('get', ''), ('post', 'confirm/'), ('post', 'cancel/'), ('post', 'rooms/')):
            assert getattr(stranger, method)(url + path, {'rooms': [{'room_type_id': 1}]}, format='json').status_code == 404
        assert stranger.get(f"/api/v1/reservations/?booking={data['id']}").data['count'] == 0
        pay = f"/api/v1/billing/bookings/{data['id']}/payments/"
        assert stranger.get(pay).status_code == 404
        viewer = client(user_for(h['hotel'], 'FRONT_DESK', perms=['reservations.view']))
        assert viewer.get(url).data['totals']['bills'] is None and viewer.get(url).data['rooms'][0]['bill'] is None
        for path in ('confirm/', 'cancel/', 'rooms/'):
            assert viewer.post(url + path, {}, format='json').status_code == 403
        assert viewer.post(URL, body(h, two_types(h)), format='json').status_code == 403
        assert viewer.get(pay).status_code == 403 and viewer.post(pay, {}, format='json').status_code == 403


@pytest.fixture
def paid(h):
    """A booking with three rooms in the house: they owe 100,000, 100,000.40 and 250,000."""
    book(h, start=0)
    h['booking'] = Booking.objects.get()
    h['folios'] = []
    for res, room in zip(Reservation.objects.order_by('pk'), [*h['rooms'][:2], Room.objects.get(room_number='201')]):
        h['folios'].append(check_in_guest(res.pk, room.pk, h['user'])[1])
    charge(h['folios'][1], '0.40')
    charge(h['folios'][2], '100000')
    h['pay'] = f"/api/v1/billing/bookings/{h['booking'].pk}/payments/"
    return h


def pay(h, amount, **extra):
    return h['api'].post(h['pay'], {'amount': amount, 'payment_method': 'CASH', **extra}, format='json')


def balances(h):
    for folio in h['folios']:
        folio.refresh_from_db()
    return [folio.balance for folio in h['folios']]


class TestPayForAllRooms:
    def test_the_whole_booking(self, paid):
        h = paid
        options = h['api'].get(h['pay']).data
        assert options['amount_due'] == '450000.00' and [b['amount_due'] for b in options['bills']] == [
            '100000.00', '100000.00', '250000.00']
        assert next(m for m in options['methods'] if m['value'] == 'LOYALTY')['available'] is False
        shift = CashierShift.objects.create(user=h['user'], property=h['hotel'], opening_balance=0,
                                            shift_start=timezone.now())
        sent = dict(idempotency_key='pay-all-rooms-1', payment_method='M_PESA', reference_number='QX12345')
        first, again = pay(h, '450000', **sent), pay(h, '450000', **sent)
        assert first.status_code == 200 and again.data['replayed'] is True, first.data
        assert [p['amount'] for p in first.data['payments']] == [p['amount'] for p in again.data['payments']]
        lines = Payment.objects.order_by('pk')
        assert [(p.folio_id, p.amount, p.reference) for p in lines] == [
            (f.pk, D(a), 'QX12345') for f, a in zip(h['folios'], (100000, 100000, 250000))]
        assert h['booking'].code in lines[0].notes
        assert balances(h) == [0, D('0.40'), 0] and first.data['balance'] == '0.00'
        assert shift.user == lines[0].received_by
        assert pay(h, '1').data['code'] == 'NOTHING_TO_PAY'
        # one line can be taken back on its own bill, as always
        resp = h['api'].post(f'/api/v1/billing/payments/{lines[2].pk}/void/', {'reason': 'wrong'}, format='json')
        assert resp.status_code == 200 and balances(h) == [0, D('0.40'), 250000]

    def test_a_part_fills_the_rooms_in_order(self, paid):
        resp = pay(paid, '150000')
        assert resp.status_code == 200 and balances(paid) == [0, D('50000.40'), 250000]
        assert resp.data['balance'] == '300000.00'
        assert Payment.objects.first().reference == paid['booking'].code

    def test_refused_and_nothing_recorded(self, paid):
        for amount, extra, code, status in (
                ('450001', {}, 'MORE_THAN_BALANCE', 409), ('100.50', {}, 'NO_DECIMALS', 400),
                ('450000', {'payment_method': 'M_PESA'}, 'REFERENCE_REQUIRED', 400),
                ('450000', {'payment_method': 'LOYALTY'}, 'ONE_BILL_ONLY', 400),
                ('100', {'currency': 'USD', 'rate_id': 1}, 'CURRENCY_NOT_ACCEPTED', 409)):
            resp = pay(paid, amount, **extra)
            assert (resp.status_code, resp.data.get('code')) == (status, code), (amount, extra, resp.data)
        assert not Payment.objects.exists()

    def test_company_credit_counts_all_rooms(self, paid):
        """Each bill alone is within the limit, together they are not: none is put on the account."""
        account = CompanyAccount.objects.create(
            property=paid['hotel'], company=Company.objects.create(name='Tours', code='TR'), credit_limit=300000)
        resp = pay(paid, '450000', payment_method='CITY_LEDGER', company_account=account.pk)
        assert resp.status_code in (400, 409) and not Payment.objects.exists(), resp.data
        assert pay(paid, '300000', payment_method='CITY_LEDGER', company_account=account.pk).status_code == 200
        other = make_hotel('OT')['hotel']
        strange = CompanyAccount.objects.create(property=other, company=Company.objects.create(name='X', code='X'))
        assert pay(paid, '1000', payment_method='CITY_LEDGER', company_account=strange.pk).status_code == 400

    def test_dollars(self, paid):
        """What is shown in dollars pays every bill to the shilling, whatever the rounding."""
        h = paid
        rate, _ = set_rate(h['hotel'], second_currency='USD', unit_currency='USD', rate=D('2573'), user=h['user'])
        shown = h['api'].get(h['pay']).data['second_currency']
        assert shown['balance'] == '174.90'   # 38.87 + 38.87 + 97.16, bill by bill; all together it would be 174.89
        resp = pay(h, shown['balance'], currency='USD', rate_id=rate.pk)
        assert resp.status_code == 200, resp.data
        assert [b for b in balances(h)] == [0, 0, 0] and sum(p.received_amount for p in Payment.objects.all()) == D('174.90')
        assert {p.received_currency for p in Payment.objects.all()} == {'USD'}

    def test_a_new_rate_is_shown_first(self, paid):
        old, _ = set_rate(paid['hotel'], second_currency='USD', unit_currency='USD', rate=D('2500'), user=paid['user'])
        set_rate(paid['hotel'], second_currency='USD', unit_currency='USD', rate=D('2600'), user=paid['user'])
        resp = pay(paid, '10', currency='USD', rate_id=old.pk)
        assert (resp.status_code, resp.data['code']) == (409, 'RATE_CHANGED') and not Payment.objects.exists()

    def test_only_bills_of_this_booking(self, paid):
        stranger = make_folio(paid, '5000')
        pay(paid, '450000')
        stranger.refresh_from_db()
        assert stranger.balance == 5000


@pytest.fixture
def emails(h, settings, django_capture_on_commit_callbacks):
    settings.EMAIL_HOST = 'localhost'
    GuestEmailSettings.objects.create(property=h['hotel'])
    h['run'] = lambda: django_capture_on_commit_callbacks(execute=True)
    return h


class TestTelling:
    def test_one_email_for_the_booking(self, emails):
        h = emails
        with h['run']():
            data = book(h)['booking']
        assert not EmailLog.objects.exists()   # not confirmed yet
        with h['run']():
            h['api'].post(f"{URL}{data['id']}/confirm/")
        log = EmailLog.objects.get()
        assert (log.kind, log.related_object_type, log.related_object_id) == ('BOOKING_CONFIRMED', 'booking', data['id'])
        assert log.to_email == h['guest'].email
        assert data['code'] in log.body and '2 x Standard' in log.body and 'Sea view' in log.body and '700,000' in log.body
        # one room off: changed, without that room; the last ones off: cancelled, once
        with h['run']():
            h['api'].post(f"/api/v1/reservations/{data['rooms'][2]['id']}/cancel/")
        log = EmailLog.objects.order_by('-pk').first()
        assert log.kind == 'BOOKING_CHANGED' and 'Sea view' not in log.body and '400,000' in log.body
        with h['run']():
            h['api'].post(f"{URL}{data['id']}/cancel/")
        assert list(EmailLog.objects.order_by('pk').values_list('kind', flat=True)) == [
            'BOOKING_CONFIRMED', 'BOOKING_CHANGED', 'BOOKING_CANCELLED']
        # every room shows the emails of the booking
        resp = h['api'].get(f"/api/v1/notifications/guest-emails/reservations/{data['rooms'][1]['id']}/")
        assert len(resp.data['emails']) == 3, resp.data

    def test_one_reminder(self, emails):
        from apps.notifications.guest_email import send_reminders
        h = emails
        with h['run']():
            data = book(h, start=1)['booking']
            h['api'].post(f"{URL}{data['id']}/confirm/")
        GuestEmailSettings.objects.update(reminder=True)
        with h['run']():
            assert send_reminders() == 1 and send_reminders() == 0
        assert EmailLog.objects.filter(kind='ARRIVAL_REMINDER').count() == 1

    def test_staff_are_told_once(self, emails):
        h = emails
        colleague = user_for(h['hotel'], 'MANAGER')
        with h['run']():
            data = book(h)['booking']
        told = Notification.objects.filter(user=colleague, kind='NEW_BOOKING')
        assert told.count() == 1 and data['code'] in told[0].message
        assert told[0].link == f"/reservations/bookings/{data['id']}"
        with h['run']():
            added = h['api'].post(f"/api/v1/reservations/{data['rooms'][0]['id']}/more-rooms/", {
                'rooms': [{'room_type_id': data['rooms'][0]['room_type'], 'adults': 1}]}, format='json')
        assert added.status_code == 201
        assert told.count() == 2 and f"{len(data['rooms']) + 1} rooms" in told.order_by('-pk')[0].message
        with h['run']():
            h['api'].post(f"{URL}{data['id']}/cancel/")
        assert Notification.objects.filter(user=colleague, kind='BOOKING_CANCELLED').count() == 1


def test_free_rooms_after_the_booking(h):
    book(h)
    day = h['today'] + timedelta(days=3)
    free = [AvailabilityService.room_type_free_count(h['hotel'].pk, rt.pk, day, day + timedelta(days=1)) for rt in (h['rt'], h['sea'])]
    assert free == [2, 1] and not mail.outbox
