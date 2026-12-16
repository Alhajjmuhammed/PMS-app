"""
Bookings that come in from booking sites (webhook). Sending rooms and prices out is in
sync.py / payloads.py / providers.py.
"""

import hashlib
import json
import logging
import re
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.billing.exchange import convert, current_rate
from apps.channels.models import ChannelReservation, PropertyChannel, RoomTypeMapping
from apps.core.money import format_money, property_currency
from apps.guests.models import Guest
from apps.rates.services import PricingError, PricingService
from apps.reservations.models import Reservation, ReservationRoom
from apps.rooms.models import RoomType

from .sync import log_sync

logger = logging.getLogger(__name__)


class ChannelSyncError(Exception):
    """Custom exception for channel sync errors"""


class ChannelBookingRejected(ChannelSyncError):
    """The webhook payload can't be applied (bad data, unknown room code, no
    availability for a modification). Maps to a 4xx response."""

    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.status_code = status_code


CANCEL_STATUSES = {'cancelled', 'canceled', 'cancel', 'cancellation'}
OVERBOOKED = 'OVERBOOKED'
CENT = Decimal('0.01')
MAX_RATE = Decimal('99999999.99')   # ReservationRoom.rate_per_night


def _text(value, limit):
    """Short plain text from a message of another system."""
    return '' if value is None or isinstance(value, (dict, list)) else str(value).replace('\x00', '').strip()[:limit]


class ReservationWebhookService:
    """Service for processing OTA reservation webhooks.

    Payload (JSON)::

        {"guest": {"first_name", "last_name", "email", "phone", ...},
         "reservation": {"id", "room_type_code", "check_in", "check_out",
                         "adults", "children", "rate_per_night",
                         "total_amount", "currency", "special_requests",
                         "updated_at": optional, when the site changed the booking,
                         "status": optional - "cancelled" cancels the booking}}

    The same booking id sent again is idempotent (the existing reservation is
    returned); with different dates / room type it is applied as a
    modification. An earlier message that comes in again after a later one (a
    late retry, or somebody replaying it) is not applied. Rooms are not assigned
    here - like direct bookings, the booking holds room-type inventory and a room
    is picked at check-in.

    Whatever staff have to look at (no free room, unknown room type, a currency
    the hotel has no rate for) is written to the log of the connection and told
    to them (notification "Booking needs attention").
    """

    def __init__(self, property_channel: PropertyChannel):
        self.property_channel = property_channel
        self.channel = property_channel.channel
        self.property = property_channel.property

    def process_reservation(self, webhook_data: Dict[str, Any]) -> Reservation:
        """Process incoming reservation from OTA (kept for existing callers)."""
        reservation, _outcome = self.process(webhook_data)
        return reservation

    def process(self, webhook_data: Dict[str, Any]):
        """
        Returns (reservation, outcome) with outcome one of 'created',
        'duplicate', 'modified', 'cancelled', 'overbooked', 'ignored'.
        Raises ChannelBookingRejected (4xx) after writing a failed SyncLog.
        """
        self.problem = ''   # what staff have to look at
        try:
            with transaction.atomic():
                reservation, outcome, message = self._apply(webhook_data)
        except ChannelBookingRejected as e:
            # The atomic block above was rolled back; the log is written outside it
            self._rejected(webhook_data, str(e))
            raise
        except (KeyError, ValueError, TypeError, ArithmeticError) as e:
            logger.warning('Booking message of connection %s cannot be read: %s', self.property_channel.pk, e)
            text = 'The message of the booking site cannot be read.'
            self._rejected(webhook_data, text)
            raise ChannelBookingRejected(text)
        except IntegrityError:
            # The same booking id arrived twice at the same moment and the
            # other request stored it first: answer like a retry.
            existing = ChannelReservation.objects.filter(
                property_channel=self.property_channel,
                channel_booking_id=self._booking_id(webhook_data),
            ).select_related('reservation').first()
            if existing is None or existing.reservation is None:
                raise
            return existing.reservation, 'duplicate'

        self._log('partial' if self.problem else 'success', f'{message} {self.problem}'.strip(),
                  0 if outcome in ('duplicate', 'ignored') else 1)
        if self.problem:
            self._tell(f'{self.channel.name}, {reservation.confirmation_number}: {self.problem}',
                       f'/reservations/{reservation.pk}', f'{reservation.pk}:{self.digest[:12]}')
        return reservation, outcome

    # -- telling the hotel --------------------------------------------------

    def _log(self, status, message, records=0):
        log_sync(self.property_channel, 'reservations', status, message, records)

    def _tell(self, message, link, key):
        from apps.core.background import after_commit
        from apps.notifications.events import tell_staff
        after_commit(lambda: tell_staff('booking_problem', self.property.pk, message, link, key))

    @staticmethod
    def _booking_id(webhook_data):
        data = webhook_data.get('reservation') if isinstance(webhook_data, dict) else None
        return _text(data.get('id'), 100) if isinstance(data, dict) else ''

    def _rejected(self, webhook_data, reason):
        """A booking (change) of the site that is not in the PMS now: somebody has to act."""
        booking_id = self._booking_id(webhook_data)
        self._log('failed', f'Booking {booking_id or "without number"} was not taken over: {reason}')
        if booking_id:
            # told once per booking and reason, however often the site tries again
            mark = hashlib.sha256(reason.encode()).hexdigest()[:12]
            self._tell(f'{self.channel.name}, booking {booking_id} was not taken over: {reason}',
                       '/channels', f'{self.property_channel.pk}:{booking_id[:60]}:{mark}')

    # -- reading the message ------------------------------------------------

    @staticmethod
    def _money(value, limit, default=None):
        if value in (None, ''):
            return default
        amount = Decimal(str(value))
        if not amount.is_finite() or amount < 0 or amount > limit:
            raise ChannelBookingRejected(f'Invalid amount: {_text(value, 40)}')
        return amount.quantize(CENT)

    @staticmethod
    def _people(value, default):
        number = default if value in (None, '') else int(value)
        if not 0 <= number <= 99:
            raise ChannelBookingRejected('Invalid number of guests')
        return number

    def _parse(self, webhook_data):
        if not isinstance(webhook_data, dict):
            raise ChannelBookingRejected('The message must be a JSON object')
        guest_data = webhook_data.get('guest') or {}
        data = webhook_data.get('reservation') or {}
        if not isinstance(guest_data, dict) or not isinstance(data, dict):
            raise ChannelBookingRejected('guest and reservation must be objects')
        booking_id = self._booking_id(webhook_data)
        if not booking_id:
            raise ChannelBookingRejected('reservation.id is required')
        status_value = str(data.get('status') or webhook_data.get('status') or '').strip().lower()
        self.digest = hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()
        return guest_data, data, booking_id, status_value

    def _mapping(self, channel_room_code):
        mapping = RoomTypeMapping.objects.filter(
            property_channel=self.property_channel,
            channel_room_code=_text(channel_room_code, 100),
            room_type__hotel=self.property,
        ).select_related('room_type').first()
        if not mapping:
            raise ChannelBookingRejected(
                f'No mapping found for room code: {_text(channel_room_code, 100) or "(empty)"}')
        return mapping

    def _stay(self, data):
        try:
            check_in = datetime.fromisoformat(str(data['check_in'])).date()
            check_out = datetime.fromisoformat(str(data['check_out'])).date()
        except KeyError as e:
            raise ChannelBookingRejected(f'Missing field: {e.args[0]}')
        except ValueError:
            raise ChannelBookingRejected('check_in / check_out must be ISO dates')
        if check_out <= check_in:
            raise ChannelBookingRejected('check_out must be after check_in')
        nights = (check_out - check_in).days
        rate = self._money(data.get('rate_per_night'), MAX_RATE)
        total = self._money(data.get('total_amount'), MAX_RATE * 100)
        if rate is None:
            rate = (total / nights).quantize(CENT) if total is not None else Decimal('0')
        if total is None:
            total = rate * nights
        return check_in, check_out, nights, rate, total

    def _currency(self, data):
        """The currency of the booking, '' when it is the hotel's own (or not said)."""
        currency = _text(data.get('currency'), 10).upper()
        if currency and not re.fullmatch('[A-Z]{3}', currency):
            raise ChannelBookingRejected(f'Unknown currency: {currency}')
        return '' if currency == property_currency(self.property) else currency

    def _hotel_price(self, sent, room_type, adults, children):
        """
        (rate, total, note) in the hotel's currency. Another currency is converted at the
        hotel's own rate; without one the hotel's own price counts and staff have to look.
        """
        check_in, check_out, nights, rate, total, currency = sent
        if not currency:
            return rate, total, ''
        own = property_currency(self.property)
        said = f'The booking site sent {format_money(total, currency)}'
        exchange = current_rate(self.property)
        if exchange is not None and exchange.second_currency == currency:
            total = convert(total, exchange.rate, exchange.unit_currency, own)
            note = f'{said}, counted as {format_money(total, own)} ({exchange}).'
        else:
            try:
                priced, _plan = PricingService.price_stay(
                    room_type, check_in, check_out, adults, children, ignore_closed=True)
                total = sum((night['rate'] for night in priced), Decimal('0'))
                note = (f'{said}, and the hotel has no exchange rate for {currency}. The hotel\'s own price '
                        f'{format_money(total, own)} was used: please check it.')
            except PricingError:
                total = Decimal('0')
                note = (f'{said}, and the hotel has neither an exchange rate for {currency} nor a price for '
                        f'this room: the booking has no price yet.')
            self.problem = note
        rate = (total / nights).quantize(CENT)
        if rate > MAX_RATE:
            raise ChannelBookingRejected('Invalid amount')
        return rate, total, note

    def _free(self, room_type, check_in, check_out, exclude_reservation_id=None):
        from apps.reservations.services import AvailabilityService
        return AvailabilityService.room_type_free_count(
            self.property.id, room_type.id, check_in, check_out,
            exclude_reservation_id=exclude_reservation_id,
        )

    # -- applying it --------------------------------------------------------

    def _apply(self, webhook_data):
        guest_data, data, booking_id, status_value = self._parse(webhook_data)

        # of=('self',): Postgres can't lock the nullable side of the
        # reservation outer join, so lock only the ChannelReservation row.
        existing = ChannelReservation.objects.select_for_update(of=('self',), no_key=True).filter(
            property_channel=self.property_channel, channel_booking_id=booking_id,
        ).select_related('reservation').first()

        if status_value in CANCEL_STATUSES:
            return self._cancel(existing, booking_id, data)

        mapping = self._mapping(data.get('room_type_code'))
        check_in, check_out, nights, rate, total = self._stay(data)
        sent = (check_in, check_out, nights, rate, total, self._currency(data))
        adults, children = self._people(data.get('adults'), 1) or 1, self._people(data.get('children'), 0)
        # Same locks, in the same order, as a change of dates at the desk: booking, room type
        if existing and existing.reservation_id:
            Reservation.objects.select_for_update(no_key=True).filter(pk=existing.reservation_id).first()
        room_type = RoomType.objects.select_for_update(no_key=True).get(pk=mapping.room_type_id)

        if existing and existing.reservation_id:
            return self._modify(existing, room_type, data, sent)
        if existing:
            raise ChannelBookingRejected(
                f'Booking {booking_id} was already received but has no reservation '
                f'(status {existing.status}); resolve it in the PMS.', status_code=409)

        rate, total, price_note = self._hotel_price(sent, room_type, adults, children)
        guest = self._find_or_create_guest(guest_data)
        overbooked = self._free(room_type, check_in, check_out) < 1
        notes = [f'Booked via {self.channel.name} (ref {booking_id})']
        if price_note:
            notes.append(price_note)
        if overbooked:
            # The OTA has already sold it: keep the booking (it still holds
            # inventory so nothing else is sold) but leave it PENDING for staff.
            text = f'{OVERBOOKED}: no {room_type.name} room free for these dates.'
            notes.append(text)
            self.problem = f'{text} {self.problem}'.strip()

        reservation = Reservation.objects.create(
            hotel=self.property,
            guest=guest,
            check_in_date=check_in,
            check_out_date=check_out,
            adults=adults,
            children=children,
            status='PENDING' if overbooked else 'CONFIRMED',
            source=Reservation.Source.OTA,
            channel=self.channel,
            external_id=booking_id,
            internal_notes=' - '.join(notes),
            total_amount=total,
            special_requests=_text(data.get('special_requests'), 5000),
        )
        ReservationRoom.objects.create(
            reservation=reservation,
            room_type=room_type,
            rate_per_night=rate,
            total_rate=total,
            adults=reservation.adults,
            children=reservation.children,
            guest_name=guest.full_name[:200],
        )
        ChannelReservation.objects.create(
            property_channel=self.property_channel,
            reservation=reservation,
            channel_booking_id=booking_id,
            guest_name=guest.full_name[:200],
            status='PROCESSED',
            **self._received(sent, data, []),
        )
        dates = f'{check_in} to {check_out}'
        if overbooked:
            return reservation, 'overbooked', (
                f'Booking {reservation.confirmation_number} ({room_type.name}, {dates}) is kept as PENDING.')
        return reservation, 'created', f'New booking {reservation.confirmation_number} ({room_type.name}, {dates}).'

    def _received(self, sent, data, seen):
        """The fields of ChannelReservation that keep what the site sent last."""
        check_in, check_out, _nights, rate, total, currency = sent
        return {
            'check_in_date': check_in, 'check_out_date': check_out, 'rate_amount': rate, 'total_amount': total,
            'currency': currency, 'room_type_code': _text(data.get('room_type_code'), 100), 'raw_data': data,
            'seen_messages': [*seen, self.digest][-50:], 'processed_at': timezone.now(),
            'error_message': self.problem,
        }

    def _modify(self, existing, room_type, data, sent):
        check_in, check_out, _nights, _rate, total, currency = sent
        reservation = Reservation.objects.select_for_update(no_key=True).get(pk=existing.reservation_id)
        number = reservation.confirmation_number
        res_room = reservation.rooms.order_by('id').first()
        unchanged = existing.raw_data == data or (
            reservation.check_in_date == check_in
            and reservation.check_out_date == check_out
            and res_room is not None and res_room.room_type_id == room_type.id
            # what was sent, not what it was worth: the hotel's exchange rate may be another one today
            and (existing.total_amount, existing.currency) == (total, currency)
        )
        if unchanged or reservation.status == 'CANCELLED':
            # Retry of a booking we already have (or of one cancelled since)
            return reservation, 'duplicate', f'Booking {number} was sent again; nothing changed.'
        seen = existing.seen_messages or []
        if self.digest in seen[:-1]:
            # It was applied once and something newer came after it.
            self.problem = (f'An old message about this booking came in again and was ignored. If {self.channel.name} '
                            f'shows other dates than this booking, change them here by hand.')
            return reservation, 'ignored', f'Booking {number}:'
        if reservation.status not in ('PENDING', 'CONFIRMED'):
            raise ChannelBookingRejected(
                f'Reservation {number} is {reservation.status} '
                f'and can no longer be modified by the channel.', status_code=409)
        if self._free(room_type, check_in, check_out, exclude_reservation_id=reservation.id) < 1:
            raise ChannelBookingRejected(
                f'No {room_type.name} room free {check_in} to {check_out} for the '
                f'modification of {number}.', status_code=409)

        if data.get('adults') not in (None, ''):
            reservation.adults = self._people(data.get('adults'), 1) or 1
        if data.get('children') not in (None, ''):
            reservation.children = self._people(data.get('children'), 0)
        rate, total, note = self._hotel_price(sent, room_type, reservation.adults, reservation.children)
        if note:
            reservation.internal_notes = f'{reservation.internal_notes} - {note}'.strip(' -')
        if reservation.status == 'PENDING' and OVERBOOKED in existing.error_message:
            reservation.status = 'CONFIRMED'   # the new dates have a room
            reservation.internal_notes += ' - Dates changed by the booking site: a room is free now.'
        reservation.check_in_date = check_in
        reservation.check_out_date = check_out
        reservation.total_amount = total
        reservation.save()
        if res_room is not None:
            if res_room.room_type_id != room_type.id:
                res_room.room = None  # an assigned room of the old type no longer fits
            res_room.room_type = room_type
            res_room.rate_per_night = rate
            res_room.total_rate = total
            res_room.save()
            res_room.rate_details.all().delete()   # the channel's rate now counts for every night
        else:
            ReservationRoom.objects.create(
                reservation=reservation, room_type=room_type, rate_per_night=rate,
                total_rate=total, adults=reservation.adults, children=reservation.children,
            )
        for field, value in self._received(sent, data, seen).items():
            setattr(existing, field, value)
        existing.save()
        return reservation, 'modified', (
            f'Booking {number} was changed: {room_type.name}, {check_in} to {check_out}.')

    def _cancel(self, existing, booking_id, data):
        if existing is None or not existing.reservation_id:
            raise ChannelBookingRejected(f'Unknown booking {booking_id}; nothing to cancel.',
                                         status_code=404)
        reservation = Reservation.objects.select_for_update(no_key=True).get(pk=existing.reservation_id)
        if reservation.status == 'CANCELLED':
            return reservation, 'duplicate', (
                f'Booking {reservation.confirmation_number} was cancelled already.')
        if reservation.status in ('CHECKED_IN', 'CHECKED_OUT'):
            raise ChannelBookingRejected(
                f'Reservation {reservation.confirmation_number} is {reservation.status}; '
                f'it cannot be cancelled by the channel.', status_code=409)
        reservation.status = 'CANCELLED'
        reservation.cancelled_at = timezone.now()
        reservation.cancellation_reason = (
            _text(data.get('cancellation_reason'), 1000) or f'Cancelled via {self.channel.name}')
        reservation.save()
        existing.status = 'CANCELLED'
        existing.processed_at = timezone.now()
        existing.save(update_fields=['status', 'processed_at'])
        return reservation, 'cancelled', f'Booking {reservation.confirmation_number} was cancelled.'

    def _find_or_create_guest(self, guest_data: Dict[str, Any]) -> Guest:
        """Find this property's guest by email, or create one for this property."""
        email = _text(guest_data.get('email'), 254)
        try:
            validate_email(email)
        except ValidationError:
            email = ''

        if email:
            guest = Guest.objects.filter(email__iexact=email, home_property=self.property).first()
            if guest:
                return guest

        # Create new guest
        limits = {'first_name': 100, 'last_name': 100, 'phone': 20, 'country': 100, 'address': 1000, 'city': 100,
                  'postal_code': 20}
        return Guest.objects.create(
            email=email, home_property=self.property,
            **{name: _text(guest_data.get(name), limit) for name, limit in limits.items()})


def process_channel_webhook(property_channel_id: int, webhook_data: Dict[str, Any]) -> Reservation:
    """Convenience function to process OTA webhook"""
    property_channel = PropertyChannel.objects.get(id=property_channel_id)
    service = ReservationWebhookService(property_channel)
    return service.process_reservation(webhook_data)


def handle_channel_webhook(property_channel: PropertyChannel, webhook_data: Dict[str, Any]):
    """Process an OTA webhook; returns (reservation, outcome). See ReservationWebhookService.process."""
    return ReservationWebhookService(property_channel).process(webhook_data)
