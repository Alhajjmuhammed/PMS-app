"""Emails to guests: when they go out, what is in them, and what happens when mail does not work."""
import smtplib
from datetime import date, datetime, timedelta, timezone as tz
from unittest import mock

import pytest
from django.core import mail
from django.test import override_settings
from django.utils import timezone

from apps.channels.models import Channel
from apps.notifications import guest_email, mailer
from apps.notifications.models import EmailLog, GuestEmailSettings, NotificationTemplate
from apps.properties.models import TaxConfiguration
from apps.rates.models import RatePlan
from apps.reservations.models import Reservation, ReservationRoom
from apps.rooms.models import RoomType

from .notify_helpers import client_of, make_booking, make_hotel, person

S = EmailLog.Status
SMTP = 'django.core.mail.backends.smtp.EmailBackend'


@pytest.fixture
def hotel():
    return make_hotel('AAA')


@pytest.fixture
def desk(hotel):
    return client_of(person(hotel[0], 'desk@aaa.test', 'FRONT_DESK'))


@pytest.fixture
def commit(django_capture_on_commit_callbacks, monkeypatch):
    monkeypatch.setattr("apps.core.background._broker_down_until", 0.0)
    return lambda: django_capture_on_commit_callbacks(execute=True)


def confirm(desk, reservation, commit):
    with commit():
        response = desk.post(f'/api/v1/reservations/{reservation.pk}/confirm/')
    assert response.status_code == 200, response.data


def test_confirming_sends_everything_the_guest_needs(hotel, desk, commit):
    plan = RatePlan.objects.create(property=hotel[0], name='BAR', code='BAR', cancellation_policy='Free until 48 h before')
    booking = make_booking(*hotel, rate_plan=plan)
    TaxConfiguration.objects.create(property=hotel[0], name='VAT', code='VAT', rate=18)
    assert mail.outbox == []
    confirm(desk, booking, commit)
    [message] = mail.outbox
    assert message.to == ['guest@mail.test']
    assert message.reply_to == ['info@aaa.test']
    assert message.from_email.startswith('Hotel AAA <')
    html = message.alternatives[0][0]
    for text in (message.body, html):
        for part in ('Hotel AAA', 'Beach Road 1', '+255700000001', 'Asha Juma', booking.confirmation_number,
                     'Deluxe', '2 adults', '14:00', '12:00', 'Free until 48 h before',
                     'TZS 200,000', 'TZS 36,000', 'TZS 236,000', str(booking.check_in_date.year)):
            assert part in text, part
    log = EmailLog.objects.get()
    assert (log.status, log.kind, log.property, log.to_email) == (S.SENT, 'BOOKING_CONFIRMED', hotel[0], 'guest@mail.test')
    assert log.sent_at


def test_saving_again_or_a_repeated_task_sends_nothing_more(hotel, desk, commit):
    booking = make_booking(*hotel)
    confirm(desk, booking, commit)
    with commit():
        booking.refresh_from_db()
        booking.internal_notes = 'x'
        booking.save()
    mailer.deliver(EmailLog.objects.get().pk)
    mailer.deliver_waiting()
    with commit():
        guest_email.booking_event(booking.pk, 'BOOKING_CONFIRMED')
    assert len(mail.outbox) == 1 and EmailLog.objects.count() == 1


def test_nothing_is_sent_when_the_booking_is_rolled_back(hotel, django_capture_on_commit_callbacks):
    from django.db import transaction
    booking = make_booking(*hotel)
    with django_capture_on_commit_callbacks(execute=True):
        with pytest.raises(RuntimeError), transaction.atomic():
            booking.status = 'CONFIRMED'
            booking.save()
            raise RuntimeError
    assert mail.outbox == [] and not EmailLog.objects.exists()


def test_new_dates_and_room_type_are_told_once(hotel, desk, commit):
    booking = make_booking(*hotel)
    confirm(desk, booking, commit)
    with commit():
        response = desk.patch(f'/api/v1/reservations/{booking.pk}/', {
            'check_in_date': str(booking.check_in_date + timedelta(days=1)),
            'check_out_date': str(booking.check_out_date + timedelta(days=2))}, format='json')
    assert response.status_code == 200, response.data
    assert [m.subject.split(':')[0] for m in mail.outbox] == ['Booking confirmed', 'Booking changed']
    assert 'TZS 300,000' in mail.outbox[1].body
    with commit():
        line = booking.rooms.get()
        line.room_type = RoomType.objects.create(hotel=hotel[0], name='Suite', code='STE', base_rate=1)
        line.save()
    assert len(mail.outbox) == 3 and 'Suite' in mail.outbox[2].body
    with commit():   # other changes are nobody's business
        desk.patch(f'/api/v1/reservations/{booking.pk}/', {'special_requests': 'Late'}, format='json')
    assert len(mail.outbox) == 3


def test_changing_an_unconfirmed_booking_sends_nothing(hotel, desk, commit):
    booking = make_booking(*hotel)
    with commit():
        desk.patch(f'/api/v1/reservations/{booking.pk}/',
                   {'check_out_date': str(booking.check_out_date + timedelta(days=1))}, format='json')
    assert mail.outbox == []


def test_cancelling_is_told_once(hotel, desk, commit):
    booking = make_booking(*hotel, status='CONFIRMED')
    with commit():
        assert desk.post(f'/api/v1/reservations/{booking.pk}/cancel/').status_code == 200
    with commit():
        guest_email.booking_event(booking.pk, 'BOOKING_CANCELLED')
    [message] = mail.outbox
    assert 'cancelled' in message.subject and 'TZS' not in message.body


def test_old_bookings_are_left_alone(hotel, commit):
    booking = make_booking(*hotel, status='CONFIRMED', start=-10)
    with commit():
        booking.status = 'CANCELLED'
        booking.save()
    assert mail.outbox == [] and not EmailLog.objects.exists()


def test_switches_per_hotel(hotel, desk, commit):
    GuestEmailSettings.objects.create(property=hotel[0], on_confirmed=False)
    other = make_hotel('BBB')
    confirm(desk, make_booking(*hotel), commit)
    assert mail.outbox == []
    confirm(client_of(person(other[0], 'desk@bbb.test')), make_booking(*other), commit)
    assert len(mail.outbox) == 1 and mail.outbox[0].reply_to == ['info@bbb.test']


def test_module_switched_off(hotel, desk, commit):
    hotel[0].disabled_modules = ['notifications']
    hotel[0].save()
    confirm(desk, make_booking(*hotel), commit)
    assert mail.outbox == [] and not EmailLog.objects.exists()


@pytest.mark.parametrize('address', ['', 'not-an-address', 'no-reply@site.test', 'noreply.x@site.test', 'INFO@aaa.test'])
def test_no_usable_address_is_written_down(hotel, desk, commit, address):
    booking = make_booking(*hotel, email=address)
    confirm(desk, booking, commit)
    assert mail.outbox == []
    assert EmailLog.objects.get().status == S.NO_ADDRESS
    data = desk.get(f'/api/v1/notifications/guest-emails/reservations/{booking.pk}/').data
    assert data['address'] == '' and data['emails'][0]['status'] == 'NO_ADDRESS'


def test_html_is_escaped_and_headers_cannot_be_added(hotel, desk, commit):
    hotel[0].name = 'Hotel\r\nBcc: spy@evil.test'
    hotel[0].email = 'info@aaa.test'
    hotel[0].save()
    booking = make_booking(*hotel)
    booking.guest.first_name = '<script>alert(1)</script>\r\nBcc: x@evil.test'
    booking.guest.save()
    NotificationTemplate.objects.create(
        property=hotel[0], name='n', template_type='EMAIL', trigger_event='RESERVATION_CONFIRMED',
        subject='Hi {{guest_name}}\nBcc: y@evil.test', body='Karibu {{guest_name}} <b>{{unknown}}</b>')
    confirm(desk, booking, commit)
    [message] = mail.outbox
    raw = message.message()
    assert '\n' not in message.subject and '\r' not in message.subject
    assert raw['Bcc'] is None and message.recipients() == ['guest@mail.test']
    html = message.alternatives[0][0]
    assert '<script>' not in html and '&lt;script&gt;' in html and '<b>' not in html.split('Karibu')[1][:200]
    assert '{{' not in html


def test_own_words_of_the_hotel_are_used_and_the_details_stay(hotel, desk, commit):
    other = make_hotel('BBB')
    for prop, text in ((hotel[0], 'Karibu sana {{guest_name}}'), (other[0], 'Wrong hotel')):
        NotificationTemplate.objects.create(property=prop, name='n', template_type='EMAIL', subject='S {{hotel_name}}',
                                            trigger_event='RESERVATION_CONFIRMED', body=text)
    booking = make_booking(*hotel)
    confirm(desk, booking, commit)
    body = mail.outbox[0].body
    assert mail.outbox[0].subject == 'S Hotel AAA'
    assert 'Karibu sana Asha Juma' in body and booking.confirmation_number in body and 'Wrong hotel' not in body


# ── mail that does not work ──────────────────────────────────────────────────

def test_not_configured_is_said(hotel, desk, commit):
    booking = make_booking(*hotel)
    with override_settings(EMAIL_BACKEND=SMTP, EMAIL_HOST='smtp.gmail.com', EMAIL_HOST_USER='', EMAIL_HOST_PASSWORD=''):
        confirm(desk, booking, commit)
        url = f'/api/v1/notifications/guest-emails/reservations/{booking.pk}/'
        data = desk.get(url).data
        assert data['email_ready'] is False and 'not set up' in data['email_problem']
        assert data['emails'][0]['status'] == 'NOT_SET_UP'
        again = desk.post(url)
        assert again.status_code == 409 and again.data['code'] == 'EMAIL_NOT_SET_UP'


@pytest.mark.parametrize('values,ready', [
    ({'EMAIL_BACKEND': 'django.core.mail.backends.console.EmailBackend'}, False),
    ({'EMAIL_BACKEND': SMTP, 'EMAIL_HOST': 'smtp.x.test', 'EMAIL_HOST_USER': 'a@x.test', 'EMAIL_HOST_PASSWORD': ''}, False),
    ({'EMAIL_BACKEND': SMTP, 'EMAIL_HOST': 'smtp.x.test', 'EMAIL_HOST_USER': 'a@x.test', 'EMAIL_HOST_PASSWORD': 'p'}, True),
    ({'EMAIL_BACKEND': SMTP, 'EMAIL_HOST': 'localhost', 'EMAIL_HOST_USER': '', 'DEFAULT_FROM_EMAIL': 'PMS <pms@x.test>'}, True),
    # the examples of .env.production.template
    ({'EMAIL_BACKEND': SMTP, 'EMAIL_HOST': 'smtp.gmail.com', 'EMAIL_HOST_USER': 'your-email@gmail.com',
      'EMAIL_HOST_PASSWORD': 'your-gmail-app-password'}, False),
])
def test_email_ready(values, ready):
    with override_settings(**values):
        assert mailer.email_ready() is ready


def test_mail_server_down_never_breaks_the_booking_and_is_tried_again(hotel, desk, commit):
    booking = make_booking(*hotel)
    with mock.patch.object(mailer, 'get_connection', side_effect=ConnectionRefusedError('10.0.0.1 secret')):
        confirm(desk, booking, commit)
    booking.refresh_from_db()
    log = EmailLog.objects.get()
    assert booking.status == 'CONFIRMED'
    assert log.status == S.PENDING and log.next_try_at > timezone.now() and 'secret' not in log.error_message
    assert mailer.deliver_waiting() == 0   # not its time yet
    EmailLog.objects.update(next_try_at=timezone.now())
    assert mailer.deliver_waiting() == 1
    assert len(mail.outbox) == 1 and EmailLog.objects.get().status == S.SENT


def test_gives_up_after_the_last_try(hotel, commit):
    booking = make_booking(*hotel, status='CONFIRMED')
    with commit():
        guest_email.booking_event(booking.pk, 'BOOKING_CONFIRMED')
    EmailLog.objects.update(status=S.PENDING)
    with mock.patch.object(mailer, 'get_connection', side_effect=OSError):
        for _ in range(8):
            EmailLog.objects.update(next_try_at=None)
            mailer.deliver_waiting()
    log = EmailLog.objects.get()
    assert log.status == S.FAILED and log.attempts == 1 + len(mailer.RETRY_MINUTES)


def test_refused_address_is_not_tried_again(hotel, desk, commit):
    booking = make_booking(*hotel)
    connection = mock.Mock()
    connection.send_messages.side_effect = smtplib.SMTPRecipientsRefused({'guest@mail.test': (550, b'unknown')})
    with mock.patch.object(mailer, 'get_connection', return_value=connection):
        confirm(desk, booking, commit)
    log = EmailLog.objects.get()
    assert log.status == S.FAILED and 'address' in log.error_message


def test_worker_not_reachable_leaves_the_email_waiting(hotel, desk, commit):
    booking = make_booking(*hotel)
    with override_settings(CELERY_TASK_ALWAYS_EAGER=False), \
            mock.patch('celery.app.base.Celery.send_task', side_effect=OSError('redis down')) as send:
        confirm(desk, booking, commit)
    assert send.called and EmailLog.objects.get().status == S.PENDING
    mailer.deliver_waiting()
    assert len(mail.outbox) == 1


def test_interrupted_sending_is_not_repeated_by_itself(hotel, commit):
    booking = make_booking(*hotel, status='CONFIRMED')
    EmailLog.objects.create(kind='BOOKING_CONFIRMED', status=S.SENDING, property=hotel[0], related_object_type='reservation',
                            related_object_id=booking.pk, claimed_at=timezone.now() - timedelta(hours=1))
    mailer.deliver_waiting()
    assert mail.outbox == [] and EmailLog.objects.get().status == S.FAILED


def test_a_booking_cancelled_meanwhile_gets_only_the_cancellation(hotel, commit):
    booking = make_booking(*hotel)
    with mock.patch.object(mailer, 'enqueue'), commit():
        booking.status = 'CONFIRMED'
        booking.save()
    with commit():
        booking.status = 'CANCELLED'
        booking.save()
    mailer.deliver_waiting()
    assert [m.subject.split(':')[0] for m in mail.outbox] == ['Booking cancelled']


def test_a_change_before_the_confirmation_went_out_is_one_email(hotel, commit):
    booking = make_booking(*hotel)
    with mock.patch.object(mailer, 'enqueue'):
        with commit():
            booking.status = 'CONFIRMED'
            booking.save()
        with commit():
            booking.check_out_date += timedelta(days=1)
            booking.save()
    mailer.deliver_waiting()
    assert len(mail.outbox) == 1 and 'Nights: 3' in mail.outbox[0].body


# ── send again, history, isolation ───────────────────────────────────────────

def test_send_again(hotel, desk, commit):
    booking = make_booking(*hotel)
    url = f'/api/v1/notifications/guest-emails/reservations/{booking.pk}/'
    assert desk.post(url).data['code'] == 'NOT_CONFIRMED'
    confirm(desk, booking, commit)
    assert desk.post(url).data['code'] == 'JUST_SENT'
    EmailLog.objects.update(sent_at=timezone.now() - timedelta(minutes=5))
    with commit():
        response = desk.post(url)
    assert response.status_code == 202
    assert len(mail.outbox) == 2
    data = desk.get(url).data
    assert [e['status'] for e in data['emails']] == ['SENT', 'SENT']
    assert data['emails'][0]['requested_by_name'] == 'desk Staff' and 'body' not in data['emails'][0]


def test_send_again_without_an_address(hotel, desk):
    booking = make_booking(*hotel, status='CONFIRMED', email='')
    response = desk.post(f'/api/v1/notifications/guest-emails/reservations/{booking.pk}/')
    assert response.status_code == 409 and response.data['code'] == 'NO_ADDRESS'


def test_other_hotels_and_people_without_permission(hotel, desk):
    other = make_hotel('BBB')
    foreign = make_booking(*other, status='CONFIRMED')
    url = f'/api/v1/notifications/guest-emails/reservations/{foreign.pk}/'
    assert desk.get(url).status_code == 404 and desk.post(url).status_code == 404
    own = make_booking(*hotel, status='CONFIRMED')
    url = f'/api/v1/notifications/guest-emails/reservations/{own.pk}/'
    cleaner = client_of(person(hotel[0], 'hk@aaa.test', 'HOUSEKEEPING'))
    assert cleaner.get(url).status_code == 403 and cleaner.post(url).status_code == 403
    assert client_of(person(hotel[0], 'acc@aaa.test', 'ACCOUNTANT')).post(url).status_code == 403


def test_settings_api(hotel, desk):
    url = '/api/v1/notifications/guest-emails/settings/'
    manager = client_of(person(hotel[0], 'm@aaa.test'))
    data = manager.get(url).data
    assert (data['on_confirmed'], data['on_changed'], data['on_cancelled'], data['reminder']) == (True, True, True, False)
    assert data['email_ready'] is True and data['reply_to'] == 'info@aaa.test'
    assert manager.patch(url, {'reminder': True, 'on_changed': False}, format='json').data['reminder'] is True
    other = make_hotel('BBB')
    assert client_of(person(other[0], 'm@bbb.test')).get(url).data['reminder'] is False
    assert desk.patch(url, {'reminder': False}, format='json').status_code == 403


# ── reminder, booking sites ──────────────────────────────────────────────────

def test_reminder_uses_the_hotels_own_date_and_goes_once(hotel):
    GuestEmailSettings.objects.create(property=hotel[0], reminder=True)
    other = make_hotel('BBB')   # did not switch it on
    tomorrow = date(2027, 3, 10)
    for prop, room_type in (hotel, other):
        booking = make_booking(prop, room_type, status='CONFIRMED')
        Reservation.objects.filter(pk=booking.pk).update(check_in_date=tomorrow, check_out_date=tomorrow + timedelta(days=1))
    late = datetime(2027, 3, 8, 22, 0, tzinfo=tz.utc)   # already 9 March in Dar es Salaam
    assert guest_email.send_reminders(late - timedelta(hours=3)) == 0
    assert guest_email.send_reminders(late) == 1
    assert guest_email.send_reminders(late) == 0
    [message] = mail.outbox
    assert message.reply_to == ['info@aaa.test'] and 'tomorrow' in message.subject


def test_guests_of_booking_sites(hotel, commit):
    channel = Channel.objects.create(name='Site', code='SITE', channel_type='OTA',
                                     connector_user=person(hotel[0], 'robot@site.test'))

    def arrives(email):
        with commit():
            booking = make_booking(*hotel, email=email, source='OTA', channel=channel)
            booking.status = 'CONFIRMED'
            booking.save()
        return len(mail.outbox)

    assert arrives('robot@site.test') == 0   # the connector's own address
    assert arrives('') == 0
    assert arrives('guest-123@relay.site.test') == 1
    assert 'Taxes' not in mail.outbox[0].body
    GuestEmailSettings.objects.create(property=hotel[0], channel_guests=False)
    assert arrives('guest-124@relay.site.test') == 1


def test_email_written_by_hand_is_really_sent(hotel):
    manager = client_of(person(hotel[0], 'm@aaa.test'))
    response = manager.post('/api/v1/notifications/emails/', {
        'to_email': 'x@y.test', 'subject': 'Hello', 'body': 'Text'}, format='json')
    assert response.status_code == 201
    assert mail.outbox[0].to == ['x@y.test'] and mail.outbox[0].reply_to == ['info@aaa.test']
    assert EmailLog.objects.get().status == S.SENT
    sms = manager.post('/api/v1/notifications/sms/', {'to_number': '255711000111', 'message': 'Hi'}, format='json')
    assert sms.status_code == 201
    from apps.notifications.models import SMSLog
    assert SMSLog.objects.get().status == 'FAILED'


def test_every_language_has_the_keys_of_english():
    from apps.notifications.guest_email_texts import TEXTS, texts_for
    for language, texts in TEXTS.items():
        assert set(texts) == set(TEXTS['en']), language
    assert texts_for('sw-TZ')['total'] and texts_for(None)['total'] == 'Total'


def test_guest_who_chose_swahili_gets_it(hotel, desk, commit):
    booking = make_booking(*hotel)
    url = f'/api/v1/guests/{booking.guest_id}/'
    assert desk.get(url).data['language'] == ''   # the hotel's choice counts
    assert desk.patch(url, {'language': 'fr'}, format='json').status_code == 400
    assert desk.patch(url, {'language': 'sw'}, format='json').data['language'] == 'sw'
    confirm(desk, booking, commit)
    [message] = mail.outbox
    assert message.subject.startswith('Nafasi imethibitishwa: Hotel AAA')
    html = message.alternatives[0][0]
    assert 'lang="sw"' in html
    for text in (message.body, html):
        for part in ('Nafasi yako imethibitishwa', 'Asha Juma', 'watu wazima 2', 'kuanzia saa 14:00', 'TZS 200,000'):
            assert part in text, part
        for part in ('confirmed', 'Arrival', 'Total', 'adults'):
            assert part not in text, part


def test_swahili_texts_have_the_same_values_to_fill_in():
    import string
    from apps.notifications.guest_email_texts import TEXTS

    def names(value):
        if isinstance(value, dict):
            return {k: names(v) for k, v in value.items()}
        return sorted(f[1] for f in string.Formatter().parse(value) if f[1]) if isinstance(value, str) else len(value)
    assert names(TEXTS['sw']) == names(TEXTS['en'])


def test_hotel_chooses_the_language_for_guests_without_one(hotel, desk, commit):
    url = '/api/v1/notifications/guest-emails/settings/'
    manager = client_of(person(hotel[0], 'm2@aaa.test'))
    assert manager.get(url).data['language'] == 'en'
    assert manager.patch(url, {'language': 'fr'}, format='json').status_code == 400
    assert manager.patch(url, {'language': 'sw'}, format='json').data['language'] == 'sw'
    confirm(desk, make_booking(*hotel), commit)
    assert mail.outbox[0].subject.startswith('Nafasi imethibitishwa')
    other = make_booking(*hotel, email='john@x.test')
    other.guest.language = 'en'
    other.guest.save()
    confirm(desk, other, commit)
    assert mail.outbox[1].subject.startswith('Booking confirmed')   # his own choice wins
