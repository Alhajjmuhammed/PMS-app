"""
The hotel's clock (Property.timezone): settings, and "today" / payment days around
midnight in Tanzania (21:00 UTC), while the server runs in UTC.
"""
from datetime import date, datetime, timedelta
from datetime import timezone as dt_tz
from decimal import Decimal
from unittest import mock

import pytest
from django.utils import timezone

from apps.billing.models import ChargeCode, Folio, FolioCharge, Invoice, Payment
from apps.core.tasks import night_audit_dates, run_night_audit
from apps.guests.models import Guest
from apps.notifications.models import EmailLog, GuestEmailSettings
from apps.notifications.tasks import send_arrival_reminders
from apps.housekeeping.models import HousekeepingTask
from apps.properties.models import Property, SystemSetting
from apps.reports.models import DailyStatistics, NightAudit
from apps.reservations.models import Reservation
from tests.test_fixes_billing_frontdesk_pos import client_for
from tests.test_invoice_document import make_bill


@pytest.fixture(autouse=True)
def server_in_utc(settings):
    settings.TIME_ZONE = 'UTC'


DAR = 'Africa/Dar_es_Salaam'
D15, D16 = date(2026, 12, 15), date(2026, 12, 16)


def utc(day, hour, minute=0, second=0):
    return datetime(2026, 12, day, hour, minute, second, tzinfo=dt_tz.utc)


def at(moment):
    return mock.patch('django.utils.timezone.now', return_value=moment)


def bill(code, zone=DAR):
    h = make_bill(code)
    Property.objects.filter(pk=h['hotel'].pk).update(timezone=zone)
    h['hotel'].refresh_from_db()
    return h


def pay(folio, moment, amount):
    return Payment.objects.create(folio=folio, amount=Decimal(amount), payment_method='CASH', payment_date=moment)


class TestSetting:
    def test_new_properties_are_in_tanzania(self):
        prop = Property.objects.create(name='N', code='TZNEW')
        assert prop.timezone == DAR and SystemSetting().timezone == DAR

    def test_who_may_change_it(self):
        h = bill('TZA', 'UTC')
        link = f"/api/v1/properties/{h['hotel'].pk}/"
        manager, _ = client_for(h['hotel'], 'm@tza.test')
        desk, _ = client_for(h['hotel'], 'd@tza.test', 'FRONT_DESK')
        other, _ = client_for(bill('TZB')['hotel'], 'm@tzb.test')
        assert desk.patch(link, {'timezone': DAR}, format='json').status_code == 403
        assert other.patch(link, {'timezone': DAR}, format='json').status_code == 404
        h['hotel'].refresh_from_db()
        assert h['hotel'].timezone == 'UTC'
        assert manager.patch(link, {'timezone': DAR}, format='json').status_code == 200
        h['hotel'].refresh_from_db()
        assert h['hotel'].timezone == DAR
        assert manager.get('/api/v1/auth/me/').data['assigned_property']['timezone'] == DAR

    @pytest.mark.parametrize('zone', ['', 'Dar', '../etc/passwd', 'UTC+3', None])
    def test_unknown_zone_is_refused(self, zone):
        h = bill('TZC')
        c, _ = client_for(h['hotel'], 'm@tzc.test')
        resp = c.patch(f"/api/v1/properties/{h['hotel'].pk}/", {'timezone': zone}, format='json')
        assert resp.status_code == 400 and 'timezone' in resp.data

    def test_system_settings_show_and_change_the_same_one(self):
        h = bill('TZD', 'UTC')
        c, _ = client_for(h['hotel'], 'o@tzd.test', 'ADMIN')
        link = '/api/v1/properties/settings/'
        assert c.get(link).data['timezone'] == 'UTC'
        assert c.post(link, {'timezone': 'Africa/Nairobi'}, format='json').data['timezone'] == 'Africa/Nairobi'
        h['hotel'].refresh_from_db()
        assert h['hotel'].timezone == 'Africa/Nairobi'


# 21:00 UTC is midnight in Dar es Salaam
@pytest.mark.parametrize('moment,today', [
    (utc(15, 20, 59, 59), D15), (utc(15, 21, 0), D16), (utc(15, 23, 59), D16), (utc(16, 0, 0), D16),
])
class TestToday:
    def test_lists_use_the_hotels_day(self, moment, today):
        h = bill('TZE')
        c, user = client_for(h['hotel'], 'm@tze.test')
        for day in (D15, D16):
            HousekeepingTask.objects.create(room=h['room'], task_type='CLEANING', scheduled_date=day, created_by=user)
            Reservation.objects.create(hotel=h['hotel'], guest=h['guest'], status='CONFIRMED', adults=1,
                                       check_in_date=day, check_out_date=day + timedelta(2), total_amount=1)
        with at(moment):
            tasks = c.get('/api/v1/housekeeping/tasks/today/').data['results']
            arrivals = c.get('/api/v1/reservations/arrivals/').data['results']
            stats = c.get('/api/v1/reports/dashboard/').data
        assert [t['scheduled_date'] for t in tasks] == [today.isoformat()]
        assert {a['check_in_date'] for a in arrivals if a['status'] == 'CONFIRMED'} == {today.isoformat()}
        assert stats['date'] == today

    def test_new_records_get_the_hotels_date(self, moment, today):
        h = bill('TZF')
        c, _ = client_for(h['hotel'], 'm@tzf.test')
        guest = Guest.objects.create(first_name='N', last_name='G', home_property=h['hotel'])
        code = ChargeCode.objects.create(code='TZFX', name='X', category='OTHER')
        with at(moment):
            folio = c.post('/api/v1/billing/folios/', {'guest': guest.pk, 'folio_type': 'GUEST'}, format='json')
            assert folio.status_code == 201, folio.data
            row = Folio.objects.get(guest=guest)
            charge = c.post(f'/api/v1/billing/folios/{row.pk}/add-charge/',
                            {'charge_code_id': code.pk, 'unit_price': '5', 'quantity': 1}, format='json')
            invoice = c.post('/api/v1/billing/invoices/', {'folio': h['folio'].pk, 'bill_to_name': 'A'}, format='json')
        assert charge.status_code < 300 and invoice.status_code < 300, (charge.data, invoice.data)
        assert row.open_date == today
        assert FolioCharge.objects.get(folio=row).charge_date == today
        assert Invoice.objects.get(folio=h['folio']).invoice_date == today

    def test_a_hotel_left_on_utc_keeps_the_utc_day(self, moment, today):
        h = bill('TZG', 'UTC')
        c, _ = client_for(h['hotel'], 'm@tzg.test')
        with at(moment):
            assert c.get('/api/v1/reports/dashboard/').data['date'] == moment.date()


class TestPaymentDays:
    def test_payments_count_on_the_hotels_day(self):
        h = bill('TZH')
        c, _ = client_for(h['hotel'], 'm@tzh.test')
        Payment.objects.all().delete()
        pay(h['folio'], utc(14, 21, 0), '1')          # 15th 00:00
        pay(h['folio'], utc(15, 20, 59, 59), '10')    # 15th 23:59:59
        pay(h['folio'], utc(15, 21, 0), '100')        # 16th 00:00
        pay(h['folio'], utc(16, 2, 59), '1000')       # 16th 05:59
        with at(utc(16, 9)):
            rows = c.get('/api/v1/reports/revenue/', {'start': '2026-12-14', 'end': '2026-12-16'}).data['data']
        assert [r['money_received'] for r in rows] == [0, 11, 1100]

    def test_missing_receipts_default_range_at_the_turn_of_the_month(self):
        h = bill('TZI')
        c, _ = client_for(h['hotel'], 'm@tzi.test')
        with at(datetime(2026, 12, 31, 21, 30, tzinfo=dt_tz.utc)):
            data = c.get('/api/v1/billing/fiscal-receipts/missing/').data
        assert (data['start_date'], data['end_date']) == ('2027-01-01', '2027-01-01')

    def test_times_in_answers_are_the_same_moment(self):
        h = bill('TZJ')
        c, _ = client_for(h['hotel'], 'm@tzj.test')
        p = pay(h['folio'], utc(15, 21, 30), '5')
        text = c.get(f'/api/v1/billing/payments/{p.pk}/').json()['payment_date']
        assert text == '2026-12-16T00:30:00+03:00'
        assert datetime.fromisoformat(text) == p.payment_date


class TestNoLeak:
    def test_zone_of_one_hotel_does_not_stay_for_the_next_request(self):
        dar, _ = client_for(bill('TZK')['hotel'], 'm@tzk.test')
        london, _ = client_for(bill('TZL', 'UTC')['hotel'], 'm@tzl.test')
        timezone.activate('Asia/Tokyo')   # left behind by something else on this thread
        with at(utc(15, 22)):
            for _i in range(2):
                assert dar.get('/api/v1/reports/dashboard/').data['date'] == D16
                assert timezone.get_current_timezone_name() == 'UTC'
                assert london.get('/api/v1/reports/dashboard/').data['date'] == D15

    def test_system_admin_gets_the_day_of_the_property_he_works_on(self):
        a, b = bill('TZM'), bill('TZN', 'UTC')
        c, user = client_for(a['hotel'], 'root@tzm.test', 'ADMIN')
        user.is_superuser = True
        user.assigned_property = None
        user.save()
        with at(utc(15, 22)):
            for h, day in ((a, D16), (b, D15)):
                resp = c.get('/api/v1/reports/dashboard/', HTTP_X_PROPERTY_ID=str(h['hotel'].pk))
                assert resp.data['date'] == day


class TestNightAudit:
    @pytest.mark.parametrize('moment,closes', [
        (utc(15, 14, 59), date(2026, 12, 14)),   # 17:59: the day is not over
        (utc(15, 15, 0), D15),                   # 18:00
        (utc(15, 20, 59), D15), (utc(15, 21, 0), D15), (utc(15, 23, 30), D15),   # 02:30 on the 16th
        (utc(16, 5, 0), D15),                    # the morning catch-up run
    ])
    def test_date_closed_by_the_automatic_audit(self, moment, closes):
        h = bill('TZO')
        assert night_audit_dates(h['hotel'], moment) == [closes]

    def test_automatic_audit_after_midnight_does_not_close_the_new_day(self):
        h = bill('TZP')
        arrival = Reservation.objects.create(
            hotel=h['hotel'], guest=h['guest'], status='CONFIRMED', adults=1,
            check_in_date=D16, check_out_date=D16 + timedelta(2), total_amount=1)
        with at(utc(15, 21, 30)):
            run_night_audit(h['hotel'].pk)
        assert list(NightAudit.objects.values_list('business_date', flat=True)) == [D15]
        assert list(DailyStatistics.objects.values_list('date', flat=True)) == [D15]
        arrival.refresh_from_db()
        assert arrival.status == 'CONFIRMED'

    def test_closed_days_are_not_changed_by_a_new_time_zone(self):
        h = bill('TZQ', 'UTC')
        NightAudit.objects.create(property=h['hotel'], business_date=D15, status='COMPLETED', room_revenue=7)
        h['hotel'].timezone = DAR
        h['hotel'].save()
        assert night_audit_dates(h['hotel'], utc(15, 22)) == []          # 01:00 on the 16th: nothing new yet
        assert night_audit_dates(h['hotel'], utc(16, 16)) == [D16]       # no day twice, none left out
        assert NightAudit.objects.get().room_revenue == 7

    def test_reminder_goes_out_for_the_hotels_tomorrow(self):
        h = bill('TZR')
        Guest.objects.filter(pk=h['guest'].pk).update(email='g@tzr.test')
        Reservation.objects.all().delete()
        for day in (D16, date(2026, 12, 17)):
            Reservation.objects.create(hotel=h['hotel'], guest=h['guest'], status='CONFIRMED', adults=1,
                                       check_in_date=day, check_out_date=day + timedelta(1), total_amount=1)
        GuestEmailSettings.objects.create(property=h['hotel'], reminder=True)
        with at(utc(15, 22)):
            send_arrival_reminders()
        log = EmailLog.objects.get(kind='ARRIVAL_REMINDER')
        assert log.related_object_id == Reservation.objects.get(check_in_date='2026-12-17').pk

    def test_sending_to_booking_sites_starts_on_the_hotels_today(self):
        from apps.channels.models import Channel, PropertyChannel
        h = bill('TZS')
        site = PropertyChannel.objects.create(
            property=h['hotel'], property_code='X', channel=Channel.objects.create(name='S', code='S', channel_type='OTA'))
        client, _ = client_for(h['hotel'], 'm@tzs.test')
        link = f'/api/v1/channels/property-channels/{site.pk}/sync/'
        with at(utc(15, 22)):   # the 16th in Tanzania
            assert client.post(link, {'start_date': '2026-12-15'}, format='json').status_code == 400
            assert client.post(link, {'start_date': '2026-12-16'}, format='json').status_code == 409   # not connected
