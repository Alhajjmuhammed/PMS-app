"""
Emails to guests about their booking: confirmed, changed, cancelled, reminder.

signals.py calls ``booking_event`` once the booking is stored. It writes an EmailLog row
(the queue, see mailer.py) and the worker then calls ``build``. The email is put together
when it is sent, so it always shows the booking as it is at that moment.

The words are in guest_email_texts.py.
"""
import hashlib
import logging
import re
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.template.loader import render_to_string
from django.utils import timezone

from . import mailer
from .guest_email_texts import texts_for
from .models import EmailLog, GuestEmailSettings, NotificationTemplate

logger = logging.getLogger(__name__)

Kind = EmailLog.Kind
Status = EmailLog.Status
RELATED = 'reservation'
RELATED_BOOKING = 'booking'   # a booking of several rooms: one email for all of them

SWITCH = {
    Kind.BOOKING_CONFIRMED: 'on_confirmed',
    Kind.BOOKING_CHANGED: 'on_changed',
    Kind.BOOKING_CANCELLED: 'on_cancelled',
    Kind.ARRIVAL_REMINDER: 'reminder',
}
# Templates a hotel wrote itself (Settings > Email templates) for an email.
OWN_WORDS = {
    Kind.BOOKING_CONFIRMED: 'RESERVATION_CONFIRMED',
    Kind.BOOKING_CANCELLED: 'RESERVATION_CANCELLED',
    Kind.ARRIVAL_REMINDER: 'PRE_ARRIVAL',
}
SHOWS_BOOKING = (Kind.BOOKING_CONFIRMED, Kind.BOOKING_CHANGED)
NO_REPLY = ('noreply', 'donotreply', 'dontreply', 'mailerdaemon')


class CannotSend(Exception):
    """``code`` for programs, the text for people."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


# ── settings ──────────────────────────────────────────────────────────────────

def settings_for(prop):
    return GuestEmailSettings.objects.filter(property=prop).first() or GuestEmailSettings(property=prop)


def module_is_on(prop):
    from api.perms import module_on
    return module_on(prop, 'notifications')


class WholeBooking:
    """
    The rooms of one booking (or some of them) seen as one, with the names of a
    reservation that the emails use.
    """

    def __init__(self, booking, stays=None):
        if stays is None:
            stays = list(booking.reservations.select_related('rate_plan').order_by('pk'))
        self.booking, self.stays = booking, stays
        self.hotel, self.hotel_id, self.guest, self.guest_id = booking.hotel, booking.hotel_id, booking.guest, booking.guest_id
        self.confirmation_number = booking.code
        self.Status, self.Source = stays[0].Status, stays[0].Source
        self.channel, self.channel_id, self.source = stays[0].channel, stays[0].channel_id, stays[0].source
        self.check_in_date = min(stay.check_in_date for stay in stays)
        self.check_out_date = max(stay.check_out_date for stay in stays)
        self.nights = (self.check_out_date - self.check_in_date).days
        self.adults, self.children, self.infants, self.total_amount = (
            sum(getattr(stay, name) for stay in stays) for name in ('adults', 'children', 'infants', 'total_amount'))
        plans = {stay.rate_plan_id: stay.rate_plan for stay in stays}
        self.rate_plan = next(iter(plans.values())) if len(plans) == 1 else None

    @property
    def active(self):
        """The rooms the guest can count on."""
        return [stay for stay in self.stays if stay.status in (self.Status.CONFIRMED, self.Status.CHECKED_IN)]

    @property
    def status(self):
        if all(stay.status == self.Status.CANCELLED for stay in self.stays):
            return self.Status.CANCELLED
        return self.Status.CONFIRMED if self.active else self.Status.PENDING

    def only(self, stays):
        return WholeBooking(self.booking, stays)

    def for_kind(self, kind, mark=''):
        """What an email of this kind shows: the rooms that count."""
        if kind == Kind.BOOKING_CANCELLED:
            return self
        stays = self.active
        if kind == Kind.ARRIVAL_REMINDER:
            stays = [stay for stay in stays if f'arrival {stay.check_in_date}' == mark] or stays
        return self.only(stays)


def about(reservation):
    """What the emails are about: the reservation, or its whole booking."""
    return WholeBooking(reservation.booking) if reservation.booking_id else reservation


def stays_of(subject):
    return getattr(subject, 'stays', None) or [subject]


def logs_of(reservation):
    """The emails about a reservation; for a room of a booking those of the whole booking."""
    which = Q(related_object_type=RELATED, related_object_id=reservation.pk)
    if reservation.booking_id:
        which = Q(related_object_type=RELATED_BOOKING, related_object_id=reservation.booking_id) | Q(
            related_object_type=RELATED,   # from before more rooms were added
            related_object_id__in=list(reservation.booking.reservations.values_list('pk', flat=True)))
    return EmailLog.objects.filter(which, property_id=reservation.hotel_id).exclude(kind='').order_by('-pk')


# ── who gets it ───────────────────────────────────────────────────────────────

def guest_address(reservation):
    """
    The address to write to, or ''. Not used: something that is no address, a "no-reply"
    address, the hotel's own address (typed only to fill in the form) and the address of
    the account a booking site signs in with.
    """
    address = mailer.valid_address(reservation.guest.email if reservation.guest_id else '')
    if not address or re.sub(r'[-_.]', '', address.split('@')[0].lower()).startswith(NO_REPLY):
        return ''
    own = {(reservation.hotel.email or '').strip().lower()}
    if reservation.channel_id and reservation.channel.connector_user_id:
        own.add(reservation.channel.connector_user.email.lower())
    return '' if address.lower() in own else address


# ── events ────────────────────────────────────────────────────────────────────

def fingerprint(reservation):
    """The dates and room types of the booking: what the guest has to know about."""
    text = '+'.join(
        f"{stay.check_in_date}|{stay.check_out_date}|{sorted(stay.rooms.values_list('room_type_id', flat=True))}"
        for stay in stays_of(reservation))
    return hashlib.sha256(text.encode()).hexdigest()


def _locked(reservation_id):
    from apps.reservations.models import Booking, Reservation
    found = Reservation.objects.filter(pk=reservation_id).values_list('booking_id', flat=True).first()
    if found:   # the rooms of a booking tell about it one after the other
        list(Booking.objects.select_for_update(no_key=True).filter(pk=found).values_list('pk', flat=True))
    return Reservation.objects.select_for_update(of=('self',), no_key=True).select_related('hotel', 'guest').filter(
        pk=reservation_id).first()


def _new_log(reservation, kind, mark, user=None):
    address = guest_address(reservation)
    return EmailLog.objects.create(
        property=reservation.hotel, kind=kind, fingerprint=mark, to_email=address,
        subject=str(Kind(kind).label), body='', requested_by=user,
        status=Status.PENDING if address else Status.NO_ADDRESS,
        error_message='' if address else 'The guest has no email address that can be used.',
        related_object_type=RELATED_BOOKING if isinstance(reservation, WholeBooking) else RELATED,
        related_object_id=reservation.booking.pk if isinstance(reservation, WholeBooking) else reservation.pk)


def booking_event(reservation_id, kind):
    """
    Queue the email about something that just happened to a booking. Never raises: the
    booking is stored already and must not be disturbed. Returns the EmailLog or None.
    """
    try:
        with transaction.atomic():
            log = _queue_event(reservation_id, kind)
    except Exception:
        logger.exception('Guest email %s for reservation %s could not be queued', kind, reservation_id)
        return None
    if log is not None and log.status == Status.PENDING:
        mailer.enqueue(log)
    return log


def _queue_event(reservation_id, kind):
    from apps.core.business_date import property_today

    reservation = _locked(reservation_id)
    if reservation is None or not module_is_on(reservation.hotel):
        return None
    logs = logs_of(reservation)
    arrival = reservation.check_in_date
    reservation = about(reservation)
    if isinstance(reservation, WholeBooking):
        told = logs.filter(kind__in=SHOWS_BOOKING).exists()
        if kind == Kind.BOOKING_CANCELLED and reservation.status != reservation.Status.CANCELLED:
            kind = Kind.BOOKING_CHANGED   # one room was taken off
            if not told:
                return None
        elif kind == Kind.BOOKING_CONFIRMED and told:
            kind = Kind.BOOKING_CHANGED   # one more room is confirmed
        if reservation.active:
            reservation = reservation.for_kind(kind, f'arrival {arrival}')
    if reservation.check_out_date < property_today(reservation.hotel):
        return None   # tidying up an old booking
    choice = settings_for(reservation.hotel)
    is_channel = bool(reservation.channel_id) or reservation.source == reservation.Source.OTA
    if not getattr(choice, SWITCH[kind]) or (is_channel and not choice.channel_guests):
        return None

    mark = fingerprint(reservation)
    if kind == Kind.BOOKING_CANCELLED:
        if reservation.status != reservation.Status.CANCELLED or logs.filter(kind=kind).exists():
            return None
        logs.filter(status=Status.PENDING).update(
            status=Status.REPLACED, error_message='The booking was cancelled before this was sent.')
    elif kind == Kind.ARRIVAL_REMINDER:
        mark = f'arrival {arrival}'
        if reservation.status != reservation.Status.CONFIRMED or logs.filter(kind=kind, fingerprint=mark).exists():
            return None
    else:
        if reservation.status != reservation.Status.CONFIRMED:
            return None
        last = logs.filter(kind__in=SHOWS_BOOKING).first()
        if last is not None:
            if last.fingerprint == mark:
                return None   # the guest was told exactly this already
            if last.status == Status.PENDING:   # not out yet: it will show the new details
                last.fingerprint = mark
                last.save(update_fields=['fingerprint'])
                return last
    return _new_log(reservation, kind, mark)


def send_again(reservation, user):
    """
    The "Send again" button: the email that fits the booking now, whatever the hotel's
    switches say (somebody asked for it). Raises CannotSend.
    """
    if not module_is_on(reservation.hotel):
        raise CannotSend('MODULE_OFF', 'Sending messages is switched off for this property.')
    if not mailer.email_ready():
        raise CannotSend('EMAIL_NOT_SET_UP', mailer.NOT_SET_UP_TEXT)
    with transaction.atomic():
        reservation = _locked(reservation.pk)
        logs = logs_of(reservation)
        reservation = about(reservation)
        if reservation.status == reservation.Status.CANCELLED:
            kind = Kind.BOOKING_CANCELLED
        elif reservation.status in (reservation.Status.CONFIRMED, reservation.Status.CHECKED_IN):
            kind = Kind.BOOKING_CONFIRMED
        else:
            raise CannotSend('NOT_CONFIRMED', 'This booking is not confirmed. Confirm it first.')
        if not guest_address(reservation):
            raise CannotSend('NO_ADDRESS', 'The guest has no email address that can be used. Add one first.')
        if isinstance(reservation, WholeBooking):
            reservation = reservation.for_kind(kind)
        waiting = logs.filter(status__in=(Status.PENDING, Status.SENDING)).first()
        if waiting is not None:
            if waiting.status == Status.PENDING:   # do not wait for the next try
                waiting.next_try_at = None
                waiting.save(update_fields=['next_try_at'])
            log = waiting
        elif logs.filter(status=Status.SENT, sent_at__gt=timezone.now() - timedelta(minutes=1)).exists():
            raise CannotSend('JUST_SENT', 'An email was sent less than a minute ago.')
        else:
            log = _new_log(reservation, kind, fingerprint(reservation), user)
    transaction.on_commit(lambda: mailer.enqueue(log), robust=True)
    return log


def send_reminders(now=None):
    """Queue the reminder for everybody who arrives tomorrow (the hotel's own date)."""
    from apps.core.business_date import property_today
    from apps.reservations.models import Reservation

    queued = 0
    for choice in GuestEmailSettings.objects.filter(
            reminder=True, property__is_active=True).select_related('property'):
        tomorrow = property_today(choice.property, now) + timedelta(days=1)
        for pk in Reservation.objects.filter(
                hotel=choice.property, check_in_date=tomorrow, status=Reservation.Status.CONFIRMED,
        ).values_list('pk', flat=True):
            log = booking_event(pk, Kind.ARRIVAL_REMINDER)
            queued += log is not None and log.status != Status.NO_ADDRESS
    return queued


# ── the email itself ──────────────────────────────────────────────────────────

def _long_date(day, t):
    return f"{t['weekdays'][day.weekday()]} {day.day} {t['months'][day.month - 1]} {day.year}"


def _rooms_of(reservation):
    """[(stay, its booked rooms)]"""
    return [(stay, list(stay.rooms.select_related('room_type').prefetch_related('rate_details').order_by('pk')))
            for stay in stays_of(reservation)]


def _room_text(reservation, stays, t):
    """
    '2 x Double', one line per room type. When the rooms of a booking have different
    dates, each line says its own.
    """
    same = len({(stay.check_in_date, stay.check_out_date) for stay, _rooms in stays}) == 1
    names = [room.room_type.name if same else '{}: {} - {}'.format(
        room.room_type.name, _long_date(stay.check_in_date, t), _long_date(stay.check_out_date, t))
        for stay, rooms in stays for room in rooms]
    return '\n'.join(f'{names.count(n)} x {n}' if names.count(n) > 1 else n for n in dict.fromkeys(names))


def _prices(reservation, stays, t):
    """Price rows in the hotel's currency: room price, taxes of the bill, total."""
    from apps.billing.taxes import guests_of
    from apps.core.money import format_money, property_currency
    from apps.rates.services import PricingService

    currency = property_currency(reservation.hotel)
    price = reservation.total_amount or Decimal('0')
    if price <= 0:
        return []
    if reservation.channel_id:   # the price agreed on the booking site
        return [(t['total'], format_money(price, currency))]
    rates, guests = [], []
    for stay, rooms in stays:
        for room in rooms:
            nights = [detail.rate for detail in room.rate_details.all()]
            rates += nights or [room.rate_per_night] * stay.nights
            guests += [guests_of(room)] * (len(rates) - len(guests))
    tax = PricingService.room_tax(reservation.hotel, rates, guests)
    if not tax:
        return [(t['total'], format_money(price, currency))]
    return [(t['room_price'], format_money(price, currency)), (t['taxes'], format_money(tax, currency)),
            (t['total'], format_money(price + tax, currency))]


def _guests(reservation, t):
    def count(n, one, many):
        return t[one] if n == 1 else t[many].format(n=n)
    people = [count(reservation.adults, 'adult', 'adults')]
    children = reservation.children + reservation.infants
    if children:
        people.append(count(children, 'child', 'children'))
    return ', '.join(people)


def _own_words(reservation, kind):
    """(subject, text) of the hotel's own active template for this email, else None."""
    event = OWN_WORDS.get(kind)
    template = event and NotificationTemplate.objects.filter(
        property=reservation.hotel, template_type=NotificationTemplate.TemplateType.EMAIL,
        trigger_event=event, is_active=True).order_by('-pk').first()
    return (template.subject, template.body) if template else None


def _fill(text, values):
    """Replace {{name}}; an unknown name becomes nothing (never shown to the guest)."""
    return re.sub(r'\{\{\s*(\w+)\s*\}\}', lambda m: str(values.get(m.group(1), '')), text or '')


def render(reservation, kind):
    """{'subject', 'text', 'html'} of an email about a booking."""
    hotel, guest = reservation.hotel, reservation.guest
    language = guest.language or settings_for(hotel).language
    t = texts_for(language)
    stays = _rooms_of(reservation)
    names = [room.room_type.name for _stay, rooms in stays for room in rooms]
    room_text = _room_text(reservation, stays, t)
    check_in, check_out = _long_date(reservation.check_in_date, t), _long_date(reservation.check_out_date, t)
    prices = _prices(reservation, stays, t) if kind != Kind.BOOKING_CANCELLED else []

    plain = {
        'hotel': mailer.one_line(hotel.name), 'guest': mailer.one_line(guest.full_name),
        'number': reservation.confirmation_number, 'check_in': check_in, 'check_out': check_out,
    }
    words = t[kind]
    subject, intro = words['subject'].format(**plain), words['intro'].format(**plain)
    greeting = t['greeting'].format(**plain) if plain['guest'] else t['greeting_no_name']
    own = _own_words(reservation, kind)
    if own:
        values = {
            'guest_name': plain['guest'], 'guest_email': guest.email, 'reservation_id': plain['number'],
            'confirmation_number': plain['number'], 'check_in_date': check_in, 'check_out_date': check_out,
            'room_type': ', '.join(names), 'room_number': '', 'total_amount': prices[-1][1] if prices else '',
            'property_name': hotel.name, 'property_phone': hotel.phone, 'hotel_name': hotel.name,
            'check_in_time': f'{hotel.check_in_time:%H:%M}', 'check_out_time': f'{hotel.check_out_time:%H:%M}',
        }
        subject = _fill(own[0], values) or subject
        intro, greeting = _fill(own[1], values), ''   # the hotel writes its own greeting

    def at(text, key, time):
        return f'{text}\n{t[key].format(time=time.strftime("%H:%M"))}' if time else text

    rows = [
        (t['number'], plain['number']),
        (t['arrival'], at(check_in, 'from_time', hotel.check_in_time)),
        (t['departure'], at(check_out, 'until_time', hotel.check_out_time)),
        (t['nights'], str(reservation.nights)),
        (t['rooms'], room_text),
        (t['guests'], _guests(reservation, t)),
        *prices,
    ]
    policies = []
    if reservation.rate_plan and kind != Kind.BOOKING_CANCELLED:
        if reservation.rate_plan.cancellation_policy.strip():
            policies.append(reservation.rate_plan.cancellation_policy.strip())
        if not reservation.rate_plan.is_refundable:
            policies.append(t['not_refundable'])
    place = ', '.join(x for x in (hotel.address, hotel.city, hotel.country) if x and x.strip())
    reply = mailer.valid_address(hotel.email)
    context = {
        'language': language, 't': t, 'title': words['title'], 'greeting': greeting, 'intro': intro,
        'rows': [(label, value) for label, value in rows if value], 'policies': policies,
        'contact': t['contact'] if reply else t['contact_no_reply'],
        'hotel': {'name': hotel.name, 'lines': [line for line in (
            place, hotel.phone and f"{t['phone']}: {hotel.phone}", reply and f"{t['email']}: {reply}") if line]},
    }
    return {
        'subject': mailer.one_line(subject),
        'text': render_to_string('notifications/guest_email.txt', context).strip() + '\n',
        'html': render_to_string('notifications/guest_email.html', context),
    }


def _subject(log):
    """The reservation or the whole booking a queued row is about, None when it is gone."""
    from apps.reservations.models import Booking, Reservation
    if log.related_object_type == RELATED_BOOKING:
        booking = Booking.objects.select_related('hotel', 'guest').filter(
            pk=log.related_object_id, hotel_id=log.property_id).first()
        if booking is None or not booking.reservations.exists():
            return None
        whole = WholeBooking(booking)
        return whole.for_kind(log.kind, log.fingerprint) if whole.active else whole
    return Reservation.objects.select_related(
        'hotel', 'guest', 'rate_plan', 'channel__connector_user',
    ).filter(pk=log.related_object_id, hotel_id=log.property_id).first()


def build(log):
    """The message of a queued row (mailer.deliver), or None after saying why not."""
    reservation = _subject(log)
    if reservation is None:
        mailer._finish(log, Status.REPLACED, 'The booking no longer exists.')
        return None
    active = (reservation.Status.CONFIRMED, reservation.Status.CHECKED_IN)
    fits = reservation.status == reservation.Status.CANCELLED if log.kind == Kind.BOOKING_CANCELLED \
        else reservation.status in active
    if not fits:
        mailer._finish(log, Status.REPLACED, 'The booking has changed since, so this was not sent.')
        return None
    if not module_is_on(reservation.hotel):
        mailer._finish(log, Status.REPLACED, 'Sending messages is switched off for this property.')
        return None
    log.to_email = guest_address(reservation)
    if not log.to_email:
        mailer._finish(log, Status.NO_ADDRESS, 'The guest has no email address that can be used.')
        return None
    content = render(reservation, log.kind)
    log.subject, log.body = content['subject'], content['text']
    log.save(update_fields=['to_email', 'subject', 'body'])
    return mailer.message_for(log, content['subject'], content['text'], content['html'], hotel=reservation.hotel)
