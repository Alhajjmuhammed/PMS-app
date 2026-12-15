"""
Booking sites: nothing is reported as sent that was not, what would be sent is right, and
bookings that come in are checked (signature, repeats, changes, currency, overbooking).
"""
import hashlib
import hmac
import json
from datetime import date, timedelta
from decimal import Decimal
from importlib import import_module

import pytest
from django.apps import apps as django_apps
from django.test import override_settings
from rest_framework.test import APIClient

from apps.billing.models import ExchangeRate
from apps.channels.models import (
    AvailabilityUpdate, Channel, ChannelReservation, PropertyChannel, RateUpdate, RatePlanMapping,
    RoomTypeMapping, SyncLog,
)
from apps.channels.payloads import availability_payload, rates_payload
from apps.guests.models import Guest
from apps.notifications.models import Notification
from apps.rates.models import RatePlan, RoomRate
from apps.reservations.models import Reservation
from tests.channel_fakes import REFUSED, FakeProvider
from tests.notify_helpers import client_of, make_booking, make_hotel, person

pytestmark = pytest.mark.django_db
BASE = '/api/v1/channels/'
SECRET = 'whsec-test'
FAKE = override_settings(CHANNEL_PROVIDER='tests.channel_fakes.FakeProvider')
DAY = date.today() + timedelta(days=30)


def connect(hotel, room_type, code='TESTOTA', **fields):
    channel, _ = Channel.objects.get_or_create(code=code, defaults={'name': 'Test Site', 'channel_type': 'OTA'})
    pc = PropertyChannel.objects.create(property=hotel, channel=channel, property_code='H1',
                                        webhook_secret=SECRET, **fields)
    RoomTypeMapping.objects.create(property_channel=pc, room_type=room_type, channel_room_code='DLX-1',
                                   channel_room_name='Deluxe')
    return pc


@pytest.fixture(autouse=True)
def fake_provider():
    FakeProvider.sent, FakeProvider.connected, FakeProvider.error = [], True, None


@pytest.fixture
def site(db):
    hotel, room_type = make_hotel('AAA')
    boss = person(hotel, 'boss@aaa.test')
    return {'hotel': hotel, 'rt': room_type, 'pc': connect(hotel, room_type), 'boss': boss, 'api': client_of(boss)}


# -- sending ----------------------------------------------------------------

class TestNotConnected:
    @pytest.mark.parametrize('path', ['sync', 'sync-rates', 'sync-availability'])
    def test_sync_says_not_connected(self, site, path):
        resp = site['api'].post(f"{BASE}property-channels/{site['pc'].pk}/{path}/")
        assert resp.status_code == 409
        assert (resp.data['success'], resp.data['connected'], resp.data['code']) == (False, False, 'NOT_CONNECTED')
        assert 'by hand' in resp.data['message'] and resp.data['total_synced'] == 0
        site['pc'].refresh_from_db()
        assert site['pc'].last_sync is None
        assert set(SyncLog.objects.values_list('status', flat=True)) == {'not_connected'}
        assert not AvailabilityUpdate.objects.exists() and not RateUpdate.objects.exists()

    def test_screens_are_told(self, site):
        row = site['api'].get(f"{BASE}property-channels/{site['pc'].pk}/").data
        assert row['sending_connected'] is False and row['incoming_ready'] is True
        assert 'webhook_secret' not in row and SECRET not in str(row)
        PropertyChannel.objects.update(is_active=False)
        row = site['api'].get(f"{BASE}property-channels/{site['pc'].pk}/").data
        assert (row['incoming_ready'], row['incoming_key_set']) == (False, True)
        PropertyChannel.objects.update(is_active=True, webhook_secret='')
        row = site['api'].get(f"{BASE}property-channels/{site['pc'].pk}/").data
        assert (row['incoming_ready'], row['incoming_key_set']) == (False, False)
        board = site['api'].get(f'{BASE}dashboard/').data
        assert board['sending_connected'] is False and 'by hand' in board['sending_message']

    def test_entries_by_hand_are_not_sent(self, site):
        common = {'property_channel': site['pc'].pk, 'room_type': site['rt'].pk}
        resp = site['api'].post(f'{BASE}availability-updates/', {**common, 'date': DAY, 'availability': 2})
        assert resp.status_code == 201 and resp.data['status'] == 'NOT_SENT'
        resp = site['api'].post(f'{BASE}availability-updates/bulk/',
                                {**common, 'start_date': DAY, 'end_date': DAY, 'availability': 2})
        assert resp.status_code == 201 and resp.data['sent'] is False and 'not sent' in resp.data['message']
        assert set(AvailabilityUpdate.objects.values_list('status', flat=True)) == {'NOT_SENT'}

    @pytest.mark.parametrize('path', ['no.such.Provider', 'tests.channel_fakes.REFUSED'])
    def test_a_wrong_setting_is_not_connected(self, site, path):
        with override_settings(CHANNEL_PROVIDER=path):
            resp = site['api'].post(f"{BASE}property-channels/{site['pc'].pk}/sync/")
        assert resp.status_code == 409 and resp.data['code'] == 'NOT_CONNECTED'

    def test_provider_without_keys_is_not_connected(self, site):
        FakeProvider.connected = False
        with FAKE:
            resp = site['api'].post(f"{BASE}property-channels/{site['pc'].pk}/sync/")
        assert resp.data['code'] == 'NOT_CONNECTED' and FakeProvider.sent == []


@FAKE
def test_connected_provider_gets_both_and_it_is_logged(site):
    resp = site['api'].post(f"{BASE}property-channels/{site['pc'].pk}/sync/",
                            {'start_date': DAY.isoformat(), 'end_date': (DAY + timedelta(days=2)).isoformat()})
    assert resp.status_code == 200, resp.data
    assert resp.data['success'] and resp.data['total_synced'] == 6
    assert [kind for _pk, kind, _payload in FakeProvider.sent] == ['availability', 'rates']
    site['pc'].refresh_from_db()
    assert site['pc'].last_sync is not None
    assert AvailabilityUpdate.objects.filter(status='SENT').count() == 3
    assert set(SyncLog.objects.values_list('status', flat=True)) == {'success'}


@FAKE
@pytest.mark.parametrize('error,shown', [(REFUSED, 'Unknown room code DLX-1'),
                                         (RuntimeError('token=abc'), 'could not be sent')])
def test_refused_is_never_a_success(site, error, shown):
    FakeProvider.error = error
    resp = site['api'].post(f"{BASE}property-channels/{site['pc'].pk}/sync-rates/")
    assert resp.status_code == 409 and resp.data['success'] is False and resp.data['connected'] is True
    assert shown in resp.data['message'] and 'token' not in str(resp.data)
    site['pc'].refresh_from_db()
    assert site['pc'].last_sync is None and not RateUpdate.objects.exists()
    assert SyncLog.objects.get().status == 'failed'


@FAKE
def test_switched_off_and_no_rooms(site):
    PropertyChannel.objects.update(sync_rates=False)
    resp = site['api'].post(f"{BASE}property-channels/{site['pc'].pk}/sync-rates/")
    assert resp.data['code'] == 'SWITCHED_OFF'
    RoomTypeMapping.objects.all().delete()
    resp = site['api'].post(f"{BASE}property-channels/{site['pc'].pk}/sync-availability/")
    assert resp.data['code'] == 'NO_ROOM_TYPES' and FakeProvider.sent == []


@pytest.mark.parametrize('body', [{'start_date': 'x'}, {'start_date': '2020-01-01'},
                                  {'start_date': '2030-01-01', 'end_date': '2029-01-01'},
                                  {'start_date': '2030-01-01', 'end_date': '2039-01-01'}])
def test_bad_dates(site, body):
    assert site['api'].post(f"{BASE}property-channels/{site['pc'].pk}/sync/", body).status_code == 400


class TestTenants:
    def test_other_hotels_connection(self, site):
        hotel, room_type = make_hotel('BBB')
        other = connect(hotel, room_type)
        api = site['api']
        for path in ('sync', 'sync-rates', 'sync-availability'):
            assert api.post(f'{BASE}property-channels/{other.pk}/{path}/').status_code == 404
        row = {'property_channel': other.pk, 'room_type': room_type.pk}
        assert api.post(f'{BASE}availability-updates/', {**row, 'date': DAY, 'availability': 1}).status_code == 400
        new_type = {**row, 'channel_room_code': 'X', 'channel_room_name': 'X'}
        assert api.post(f'{BASE}room-mappings/', new_type).status_code == 400
        client_of(person(hotel, 'boss@bbb.test')).post(f'{BASE}property-channels/{other.pk}/sync/')
        assert SyncLog.objects.count() == 2
        assert api.get(f'{BASE}sync-logs/').data['count'] == 0

    def test_a_connection_cannot_be_moved_to_another_hotel(self, site):
        hotel, _ = make_hotel('BBB')
        site['api'].patch(f"{BASE}property-channels/{site['pc'].pk}/", {'property': hotel.pk})
        site['pc'].refresh_from_db()
        assert site['pc'].property_id == site['hotel'].pk

    def test_cleaner_sees_no_log(self, site):
        cleaner = person(site['hotel'], 'clean@aaa.test', role='HOUSEKEEPING')
        assert client_of(cleaner).get(f'{BASE}sync-logs/').status_code == 403


# -- what would be sent -----------------------------------------------------

def test_availability_payload(site):
    make_booking(site['hotel'], site['rt'], status='CONFIRMED', start=30, nights=2)
    make_booking(site['hotel'], site['rt'], status='CANCELLED', start=30, nights=2)
    payload = availability_payload(site['pc'], DAY, DAY + timedelta(days=2))
    assert payload['property_code'] == 'H1' and payload['channel'] == 'TESTOTA'
    [room] = payload['room_types']
    assert room['room_type_code'] == 'DLX-1'
    # the night of departure is free again
    assert [d['available'] for d in room['availability']] == [1, 1, 2]
    assert room['availability'][0]['date'] == DAY.isoformat()
    site['pc'].min_availability = 1
    assert [d['available'] for d in availability_payload(site['pc'], DAY, DAY + timedelta(days=2))
            ['room_types'][0]['availability']] == [0, 0, 2]
    site['pc'].min_availability, site['pc'].max_availability = 0, 1
    assert [d['available'] for d in availability_payload(site['pc'], DAY, DAY + timedelta(days=2))
            ['room_types'][0]['availability']] == [1, 1, 1]


class TestRatesPayload:
    def nights(self, pc, days=3):
        return rates_payload(pc, DAY, DAY + timedelta(days=days - 1))

    def test_usual_price_in_the_hotels_currency_with_markup(self, site):
        payload = self.nights(site['pc'])
        assert payload['currency'] == 'TZS' and payload['tax_included'] is False
        [plan] = payload['room_types'][0]['rate_plans']
        assert [n['price'] for n in plan['nights']] == ['100000.00'] * 3
        site['pc'].rate_markup = Decimal('12.5')
        assert self.nights(site['pc'])['room_types'][0]['rate_plans'][0]['nights'][0]['price'] == '112500.00'

    def test_each_night_has_its_own_price_and_closed_nights_have_none(self, site):
        plan = RatePlan.objects.create(property=site['hotel'], name='Online', code='ONL',
                                       valid_to=DAY + timedelta(days=2))
        RoomRate.objects.create(rate_plan=plan, room_type=site['rt'], single_rate=80000, double_rate=90000)
        from apps.rates.models import DateRate
        DateRate.objects.create(room_type=site['rt'], rate_plan=plan, date=DAY + timedelta(days=1), rate=150000)
        DateRate.objects.create(room_type=site['rt'], rate_plan=plan, date=DAY + timedelta(days=2), rate=1,
                                is_closed=True)
        RatePlanMapping.objects.create(property_channel=site['pc'], rate_plan=plan, channel_rate_code='R-9',
                                       channel_rate_name='Online')
        [sent] = self.nights(site['pc'], 4)['room_types'][0]['rate_plans']
        assert sent['rate_code'] == 'R-9' and sent['adults'] == 2
        assert [(n['price'], n['closed']) for n in sent['nights']] == [
            ('90000.00', False), ('150000.00', False), (None, True), (None, True)]

    def test_dollar_hotel(self):
        hotel, room_type = make_hotel('USD', currency='USD')
        assert self.nights(connect(hotel, room_type))['currency'] == 'USD'


# -- coming in --------------------------------------------------------------

def message(bid='B1', nights=2, start=DAY, guest=None, **extra):
    return {'guest': guest or {'first_name': 'Gus', 'last_name': 'T', 'email': 'gus@mail.test'},
            'reservation': {'id': bid, 'room_type_code': 'DLX-1', 'check_in': start.isoformat(),
                            'check_out': (start + timedelta(days=nights)).isoformat(), 'adults': 2,
                            'rate_per_night': '120000', 'total_amount': str(120000 * nights), **extra}}


def post(pc, body, secret=SECRET, signature=None):
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    signature = signature or 'sha256=' + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return APIClient().post(f'{BASE}webhook/{pc.pk}/', data=raw, content_type='application/json',
                            HTTP_X_HUB_SIGNATURE_256=signature)


def alerts(user):
    return list(Notification.objects.filter(user=user, kind='BOOKING_PROBLEM').values_list('message', flat=True))


class TestSignature:
    def test_wrong_or_missing(self, site):
        assert post(site['pc'], message(), secret='guess').status_code == 401
        assert post(site['pc'], message(), signature='sha256=é'.encode().decode('latin-1')).status_code == 401
        resp = APIClient().post(f"{BASE}webhook/{site['pc'].pk}/", message(), format='json')
        assert resp.status_code == 401
        assert not Reservation.objects.exists() and not SyncLog.objects.exists()

    def test_no_secret_means_nothing_gets_in(self, site):
        PropertyChannel.objects.update(webhook_secret='')
        assert post(site['pc'], message(), secret='').status_code == 401

    def test_another_hotels_secret(self, site):
        hotel, room_type = make_hotel('BBB')
        other = connect(hotel, room_type)
        PropertyChannel.objects.filter(pk=other.pk).update(webhook_secret='other-secret')
        assert post(other, message()).status_code == 401


class TestIncoming:
    def test_booking_is_stored_and_logged(self, site, django_capture_on_commit_callbacks):
        with django_capture_on_commit_callbacks(execute=True):
            resp = post(site['pc'], message(currency='TZS'))
        assert resp.status_code == 201 and resp.data['outcome'] == 'created'
        res = Reservation.objects.get()
        assert (res.status, res.total_amount, res.adults) == ('CONFIRMED', 240000, 2)
        log = SyncLog.objects.get()
        assert log.status == 'success' and log.property_channel_id == site['pc'].pk
        assert res.confirmation_number in log.message
        assert site['api'].get(f'{BASE}sync-logs/').data['results'][0]['status_display'] == 'Done'
        assert alerts(site['boss']) == []

    @pytest.mark.parametrize('body', [
        b'[1, 2]', b'"x"', b'5', b'{"reservation": [], "guest": {}}', b'{"reservation": {"id": ""}}',
        b'{"reservation": {"id": {"a": 1}}}'])
    def test_unreadable_is_400(self, site, body):
        assert post(site['pc'], body).status_code == 400
        assert not Reservation.objects.exists()

    @pytest.mark.parametrize('extra', [
        {'adults': 'two'}, {'adults': -1}, {'children': 1e9}, {'total_amount': 'NaN'}, {'total_amount': '-5'},
        {'rate_per_night': '1e30'}, {'currency': 'DOLLARS'}, {'check_in': None}, {'check_in': '2027-13-01'},
        {'room_type_code': {'x': 1}}])
    def test_bad_values_are_400(self, site, extra):
        assert post(site['pc'], message(**extra)).status_code == 400
        assert not Reservation.objects.exists() and SyncLog.objects.get().status == 'failed'

    def test_long_and_odd_guest_data(self, site):
        guest = {'first_name': 'A' * 500, 'last_name': None, 'email': 'not an address', 'phone': '1' * 90}
        assert post(site['pc'], message(guest=guest)).status_code == 201
        stored = Guest.objects.get()
        assert (len(stored.first_name), stored.email, len(stored.phone)) == (100, '', 20)

    def test_unknown_room_type_is_told_once(self, site, django_capture_on_commit_callbacks):
        for _ in range(2):   # the site tries again
            with django_capture_on_commit_callbacks(execute=True):
                assert post(site['pc'], message(room_type_code='NOPE')).status_code == 400
        [text] = alerts(site['boss'])
        assert 'B1' in text and 'NOPE' in text

    def test_overbooking_is_kept_told_and_cleared(self, site, django_capture_on_commit_callbacks):
        for _ in range(2):
            make_booking(site['hotel'], site['rt'], status='CONFIRMED', start=30)
        with django_capture_on_commit_callbacks(execute=True):
            resp = post(site['pc'], message())
        assert resp.status_code == 201 and resp.data['outcome'] == 'overbooked'
        res = Reservation.objects.get(pk=resp.data['reservation_id'])
        assert res.status == 'PENDING'
        [text] = alerts(site['boss'])
        assert 'OVERBOOKED' in text and res.confirmation_number in text
        assert site['api'].get(f'{BASE}dashboard/').data['needs_attention'] == 1
        # the guest moves to free dates on the booking site
        resp = post(site['pc'], message(start=DAY + timedelta(days=10)))
        assert resp.data['outcome'] == 'modified'
        res.refresh_from_db()
        assert res.status == 'CONFIRMED'
        assert site['api'].get(f'{BASE}dashboard/').data['needs_attention'] == 0

    def test_change_without_a_free_room_is_refused_and_told(self, site, django_capture_on_commit_callbacks):
        post(site['pc'], message())
        for _ in range(2):
            make_booking(site['hotel'], site['rt'], status='CONFIRMED', start=40)
        with django_capture_on_commit_callbacks(execute=True):
            resp = post(site['pc'], message(start=DAY + timedelta(days=10)))
        assert resp.status_code == 409
        assert Reservation.objects.get(source='OTA').check_in_date == DAY
        assert 'not taken over' in alerts(site['boss'])[0]

    def test_old_message_again_does_not_undo_a_change(self, site, django_capture_on_commit_callbacks):
        first, second = message(), message(nights=3)
        post(site['pc'], first)
        assert post(site['pc'], second).data['outcome'] == 'modified'
        assert post(site['pc'], second).data['outcome'] == 'duplicate'
        with django_capture_on_commit_callbacks(execute=True):
            resp = post(site['pc'], first)
        assert resp.status_code == 200 and resp.data['outcome'] == 'ignored'
        assert Reservation.objects.get().check_out_date == DAY + timedelta(days=3)
        assert 'old message' in alerts(site['boss'])[0]

    def test_repeat_keeps_what_staff_changed(self, site):
        post(site['pc'], message())
        Reservation.objects.update(check_out_date=DAY + timedelta(days=5))
        assert post(site['pc'], message()).data['outcome'] == 'duplicate'
        assert Reservation.objects.get().check_out_date == DAY + timedelta(days=5)

    def test_cancel_then_old_booking_message(self, site):
        post(site['pc'], message())
        assert post(site['pc'], message(status='Canceled')).data['outcome'] == 'cancelled'
        assert post(site['pc'], message(status='Canceled')).data['outcome'] == 'duplicate'
        assert post(site['pc'], message()).data['outcome'] == 'duplicate'
        assert Reservation.objects.get().status == 'CANCELLED'

    def test_cancel_after_check_in_is_told(self, site, django_capture_on_commit_callbacks):
        post(site['pc'], message())
        Reservation.objects.update(status='CHECKED_IN')
        with django_capture_on_commit_callbacks(execute=True):
            assert post(site['pc'], message(status='cancelled')).status_code == 409
        assert len(alerts(site['boss'])) == 1


class TestCurrency:
    def test_converted_at_the_hotels_rate(self, site, django_capture_on_commit_callbacks):
        ExchangeRate.objects.create(property=site['hotel'], base_currency='TZS', second_currency='USD',
                                    unit_currency='USD', rate=2500)
        body = message(currency='usd', rate_per_night='50', total_amount='100')
        with django_capture_on_commit_callbacks(execute=True):
            assert post(site['pc'], body).status_code == 201
        res = Reservation.objects.get()
        assert res.total_amount == 250000 and res.rooms.get().rate_per_night == 125000
        assert 'USD' in res.internal_notes
        kept = ChannelReservation.objects.get()
        assert (kept.total_amount, kept.currency) == (100, 'USD')
        assert alerts(site['boss']) == []
        # a new exchange rate does not turn a repeat into a change
        ExchangeRate.objects.create(property=site['hotel'], base_currency='TZS', second_currency='USD',
                                    unit_currency='USD', rate=2700)
        body['reservation']['special_requests'] = 'late'
        assert post(site['pc'], body).data['outcome'] == 'duplicate'
        assert Reservation.objects.get().total_amount == 250000

    def test_without_a_rate_the_hotels_price_counts_and_staff_are_told(self, site, django_capture_on_commit_callbacks):
        with django_capture_on_commit_callbacks(execute=True):
            resp = post(site['pc'], message(currency='EUR', rate_per_night='50', total_amount='100'))
        assert resp.status_code == 201
        assert Reservation.objects.get().total_amount == 200000   # never 100 shillings
        assert 'EUR' in alerts(site['boss'])[0]
        assert SyncLog.objects.get().status == 'partial'


def test_migration_tells_the_truth_about_old_rows(site):
    from django.utils import timezone
    row = {'property_channel': site['pc'], 'room_type': site['rt'], 'date': DAY}
    AvailabilityUpdate.objects.create(**row, availability=1, status='SENT', sent_at=timezone.now())
    AvailabilityUpdate.objects.create(**row, availability=1, status='FAILED', error_message='old')
    PropertyChannel.objects.update(last_sync=timezone.now())
    SyncLog.objects.create(channel=site['pc'].channel, type='rates', status='success', message='Synced 30')
    SyncLog.objects.create(channel=site['pc'].channel, type='reservations', status='SUCCESS', message='New')
    import_module('apps.channels.migrations.0007_nothing_was_sent').forwards(django_apps, None)
    assert set(AvailabilityUpdate.objects.values_list('status', flat=True)) == {'NOT_SENT', 'FAILED'}
    assert PropertyChannel.objects.get().last_sync is None
    assert set(SyncLog.objects.values_list('type', 'status', 'property_channel')) == {
        ('rates', 'not_connected', site['pc'].pk), ('reservations', 'success', site['pc'].pk)}


# -- setting a site up -------------------------------------------------------

class TestLinks:
    def test_choices_are_the_own_hotels_names_only(self, site):
        other, _ = make_hotel('BBB')
        RatePlan.objects.create(property=site['hotel'], name='Best', code='BAR', rate_type='BAR')
        RatePlan.objects.create(property=site['hotel'], name='Old', code='OLD', rate_type='BAR', is_active=False)
        RatePlan.objects.create(property=other, name='Theirs', code='X', rate_type='BAR')
        data = site['api'].get(f'{BASE}link-choices/').data
        assert [r['id'] for r in data['room_types']] == [site['rt'].pk]
        assert [(r['name'], sorted(r)) for r in data['rate_plans']] == [('Best', ['code', 'id', 'name'])]

    def test_one_room_type_per_code(self, site):
        from apps.rooms.models import RoomType
        second = RoomType.objects.create(hotel=site['hotel'], name='Suite', code='STE', base_rate=1, max_occupancy=2)
        body = {'property_channel': site['pc'].pk, 'room_type': second.pk, 'channel_room_code': 'DLX-1',
                'channel_room_name': 'Suite'}
        resp = site['api'].post(f'{BASE}room-mappings/', body, format='json')
        assert resp.status_code == 400 and 'linked already' in str(resp.data)
        resp = site['api'].post(f'{BASE}room-mappings/', {**body, 'channel_room_code': 'STE-1'}, format='json')
        assert resp.status_code == 201
        url = f"{BASE}room-mappings/{resp.data['id']}/"
        assert site['api'].patch(url, {'channel_room_code': 'DLX-1'}, format='json').status_code == 400
        assert site['api'].patch(url, {'channel_room_code': 'STE-1'}, format='json').status_code == 200

    def test_one_rate_plan_per_code(self, site):
        plans = [RatePlan.objects.create(property=site['hotel'], name=c, code=c, rate_type='BAR') for c in 'AB']
        codes = [site['api'].post(f'{BASE}rate-mappings/', {
            'property_channel': site['pc'].pk, 'rate_plan': p.pk, 'channel_rate_code': 'STD', 'channel_rate_name': 'S',
        }, format='json').status_code for p in plans]
        assert codes == [201, 400]


class TestSecret:
    def renew(self, site, api=None):
        return (api or site['api']).post(f"{BASE}property-channels/{site['pc'].pk}/webhook-secret/")

    def test_new_key_works_and_the_old_one_stops(self, site):
        resp = self.renew(site)
        assert resp.status_code == 201 and resp['Cache-Control'] == 'no-store'
        assert resp.data['renewed'] is True and resp.data['path'] == f"{BASE}webhook/{site['pc'].pk}/"
        assert resp.data['signature_header'] == 'X-Hub-Signature-256'
        assert len(resp.data['secret']) >= 40
        assert post(site['pc'], message()).status_code == 401
        assert post(site['pc'], message(), secret=resp.data['secret']).status_code == 201

    def test_it_is_shown_once_and_written_nowhere(self, site, caplog):
        from apps.accounts.models import ActivityLog
        PropertyChannel.objects.update(webhook_secret='')
        with caplog.at_level('DEBUG'):
            resp = self.renew(site)
        secret = resp.data['secret']
        assert resp.data['renewed'] is False and secret not in caplog.text
        entry = ActivityLog.objects.get(model_name='PropertyChannel')
        assert 'key for incoming bookings made' in entry.description
        assert secret not in f'{entry.description}{entry.extra}'
        for path in ('property-channels/', f"property-channels/{site['pc'].pk}/", 'property-channels/active/',
                     'sync-logs/', 'dashboard/', ''):
            assert secret not in site['api'].get(f'{BASE}{path}').content.decode()

    def test_only_managers_of_the_same_hotel(self, site):
        other, _ = make_hotel('BBB')
        assert self.renew(site, client_of(person(other, 'boss@bbb.test'))).status_code == 404
        assert self.renew(site, client_of(person(site['hotel'], 'desk@aaa.test', role='FRONT_DESK'))).status_code == 403
        assert self.renew(site, APIClient()).status_code in (401, 403)
        site['pc'].refresh_from_db()
        assert site['pc'].webhook_secret == SECRET

    @pytest.mark.parametrize('code', ['BOOKING', 'EXPEDIA', 'AIRBNB', 'ANY'])
    def test_the_named_header_is_the_one_checked(self, code):
        from types import SimpleNamespace
        from apps.channels.webhook_utils import WebhookValidator, signature_header
        good = hmac.new(b'k', b'{}', hashlib.sha256).hexdigest()
        request = SimpleNamespace(body=b'{}', headers={signature_header(code): good})
        assert WebhookValidator.validate_by_channel(request, code, 'k')
