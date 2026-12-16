"""
Regression tests for: night audit (no-shows, catch-up, per-room idempotency,
overstays, property timezone), manual night audit date rules, OTA webhook,
walk-in conversion, cancel rules, cashier shift totals, check-in / POS locks,
POS tax on post-to-room, front-desk revenue_today, calendar range filter and
POS outlet filtering.
"""
import hashlib
import hmac
import json
from datetime import date, datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest import mock

import pytest
from django.db.models.query import QuerySet
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.billing.models import CashierShift, ChargeCode, Folio, FolioCharge, Payment
from apps.channels.models import (
    Channel, ChannelReservation, PropertyChannel, RoomTypeMapping, SyncLog,
)
from apps.core.business_date import audit_business_date
from apps.core.tasks import run_night_audit
from apps.frontdesk.models import CheckIn, WalkIn
from apps.guests.models import Guest
from apps.pos.models import MenuCategory, MenuItem, Outlet, POSOrder
from apps.properties.models import Property, TaxConfiguration
from apps.reports.models import NightAudit
from apps.reservations.models import Reservation, ReservationRoom
from apps.reservations.services import AvailabilityService
from apps.rooms.models import Room, RoomType

# A fixed "now": 23:30 UTC on 2026-12-10 (properties default to UTC)
NOW = datetime(2026, 12, 10, 23, 30, tzinfo=dt_timezone.utc)
D = date(2026, 12, 10)


def make_hotel(code, rooms=2, tz='UTC'):
    hotel = Property.objects.create(name=f'Hotel {code}', code=code, total_rooms=rooms,
                                    timezone=tz)
    rt = RoomType.objects.create(hotel=hotel, name='Standard', code='STD',
                                 max_occupancy=2, base_rate=100)
    room_objs = [
        Room.objects.create(hotel=hotel, room_type=rt, room_number=str(101 + i),
                            status='VC', is_active=True)
        for i in range(rooms)
    ]
    guest = Guest.objects.create(first_name='Ann', last_name=code, phone='1',
                                 email=f'ann@{code.lower()}.example.com', home_property=hotel)
    return {'hotel': hotel, 'rt': rt, 'rooms': room_objs, 'guest': guest}


def make_res(h, check_in, check_out, status='CONFIRMED', rooms=1, rate=100, assign=False):
    res = Reservation.objects.create(hotel=h['hotel'], guest=h['guest'], status=status,
                                     check_in_date=check_in, check_out_date=check_out)
    nights = (check_out - check_in).days
    for i in range(rooms):
        ReservationRoom.objects.create(
            reservation=res, room_type=h['rt'], rate_per_night=rate, total_rate=rate * nights,
            room=h['rooms'][i] if assign else None)
    return res


def client_for(hotel, email, role='MANAGER'):
    user = User.objects.create_user(email=email, password='x-pass-123', first_name='A',
                                    last_name='B', role=role, assigned_property=hotel)
    c = APIClient()
    c.force_authenticate(user=user)
    return c, user


def folio_for(res, number):
    return Folio.objects.create(folio_number=number, reservation=res, guest=res.guest)


def room_charges(folio):
    return FolioCharge.objects.filter(folio=folio, charge_code__code='ROOM')


@pytest.fixture
def h():
    return make_hotel('AAA')


# ---------------------------------------------------------------------------
# Finding 1 - no-shows can be reinstated; PENDING arrivals handled
# ---------------------------------------------------------------------------
class TestNoShowReinstate:
    def url(self, res):
        return f'/api/v1/reservations/{res.id}/reinstate/'

    def test_manager_reinstates_no_show_and_it_can_check_in(self, h):
        today = datetime.now(dt_timezone.utc).date()
        res = make_res(h, today, today + timedelta(days=2), status='NO_SHOW')
        c, _ = client_for(h['hotel'], 'mgr@a.example.com', 'MANAGER')
        resp = c.post(self.url(res), {'reason': 'late arrival'}, format='json')
        assert resp.status_code == 200, resp.data
        res.refresh_from_db()
        assert res.status == 'CONFIRMED'
        assert res.logs.filter(action='REINSTATED').exists()

        desk, _ = client_for(h['hotel'], 'desk@a.example.com', 'FRONT_DESK')
        ci = desk.post('/api/v1/frontdesk/check-ins/', {
            'reservation': res.id, 'room': h['rooms'][0].id, 'guest': h['guest'].id,
            'expected_check_out': res.check_out_date.isoformat()}, format='json')
        assert ci.status_code == 201, ci.data

    def test_front_desk_cannot_reinstate(self, h):
        today = datetime.now(dt_timezone.utc).date()
        res = make_res(h, today, today + timedelta(days=1), status='NO_SHOW')
        c, _ = client_for(h['hotel'], 'desk@a.example.com', 'FRONT_DESK')
        assert c.post(self.url(res)).status_code == 403

    def test_reinstate_rechecks_availability(self, h):
        today = datetime.now(dt_timezone.utc).date()
        res = make_res(h, today, today + timedelta(days=1), status='NO_SHOW')
        # both rooms were resold meanwhile
        make_res(h, today, today + timedelta(days=1), rooms=2)
        c, _ = client_for(h['hotel'], 'mgr@a.example.com')
        resp = c.post(self.url(res))
        assert resp.status_code == 409
        res.refresh_from_db()
        assert res.status == 'NO_SHOW'

    def test_only_no_show_and_not_after_stay(self, h):
        today = datetime.now(dt_timezone.utc).date()
        c, _ = client_for(h['hotel'], 'mgr@a.example.com')
        confirmed = make_res(h, today, today + timedelta(days=1))
        assert c.post(self.url(confirmed)).status_code == 400
        over = make_res(h, today - timedelta(days=3), today - timedelta(days=1), status='NO_SHOW')
        assert c.post(self.url(over)).status_code == 400

    def test_audit_marks_overdue_pending_and_confirmed_but_not_finished_stays(self, h):
        pending_today = make_res(h, D, D + timedelta(days=2), status='PENDING')
        confirmed_yesterday = make_res(h, D - timedelta(days=1), D + timedelta(days=1))
        old_finished = make_res(h, D - timedelta(days=5), D - timedelta(days=3), status='PENDING')
        tomorrow = make_res(h, D + timedelta(days=1), D + timedelta(days=2), status='PENDING')
        run_night_audit(property_id=h['hotel'].id, now=NOW)
        for r in (pending_today, confirmed_yesterday, old_finished, tomorrow):
            r.refresh_from_db()
        assert pending_today.status == 'NO_SHOW'
        assert confirmed_yesterday.status == 'NO_SHOW'
        assert old_finished.status == 'PENDING'      # stay over: holds no inventory, untouched
        assert tomorrow.status == 'PENDING'
        # inventory released for tonight
        assert AvailabilityService.room_type_free_count(
            h['hotel'].id, h['rt'].id, D, D + timedelta(days=1)) == 2


# ---------------------------------------------------------------------------
# Finding 2 - night audit catch-up, idempotency, overstays, timezone
# ---------------------------------------------------------------------------
class TestNightAuditTask:
    def test_catches_up_missed_dates(self, h):
        NightAudit.objects.create(property=h['hotel'], business_date=D - timedelta(days=3),
                                  status='COMPLETED')
        res = make_res(h, D - timedelta(days=5), D + timedelta(days=3), status='CHECKED_IN',
                       assign=True)
        folio = folio_for(res, 'F-CATCH')
        results = run_night_audit(property_id=h['hotel'].id, now=NOW)
        assert [r['business_date'] for r in results] == [
            (D - timedelta(days=2)).isoformat(), (D - timedelta(days=1)).isoformat(),
            D.isoformat()]
        assert set(room_charges(folio).values_list('charge_date', flat=True)) == {
            D - timedelta(days=2), D - timedelta(days=1), D}
        # re-running changes nothing
        assert run_night_audit(property_id=h['hotel'].id, now=NOW) == []
        assert room_charges(folio).count() == 3

    def test_catch_up_is_bounded_and_first_run_only_does_business_date(self, h):
        assert [r['business_date'] for r in run_night_audit(
            property_id=h['hotel'].id, now=NOW)] == [D.isoformat()]
        other = make_hotel('BBB')
        NightAudit.objects.create(property=other['hotel'], business_date=D - timedelta(days=30),
                                  status='COMPLETED')
        results = run_night_audit(property_id=other['hotel'].id, now=NOW)
        assert len(results) == 7
        assert results[0]['business_date'] == (D - timedelta(days=6)).isoformat()

    def test_every_room_of_multi_room_reservation_is_charged(self, h):
        res = make_res(h, D, D + timedelta(days=2), status='CHECKED_IN', rooms=2, assign=True)
        folio = folio_for(res, 'F-MULTI')
        run_night_audit(property_id=h['hotel'].id, now=NOW)
        assert room_charges(folio).filter(charge_date=D).count() == 2
        folio.refresh_from_db()
        assert folio.total_charges == Decimal('200')

    def test_other_room_coded_charge_does_not_hide_the_night(self, h):
        res = make_res(h, D, D + timedelta(days=2), status='CHECKED_IN', assign=True)
        folio = folio_for(res, 'F-UPG')
        code, _ = ChargeCode.objects.get_or_create(code='ROOM', defaults={
            'name': 'Room Rate', 'category': 'ROOM'})
        FolioCharge.objects.create(folio=folio, charge_code=code, description='Upgrade fee',
                                   unit_price=30, quantity=1, charge_date=D)
        run_night_audit(property_id=h['hotel'].id, now=NOW)
        assert room_charges(folio).filter(charge_date=D).count() == 2

    def test_legacy_charge_without_marker_is_not_duplicated(self, h):
        res = make_res(h, D, D + timedelta(days=2), status='CHECKED_IN', assign=True)
        folio = folio_for(res, 'F-LEG')
        code, _ = ChargeCode.objects.get_or_create(code='ROOM', defaults={
            'name': 'Room Rate', 'category': 'ROOM'})
        FolioCharge.objects.create(folio=folio, charge_code=code,
                                   description=f'Room rate for {D} - Room 101',
                                   unit_price=100, quantity=1, charge_date=D)
        run_night_audit(property_id=h['hotel'].id, now=NOW)
        assert room_charges(folio).filter(charge_date=D).count() == 1

    def test_overstay_is_charged(self, h):
        res = make_res(h, D - timedelta(days=2), D, status='CHECKED_IN', assign=True, rate=80)
        folio = folio_for(res, 'F-OVER')
        run_night_audit(property_id=h['hotel'].id, now=NOW)
        charge = room_charges(folio).get(charge_date=D)
        assert charge.amount == Decimal('80')

    def test_business_date_uses_property_timezone(self):
        tokyo = make_hotel('TYO', tz='Asia/Tokyo')
        utc = make_hotel('UTC')
        now = datetime(2026, 12, 10, 14, 30, tzinfo=dt_timezone.utc)  # 23:30 in Tokyo
        assert audit_business_date(tokyo['hotel'], now) == D
        # 14:30 UTC is before the cutoff: the UTC hotel can only close yesterday
        assert audit_business_date(utc['hotel'], now) == D - timedelta(days=1)

    def test_run_after_midnight_does_not_no_show_the_new_days_arrivals(self, h):
        NightAudit.objects.create(property=h['hotel'], business_date=D - timedelta(days=1),
                                  status='COMPLETED')
        todays = make_res(h, D + timedelta(days=1), D + timedelta(days=2))
        after_midnight = datetime(2026, 12, 11, 1, 0, tzinfo=dt_timezone.utc)
        results = run_night_audit(property_id=h['hotel'].id, now=after_midnight)
        assert [r['business_date'] for r in results] == [D.isoformat()]
        todays.refresh_from_db()
        assert todays.status == 'CONFIRMED'


class TestCheckInPostsPerRoom:
    def test_check_in_charges_and_audit_does_not_double_charge(self, h):
        today = datetime.now(dt_timezone.utc).date()
        res = make_res(h, today, today + timedelta(days=2))
        c, _ = client_for(h['hotel'], 'desk@a.example.com', 'FRONT_DESK')
        resp = c.post('/api/v1/frontdesk/check-in/', {
            'reservation_id': res.id, 'room_id': h['rooms'][0].id}, format='json')
        assert resp.status_code == 201, resp.data
        folio = Folio.objects.get(reservation=res)
        assert room_charges(folio).count() == 1
        charge = room_charges(folio).get()
        assert charge.reference.startswith('ROOMNIGHT:')
        now = datetime.combine(charge.charge_date, datetime.min.time(),
                               tzinfo=dt_timezone.utc) + timedelta(hours=23, minutes=30)
        run_night_audit(property_id=h['hotel'].id, now=now)
        assert room_charges(folio).count() == 1


# ---------------------------------------------------------------------------
# Finding 3 - manual night audit date rules
# ---------------------------------------------------------------------------
def _fixed_now(hour):
    return lambda prop, now=None: datetime(2026, 12, 11, hour, 0, tzinfo=dt_timezone.utc)


class TestManualNightAuditDates:
    URL = '/api/v1/reports/night-audits/'

    def test_future_date_rejected(self, h):
        c, _ = client_for(h['hotel'], 'mgr@a.example.com')
        with mock.patch('apps.core.business_date.property_now', _fixed_now(23)):
            resp = c.post(self.URL, {'business_date': '2026-12-12', 'property': h['hotel'].id}, format='json')
        assert resp.status_code == 400
        assert not NightAudit.objects.exists()

    def test_today_before_cutoff_needs_admin_force(self, h):
        mgr, _ = client_for(h['hotel'], 'mgr@a.example.com', 'MANAGER')
        adm, _ = client_for(h['hotel'], 'adm@a.example.com', 'ADMIN')
        with mock.patch('apps.core.business_date.property_now', _fixed_now(10)):
            body = {'business_date': '2026-12-11', 'property': h['hotel'].id}
            assert mgr.post(self.URL, body, format='json').status_code == 400
            assert mgr.post(self.URL, {**body, 'force': True}, format='json').status_code == 400
            assert adm.post(self.URL, body, format='json').status_code == 400
            resp = adm.post(self.URL, {**body, 'force': True}, format='json')
            assert resp.status_code == 201, resp.data
        with mock.patch('apps.core.business_date.property_now', _fixed_now(22)):
            other = make_hotel('BBB')
            mgr_b, _ = client_for(other['hotel'], 'mgr@b.example.com', 'MANAGER')
            assert mgr_b.post(self.URL, {'business_date': '2026-12-11',
                                         'property': other['hotel'].id},
                              format='json').status_code == 201

    def test_start_refuses_future_audit(self, h):
        audit = NightAudit.objects.create(property=h['hotel'], business_date=date(2026, 12, 20))
        c, _ = client_for(h['hotel'], 'mgr@a.example.com')
        with mock.patch('apps.core.business_date.property_now', _fixed_now(23)):
            resp = c.post(f'{self.URL}{audit.id}/start/', {}, format='json')
        assert resp.status_code == 400
        audit.refresh_from_db()
        assert audit.status == 'PENDING'

    def test_manual_audit_charges_each_room(self, h):
        res = make_res(h, D, D + timedelta(days=2), status='CHECKED_IN', rooms=2, assign=True)
        folio = folio_for(res, 'F-MAN')
        audit = NightAudit.objects.create(property=h['hotel'], business_date=D)
        c, _ = client_for(h['hotel'], 'mgr@a.example.com')
        resp = c.post(f'{self.URL}{audit.id}/start/', {}, format='json')
        assert resp.status_code == 200, resp.data
        assert room_charges(folio).filter(charge_date=D).count() == 2

    def test_manual_audit_follows_automatic_rules(self, h):
        # overstay: still checked in on its check-out date -> charged, counted
        over = make_res(h, D - timedelta(days=2), D, status='CHECKED_IN', assign=True, rate=80)
        over_folio = folio_for(over, 'F-MOVR')
        # unconfirmed arrival due today, and a confirmed one due yesterday
        pending = make_res(h, D, D + timedelta(days=2), status='PENDING')
        late = make_res(h, D - timedelta(days=1), D + timedelta(days=1), status='CONFIRMED')
        # stay already over: left alone
        past = make_res(h, D - timedelta(days=3), D, status='CONFIRMED')
        # future arrival: left alone
        future = make_res(h, D + timedelta(days=1), D + timedelta(days=2), status='CONFIRMED')
        audit = NightAudit.objects.create(property=h['hotel'], business_date=D)
        c, _ = client_for(h['hotel'], 'mgr@a.example.com')
        resp = c.post(f'{self.URL}{audit.id}/start/', {}, format='json')
        assert resp.status_code == 200, resp.data
        assert room_charges(over_folio).get(charge_date=D).amount == Decimal('80')
        for res, expected in ((pending, 'NO_SHOW'), (late, 'NO_SHOW'),
                              (past, 'CONFIRMED'), (future, 'CONFIRMED')):
            res.refresh_from_db()
            assert res.status == expected, (res.check_in_date, res.status)
        audit.refresh_from_db()
        assert audit.rooms_sold == 1


# ---------------------------------------------------------------------------
# Finding 4 - OTA webhook
# ---------------------------------------------------------------------------
SECRET = 'whsec-test'


@pytest.fixture
def ota(h):
    channel = Channel.objects.create(name='Test OTA', code='TESTOTA', channel_type='OTA')
    pc = PropertyChannel.objects.create(property=h['hotel'], channel=channel,
                                        property_code='P1', webhook_secret=SECRET)
    RoomTypeMapping.objects.create(property_channel=pc, room_type=h['rt'],
                                   channel_room_code='STD', channel_room_name='Std')
    return {**h, 'pc': pc, 'channel': channel}


def send(pc, payload):
    body = json.dumps(payload).encode()
    sig = hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    return APIClient().post(f'/api/v1/channels/webhook/{pc.id}/', data=body,
                            content_type='application/json',
                            HTTP_X_HUB_SIGNATURE_256=f'sha256={sig}')


def booking(bid='B1', code='STD', ci='2027-01-10', co='2027-01-12', email='guest@x.example.com',
            **extra):
    return {'guest': {'first_name': 'Gus', 'last_name': 'T', 'email': email},
            'reservation': {'id': bid, 'room_type_code': code, 'check_in': ci,
                            'check_out': co, 'rate_per_night': '120', 'total_amount': '240',
                            **extra}}


class TestOTAWebhook:
    def test_booking_consumes_room_type_inventory_and_is_property_scoped(self, ota):
        other = make_hotel('BBB')
        Guest.objects.create(first_name='Other', last_name='Hotel', phone='2',
                             email='guest@x.example.com', home_property=other['hotel'])
        ci, co = date(2027, 1, 10), date(2027, 1, 12)
        before = AvailabilityService.room_type_free_count(ota['hotel'].id, ota['rt'].id, ci, co)
        resp = send(ota['pc'], booking())
        assert resp.status_code == 201, resp.content
        res = Reservation.objects.get(pk=resp.data['reservation_id'])
        rr = res.rooms.get()
        assert rr.room_type_id == ota['rt'].id and rr.room is None
        assert rr.total_rate == Decimal('240') and rr.rate_per_night == Decimal('120')
        assert res.status == 'CONFIRMED' and res.channel_id == ota['channel'].id
        assert res.guest.home_property_id == ota['hotel'].id
        assert AvailabilityService.room_type_free_count(
            ota['hotel'].id, ota['rt'].id, ci, co) == before - 1
        assert SyncLog.objects.filter(status='success').exists()

    def test_duplicate_is_idempotent(self, ota):
        first = send(ota['pc'], booking())
        again = send(ota['pc'], booking())
        assert again.status_code == 200, again.content
        assert again.data['reservation_id'] == first.data['reservation_id']
        assert Reservation.objects.count() == 1

    def test_unknown_room_code_is_4xx_and_logged(self, ota):
        resp = send(ota['pc'], booking(code='NOPE'))
        assert resp.status_code == 400
        assert Reservation.objects.count() == 0
        assert SyncLog.objects.filter(status='failed').exists()

    def test_bad_dates_are_4xx(self, ota):
        assert send(ota['pc'], booking(ci='2027-01-12', co='2027-01-10')).status_code == 400
        assert send(ota['pc'], booking(ci='garbage')).status_code == 400

    def test_cancellation(self, ota):
        created = send(ota['pc'], booking())
        resp = send(ota['pc'], booking(status='cancelled'))
        assert resp.status_code == 200, resp.content
        res = Reservation.objects.get(pk=created.data['reservation_id'])
        assert res.status == 'CANCELLED'
        assert ChannelReservation.objects.get().status == 'CANCELLED'
        assert send(ota['pc'], booking(bid='UNKNOWN', status='cancelled')).status_code == 404

    def test_modification_changes_dates(self, ota):
        created = send(ota['pc'], booking())
        resp = send(ota['pc'], booking(ci='2027-01-11', co='2027-01-14', total_amount='360'))
        assert resp.status_code == 200, resp.content
        assert resp.data['outcome'] == 'modified'
        res = Reservation.objects.get(pk=created.data['reservation_id'])
        assert (res.check_in_date, res.check_out_date) == (date(2027, 1, 11), date(2027, 1, 14))
        assert res.total_amount == Decimal('360')

    def test_overbooking_is_stored_pending_and_logged(self, ota):
        make_res(ota, date(2027, 1, 10), date(2027, 1, 12), rooms=2)
        resp = send(ota['pc'], booking())
        assert resp.status_code == 201, resp.content
        assert resp.data['outcome'] == 'overbooked'
        res = Reservation.objects.get(pk=resp.data['reservation_id'])
        assert res.status == 'PENDING' and 'OVERBOOKED' in res.internal_notes
        assert SyncLog.objects.filter(status='partial').exists()


# ---------------------------------------------------------------------------
# Finding 5 - walk-in conversion
# ---------------------------------------------------------------------------
class TestWalkInConversion:
    def _walk_in(self, h, rate='90'):
        today = datetime.now(dt_timezone.utc).date()
        return WalkIn.objects.create(property=h['hotel'], first_name='W', last_name='I',
                                     phone='5', room_type=h['rt'], check_in_date=today,
                                     check_out_date=today + timedelta(days=3),
                                     rate_per_night=Decimal(rate))

    def test_conversion_prices_the_stay(self, h):
        wi = self._walk_in(h)
        c, _ = client_for(h['hotel'], 'mgr@a.example.com')
        resp = c.post(f'/api/v1/frontdesk/walk-ins/{wi.id}/convert/')
        assert resp.status_code == 200, resp.data
        res = Reservation.objects.get(pk=resp.data['reservation_id'])
        assert res.total_amount == Decimal('270')
        assert res.rooms.get().total_rate == Decimal('270')

    def test_conversion_checks_availability(self, h):
        today = datetime.now(dt_timezone.utc).date()
        make_res(h, today, today + timedelta(days=1), rooms=2)
        wi = self._walk_in(h)
        c, _ = client_for(h['hotel'], 'mgr@a.example.com')
        resp = c.post(f'/api/v1/frontdesk/walk-ins/{wi.id}/convert/')
        assert resp.status_code == 409
        wi.refresh_from_db()
        assert not wi.is_converted


# ---------------------------------------------------------------------------
# Finding 6 - cancel rules
# ---------------------------------------------------------------------------
@pytest.mark.parametrize('status', ['CHECKED_OUT', 'NO_SHOW', 'CANCELLED'])
def test_cannot_cancel_closed_reservation(h, status):
    today = datetime.now(dt_timezone.utc).date()
    res = make_res(h, today, today + timedelta(days=1), status=status)
    c, _ = client_for(h['hotel'], 'desk@a.example.com', 'FRONT_DESK')
    assert c.post(f'/api/v1/reservations/{res.id}/cancel/').status_code == 400
    res.refresh_from_db()
    assert res.status == status


# ---------------------------------------------------------------------------
# Finding 7 - cashier shift
# ---------------------------------------------------------------------------
class TestCashierShift:
    def test_close_uses_own_cash_payments_only(self, h):
        today = datetime.now(dt_timezone.utc).date()
        res = make_res(h, today, today + timedelta(days=1))
        # OTA-style guest whose home property is elsewhere: folio is still ours
        other = make_hotel('BBB')
        res.guest = Guest.objects.create(first_name='O', last_name='T', phone='9',
                                         home_property=other['hotel'])
        res.save()
        folio = folio_for(res, 'F-CASH')
        c, cashier = client_for(h['hotel'], 'cash@a.example.com', 'ACCOUNTANT')
        _, colleague = client_for(h['hotel'], 'col@a.example.com', 'ACCOUNTANT')
        shift = CashierShift.objects.create(user=cashier, property=h['hotel'],
                                            shift_start=timezone.now() - timedelta(hours=1),
                                            opening_balance=Decimal('100'))
        Payment.objects.create(folio=folio, payment_method='CASH', amount=Decimal('50'),
                               received_by=cashier)
        Payment.objects.create(folio=folio, payment_method='CREDIT_CARD', amount=Decimal('70'),
                               received_by=cashier)
        Payment.objects.create(folio=folio, payment_method='CASH', amount=Decimal('500'),
                               received_by=colleague)
        resp = c.post(f'/api/v1/billing/cashier-shifts/{shift.id}/close/',
                      {'closing_balance': '150'}, format='json')
        assert resp.status_code == 200, resp.data
        shift.refresh_from_db()
        assert shift.total_cash_received == Decimal('50')
        assert shift.total_card_received == Decimal('70')
        assert shift.variance == Decimal('0')
        assert shift.is_balanced is True
        # The response must agree with variance: card money is not in the drawer
        assert Decimal(str(resp.data['expected_closing'])) == Decimal('150')

        summary = c.get(f'/api/v1/billing/cashier-shifts/{shift.id}/summary/')
        assert summary.status_code == 200
        assert summary.data['summary']['total_amount'] == 120.0


# ---------------------------------------------------------------------------
# Finding 8 - locks
# ---------------------------------------------------------------------------
def _spy_select_for_update():
    calls = []
    original = QuerySet.select_for_update

    def spy(self, *args, **kwargs):
        calls.append(self.model)
        return original(self, *args, **kwargs)
    return calls, mock.patch.object(QuerySet, 'select_for_update', spy)


class TestLocks:
    def test_check_in_rechecks_room_under_lock(self, h):
        """A room taken between validation and save is refused."""
        today = datetime.now(dt_timezone.utc).date()
        res = make_res(h, today, today + timedelta(days=1))
        c, _ = client_for(h['hotel'], 'desk@a.example.com', 'FRONT_DESK')
        from api.v1.frontdesk import checkin_serializers

        def stale(room, *args, **kwargs):
            # validation still sees the room free while another desk fills it
            Room.objects.filter(pk=room.pk).update(status='OC', fo_status='OCCUPIED')
            return None
        with mock.patch.object(checkin_serializers, 'room_blocker', stale):
            resp = c.post('/api/v1/frontdesk/check-ins/', {
                'reservation': res.id, 'room': h['rooms'][0].id, 'guest': h['guest'].id,
                'expected_check_out': res.check_out_date.isoformat()}, format='json')
        assert resp.status_code == 400
        assert not CheckIn.objects.exists()

    def test_legacy_check_in_locks_room(self, h):
        today = datetime.now(dt_timezone.utc).date()
        res = make_res(h, today, today + timedelta(days=1))
        c, _ = client_for(h['hotel'], 'desk@a.example.com', 'FRONT_DESK')
        calls, patcher = _spy_select_for_update()
        with patcher:
            resp = c.post('/api/v1/frontdesk/check-in/', {
                'reservation_id': res.id, 'room_id': h['rooms'][0].id}, format='json')
        assert resp.status_code == 201, resp.data
        assert Room in calls and Reservation in calls

    def test_post_to_room_locks_order_and_posts_once(self, h):
        today = datetime.now(dt_timezone.utc).date()
        res = make_res(h, today, today + timedelta(days=1), status='CHECKED_IN')
        ci = CheckIn.objects.create(reservation=res, room=h['rooms'][0], guest=h['guest'],
                                    expected_check_out=res.check_out_date,
                                    registration_number='REG-L')
        folio = folio_for(res, 'F-POS')
        outlet = Outlet.objects.create(property=h['hotel'], name='Bar', code='BAR',
                                       outlet_type='BAR')
        cat = MenuCategory.objects.create(outlet=outlet, name='Drinks')
        item = MenuItem.objects.create(category=cat, name='Juice', price=Decimal('50'))
        c, _ = client_for(h['hotel'], 'pos@a.example.com', 'POS_STAFF')
        order = c.post('/api/v1/pos/orders/', {
            'outlet': outlet.id, 'check_in': ci.id,
            'items': [{'menu_item': item.id, 'quantity': 1}]}, format='json').data
        calls, patcher = _spy_select_for_update()
        with patcher:
            first = c.post(f"/api/v1/pos/orders/{order['id']}/post-to-room/")
        second = c.post(f"/api/v1/pos/orders/{order['id']}/post-to-room/")
        assert first.status_code == 200, first.data
        assert second.status_code == 400
        assert POSOrder in calls
        assert FolioCharge.objects.filter(folio=folio, reference=str(order['id'])).count() == 1


# ---------------------------------------------------------------------------
# Finding 9 - POS tax kept on the folio charge
# ---------------------------------------------------------------------------
class TestPOSTax:
    def test_folio_gets_order_tax_not_recomputed_tax(self, h):
        TaxConfiguration.objects.create(property=h['hotel'], name='VAT', code='VAT', rate=10,
                                        applies_to_services=True, applies_to_room=False)
        today = datetime.now(dt_timezone.utc).date()
        res = make_res(h, today, today + timedelta(days=1), status='CHECKED_IN')
        ci = CheckIn.objects.create(reservation=res, room=h['rooms'][0], guest=h['guest'],
                                    expected_check_out=res.check_out_date,
                                    registration_number='REG-T')
        folio = folio_for(res, 'F-TAX')
        outlet = Outlet.objects.create(property=h['hotel'], name='Bar', code='BAR',
                                       outlet_type='BAR')
        cat = MenuCategory.objects.create(outlet=outlet, name='Mixed')
        taxed = MenuItem.objects.create(category=cat, name='Beer', price=Decimal('50'),
                                        is_taxable=True)
        untaxed = MenuItem.objects.create(category=cat, name='Water', price=Decimal('50'),
                                          is_taxable=False)
        c, _ = client_for(h['hotel'], 'pos@a.example.com', 'POS_STAFF')
        order = c.post('/api/v1/pos/orders/', {
            'outlet': outlet.id, 'check_in': ci.id,
            'items': [{'menu_item': taxed.id, 'quantity': 1},
                      {'menu_item': untaxed.id, 'quantity': 1}]}, format='json')
        assert order.status_code == 201, order.data
        resp = c.post(f"/api/v1/pos/orders/{order.data['id']}/post-to-room/")
        assert resp.status_code == 200, resp.data
        folio.refresh_from_db()
        assert folio.total_taxes == Decimal('5.00')
        assert folio.total_charges + folio.total_taxes == Decimal('105')

    def test_other_charges_still_compute_tax(self, h):
        TaxConfiguration.objects.create(property=h['hotel'], name='VAT', code='VAT', rate=10,
                                        applies_to_services=True, applies_to_room=False)
        today = datetime.now(dt_timezone.utc).date()
        folio = folio_for(make_res(h, today, today + timedelta(days=1)), 'F-SVC')
        code = ChargeCode.objects.create(code='LAUN', name='Laundry', category='LAUNDRY')
        charge = FolioCharge.objects.create(folio=folio, charge_code=code, description='L',
                                            unit_price=20, quantity=1, tax_amount=0)
        assert charge.tax_amount == Decimal('2')


# ---------------------------------------------------------------------------
# Finding 10 - dashboard revenue_today
# ---------------------------------------------------------------------------
def test_dashboard_money_received_today_counts_todays_payments(h):
    today = datetime.now(dt_timezone.utc).date()
    res = make_res(h, today, today + timedelta(days=1))
    folio = folio_for(res, 'F-REV')
    Payment.objects.create(folio=folio, payment_method='CASH', amount=Decimal('120.40'))
    Payment.objects.create(folio=folio, payment_method='CASH', amount=Decimal('80'),
                           payment_date=timezone.now() - timedelta(days=3))
    other = make_hotel('BBB')
    other_folio = folio_for(make_res(other, today, today + timedelta(days=1)), 'F-OTH')
    Payment.objects.create(folio=other_folio, payment_method='CASH', amount=Decimal('999'))
    # revenue_today needs reports.financial (Dec 2026, test_review_round2): a manager has it
    c, _ = client_for(h['hotel'], 'mgr@a.example.com', 'MANAGER')
    resp = c.get('/api/v1/frontdesk/dashboard-stats/')
    assert resp.status_code == 200
    assert resp.data['money_received_today'] == 120.4
    assert resp.data['revenue_today'] == 0   # nothing was charged


# ---------------------------------------------------------------------------
# Finding 11 - calendar range filter
# ---------------------------------------------------------------------------
def test_reservation_list_calendar_range(h):
    inside = make_res(h, date(2027, 3, 5), date(2027, 3, 8))
    spans_start = make_res(h, date(2027, 2, 27), date(2027, 3, 2))
    spans_end = make_res(h, date(2027, 3, 31), date(2027, 4, 2))
    before = make_res(h, date(2027, 2, 1), date(2027, 2, 3))
    after = make_res(h, date(2027, 4, 5), date(2027, 4, 7))
    c, _ = client_for(h['hotel'], 'desk@a.example.com', 'FRONT_DESK')
    resp = c.get('/api/v1/reservations/', {'check_in_date__gte': '2027-03-01',
                                           'check_out_date__lte': '2027-03-31',
                                           'page_size': 100})
    assert resp.status_code == 200
    rows = resp.data['results'] if isinstance(resp.data, dict) else resp.data
    ids = {r['id'] for r in rows}
    assert {inside.id, spans_start.id, spans_end.id} <= ids
    assert before.id not in ids and after.id not in ids
    assert c.get('/api/v1/reservations/', {'check_in_date__gte': 'bad'}).status_code == 400


# ---------------------------------------------------------------------------
# Finding 12 - POS outlet filter / cross-outlet items
# ---------------------------------------------------------------------------
class TestPOSOutlets:
    def _outlets(self, h):
        bar = Outlet.objects.create(property=h['hotel'], name='Bar', code='BAR', outlet_type='BAR')
        rest = Outlet.objects.create(property=h['hotel'], name='Rest', code='RST',
                                     outlet_type='RESTAURANT')
        beer = MenuItem.objects.create(category=MenuCategory.objects.create(outlet=bar, name='B'),
                                       name='Beer', price=Decimal('5'))
        soup = MenuItem.objects.create(category=MenuCategory.objects.create(outlet=rest, name='R'),
                                       name='Soup', price=Decimal('7'))
        return bar, rest, beer, soup

    def test_available_items_filter_by_outlet(self, h):
        bar, rest, beer, soup = self._outlets(h)
        c, _ = client_for(h['hotel'], 'pos@a.example.com', 'POS_STAFF')
        resp = c.get('/api/v1/pos/menu-items/available/', {'outlet': bar.id})
        rows = resp.data['results'] if isinstance(resp.data, dict) else resp.data
        assert [r['id'] for r in rows] == [beer.id]
        resp = c.get('/api/v1/pos/menu-items/available/')
        rows = resp.data['results'] if isinstance(resp.data, dict) else resp.data
        assert {r['id'] for r in rows} == {beer.id, soup.id}

    def test_order_rejects_item_from_another_outlet(self, h):
        bar, rest, beer, soup = self._outlets(h)
        c, _ = client_for(h['hotel'], 'pos@a.example.com', 'POS_STAFF')
        resp = c.post('/api/v1/pos/orders/', {
            'outlet': bar.id, 'items': [{'menu_item': beer.id, 'quantity': 1},
                                        {'menu_item': soup.id, 'quantity': 1}]}, format='json')
        assert resp.status_code == 400
        assert POSOrder.objects.count() == 0
        order = POSOrder.objects.create(outlet=bar)
        resp = c.post('/api/v1/pos/order-items/', {
            'order': order.id, 'menu_item': soup.id, 'quantity': 1}, format='json')
        assert resp.status_code == 400
        # the older add-item route applies the same rule
        resp = c.post(f'/api/v1/pos/orders/{order.id}/add-item/',
                      {'menu_item_id': soup.id, 'quantity': 1}, format='json')
        assert resp.status_code == 400
        assert order.items.count() == 0
        resp = c.post(f'/api/v1/pos/orders/{order.id}/add-item/',
                      {'menu_item_id': beer.id, 'quantity': 1}, format='json')
        assert resp.status_code == 200, resp.data
        assert order.items.count() == 1
