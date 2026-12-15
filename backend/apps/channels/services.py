"""
Channel Manager Integration Services
Handles rate sync, availability sync, and OTA reservation webhooks
"""

from typing import Dict, List, Any, Optional
from decimal import Decimal
from datetime import datetime, date, timedelta
import logging
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core.money import property_currency
from apps.channels.models import (
    PropertyChannel, RoomTypeMapping, AvailabilityUpdate, RateUpdate,
    ChannelReservation, SyncLog
)
from apps.rates.models import DateRate
from apps.rooms.models import Room, RoomType
from apps.reservations.models import Reservation, ReservationRoom
from apps.guests.models import Guest

logger = logging.getLogger(__name__)


class ChannelSyncError(Exception):
    """Custom exception for channel sync errors"""


class BaseChannelService:
    """Base service for channel integrations"""
    
    def __init__(self, property_channel: PropertyChannel):
        self.property_channel = property_channel
        self.channel = property_channel.channel
        self.property = property_channel.property
        self.api_key = self.channel.api_key
        self.api_secret = self.channel.api_secret
        self.property_code = property_channel.property_code
        self.base_url = self._get_base_url()
    
    def _get_base_url(self) -> str:
        """Get API base URL based on channel type"""
        urls = {
            'booking.com': 'https://supply-xml.booking.com/hotels/ota',
            'expedia': 'https://services.expediapartnercentral.com/eqc/ar',
            'airbnb': 'https://api.airbnb.com/v2',
            'agoda': 'https://partnerapi.agoda.com/xml',
        }
        # Channel has no `type` attribute (it is `channel_type`); use the code
        return urls.get(str(getattr(self.channel, 'code', '') or '').lower(), '')
    
    def _create_headers(self) -> Dict[str, str]:
        """Create API request headers"""
        return {
            'Authorization': f'Bearer {self.api_key}',
            'Content-Type': 'application/json',
            'Accept': 'application/json',
        }
    
    def _log_sync(
        self,
        sync_type: str,
        status: str,
        message: str,
        records_synced: int = 0,
        error_details: Optional[str] = None
    ):
        """Create sync log entry"""
        SyncLog.objects.create(
            channel=self.channel,
            type=sync_type,
            status=status,
            message=message,
            records_synced=records_synced,
            error_details=error_details or ''
        )


class RateSyncService(BaseChannelService):
    """Service for syncing rates to channel managers"""
    
    def sync_rates(
        self,
        start_date: date,
        end_date: date,
        room_types: Optional[List[int]] = None
    ) -> Dict[str, Any]:
        """
        Sync rates for specified date range and room types
        """
        try:
            # Get room types to sync
            room_type_qs = RoomType.objects.filter(hotel=self.property)
            if room_types:
                room_type_qs = room_type_qs.filter(id__in=room_types)
            
            total_synced = 0
            errors = []
            
            for room_type in room_type_qs:
                try:
                    # Get channel mapping for this room type
                    mapping = RoomTypeMapping.objects.filter(
                        property_channel=self.property_channel,
                        room_type=room_type
                    ).first()
                    
                    if not mapping:
                        logger.warning(f"No mapping found for {room_type.name} on {self.channel.name}")
                        continue
                    
                    # Get date-specific rate overrides for the date range
                    rates = DateRate.objects.filter(
                        room_type=room_type,
                        date__gte=start_date,
                        date__lte=end_date
                    )
                    
                    # Build rate sync payload
                    rate_data = self._build_rate_payload(mapping, rates)
                    
                    # Send to channel API
                    response = self._push_rates(rate_data)
                    
                    # Record sync
                    rate_plan = self.property_channel.rate_plan
                    for rate in rates:
                        RateUpdate.objects.update_or_create(
                            property_channel=self.property_channel,
                            room_type=room_type,
                            date=rate.date,
                            rate_plan=rate.rate_plan or rate_plan,
                            defaults={
                                'rate': rate.rate,
                                'status': 'SENT' if response.get('success') else 'FAILED',
                                'sent_at': timezone.now()
                            }
                        )
                    
                    total_synced += rates.count()
                    
                except Exception as e:
                    error_msg = f"Error syncing {room_type.name}: {str(e)}"
                    errors.append(error_msg)
                    logger.error(error_msg)
            
            status = 'success' if not errors else 'partial'
            self._log_sync(
                'rates',
                status,
                f'Synced {total_synced} rates',
                records_synced=total_synced,
                error_details='\n'.join(errors) if errors else None
            )
            
            return {
                'success': status == 'success',
                'total_synced': total_synced,
                'errors': errors
            }
            
        except Exception as e:
            error_msg = f"Rate sync failed: {str(e)}"
            self._log_sync('rates', 'failed', error_msg, error_details=str(e))
            raise ChannelSyncError(error_msg)
    
    def _build_rate_payload(
        self,
        mapping: RoomTypeMapping,
        rates: List[DateRate]
    ) -> Dict[str, Any]:
        """Build API payload for rate sync"""
        return {
            'property_code': self.property_code,
            'room_type_code': mapping.channel_room_code,
            'rates': [
                {
                    'date': rate.date.isoformat(),
                    'rate': float(rate.rate),
                    'currency': property_currency(self.property),
                }
                for rate in rates
            ]
        }
    
    def _push_rates(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Push rates to channel API"""
        # This is a mock implementation
        # Real implementation would use channel-specific API
        logger.info(f"Pushing rates to {self.channel.name}: {payload}")
        return {'success': True}


class AvailabilitySyncService(BaseChannelService):
    """Service for syncing availability to channel managers"""
    
    def sync_availability(
        self,
        start_date: date,
        end_date: date,
        room_types: Optional[List[int]] = None
    ) -> Dict[str, Any]:
        """
        Sync availability for specified date range and room types
        """
        try:
            room_type_qs = RoomType.objects.filter(hotel=self.property)
            if room_types:
                room_type_qs = room_type_qs.filter(id__in=room_types)
            
            total_synced = 0
            errors = []
            
            for room_type in room_type_qs:
                try:
                    mapping = RoomTypeMapping.objects.filter(
                        property_channel=self.property_channel,
                        room_type=room_type
                    ).first()
                    
                    if not mapping:
                        continue
                    
                    # total_rooms is static for the room_type (not date-dependent) — compute once
                    total_rooms = Room.objects.filter(
                        room_type=room_type,
                        status__in=['VC', 'VD']
                    ).count()

                    # Pre-fetch all overlapping reservations for the date range in one query
                    res_rooms = list(ReservationRoom.objects.filter(
                        room__room_type=room_type,
                        reservation__check_in_date__lte=end_date,
                        reservation__check_out_date__gt=start_date,
                        reservation__status__in=['CONFIRMED', 'CHECKED_IN']
                    ).values('reservation__check_in_date', 'reservation__check_out_date'))

                    # Calculate availability for each date
                    current_date = start_date
                    availability_data = []

                    while current_date <= end_date:
                        # Count occupied rooms in Python from pre-fetched data
                        occupied = sum(
                            1 for rr in res_rooms
                            if rr['reservation__check_in_date'] <= current_date
                            and rr['reservation__check_out_date'] > current_date
                        )

                        available = total_rooms - occupied

                        availability_data.append({
                            'date': current_date,
                            'available': max(0, available),
                            'total': total_rooms
                        })

                        # Create/update sync record
                        AvailabilityUpdate.objects.update_or_create(
                            property_channel=self.property_channel,
                            room_type=room_type,
                            date=current_date,
                            defaults={
                                'availability': available,
                                'status': 'SENT',
                                'sent_at': timezone.now()
                            }
                        )

                        current_date += timedelta(days=1)
                    
                    # Push to channel
                    payload = self._build_availability_payload(mapping, availability_data)
                    self._push_availability(payload)
                    
                    total_synced += len(availability_data)
                    
                except Exception as e:
                    error_msg = f"Error syncing availability for {room_type.name}: {str(e)}"
                    errors.append(error_msg)
                    logger.error(error_msg)
            
            status = 'success' if not errors else 'partial'
            self._log_sync(
                'availability',
                status,
                f'Synced {total_synced} availability records',
                records_synced=total_synced,
                error_details='\n'.join(errors) if errors else None
            )
            
            return {
                'success': status == 'success',
                'total_synced': total_synced,
                'errors': errors
            }
            
        except Exception as e:
            error_msg = f"Availability sync failed: {str(e)}"
            self._log_sync('availability', 'failed', error_msg, error_details=str(e))
            raise ChannelSyncError(error_msg)
    
    def _build_availability_payload(
        self,
        mapping: RoomTypeMapping,
        availability_data: List[Dict]
    ) -> Dict[str, Any]:
        """Build API payload for availability sync"""
        return {
            'property_code': self.property_code,
            'room_type_code': mapping.channel_room_code,
            'availability': [
                {
                    'date': item['date'].isoformat(),
                    'available': item['available'],
                }
                for item in availability_data
            ]
        }
    
    def _push_availability(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Push availability to channel API"""
        logger.info(f"Pushing availability to {self.channel.name}")
        return {'success': True}


class ChannelBookingRejected(ChannelSyncError):
    """The webhook payload can't be applied (bad data, unknown room code, no
    availability for a modification). Maps to a 4xx response."""

    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.status_code = status_code


CANCEL_STATUSES = {'cancelled', 'canceled', 'cancel', 'cancellation'}


class ReservationWebhookService(BaseChannelService):
    """Service for processing OTA reservation webhooks.

    Payload (JSON)::

        {"guest": {"first_name", "last_name", "email", "phone", ...},
         "reservation": {"id", "room_type_code", "check_in", "check_out",
                         "adults", "children", "rate_per_night",
                         "total_amount", "special_requests",
                         "status": optional - "cancelled" cancels the booking}}

    The same booking id sent again is idempotent (the existing reservation is
    returned); with different dates / room type it is applied as a
    modification. Rooms are not assigned here - like direct bookings, the
    booking holds room-type inventory and a room is picked at check-in.
    """

    def process_reservation(self, webhook_data: Dict[str, Any]) -> Reservation:
        """Process incoming reservation from OTA (kept for existing callers)."""
        reservation, _outcome = self.process(webhook_data)
        return reservation

    def process(self, webhook_data: Dict[str, Any]):
        """
        Returns (reservation, outcome) with outcome one of 'created',
        'duplicate', 'modified', 'cancelled', 'overbooked'.
        Raises ChannelBookingRejected (4xx) after writing a failed SyncLog.
        """
        try:
            with transaction.atomic():
                reservation, outcome, message = self._apply(webhook_data or {})
        except ChannelBookingRejected as e:
            # The atomic block above was rolled back; the log is written outside it
            self._log_sync('reservations', 'failed',
                           f'Rejected reservation webhook: {e}', error_details=str(e))
            raise
        except (KeyError, ValueError, TypeError, ArithmeticError) as e:
            msg = f'Invalid reservation data: {e}'
            self._log_sync('reservations', 'failed', msg, error_details=str(e))
            raise ChannelBookingRejected(msg)
        except IntegrityError:
            # The same booking id arrived twice at the same moment and the
            # other request stored it first: answer like a retry.
            data = (webhook_data or {}).get('reservation') or {}
            existing = ChannelReservation.objects.filter(
                property_channel=self.property_channel,
                channel_booking_id=str(data.get('id') or '').strip()[:100],
            ).select_related('reservation').first()
            if existing is None or existing.reservation is None:
                raise
            return existing.reservation, 'duplicate'

        status_label = 'partial' if outcome == 'overbooked' else 'success'
        self._log_sync('reservations', status_label, message,
                       records_synced=0 if outcome == 'duplicate' else 1,
                       error_details=message if outcome == 'overbooked' else '')
        return reservation, outcome

    # -- helpers ------------------------------------------------------------

    @staticmethod
    def _money(value, default=Decimal('0')):
        if value in (None, ''):
            return default
        from api.params import MAX_AMOUNT
        amount = Decimal(str(value))
        if not amount.is_finite() or amount < 0 or amount > MAX_AMOUNT:
            raise ChannelBookingRejected(f'Invalid amount: {value}')
        return amount

    def _parse(self, webhook_data):
        guest_data = webhook_data.get('guest') or {}
        data = webhook_data.get('reservation') or {}
        if not isinstance(guest_data, dict) or not isinstance(data, dict):
            raise ChannelBookingRejected('guest and reservation must be objects')
        booking_id = str(data.get('id') or '').strip()
        if not booking_id:
            raise ChannelBookingRejected('reservation.id is required')
        status_value = str(data.get('status') or webhook_data.get('status') or '').strip().lower()
        return guest_data, data, booking_id[:100], status_value

    def _mapping(self, channel_room_code):
        mapping = RoomTypeMapping.objects.filter(
            property_channel=self.property_channel,
            channel_room_code=channel_room_code,
            room_type__hotel=self.property,
        ).select_related('room_type').first()
        if not mapping:
            raise ChannelBookingRejected(f'No mapping found for room code: {channel_room_code}')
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
        rate = self._money(data.get('rate_per_night'), None)
        total = self._money(data.get('total_amount'), None)
        if rate is None:
            rate = (total / nights).quantize(Decimal('0.01')) if total is not None else Decimal('0')
        if total is None:
            total = rate * nights
        return check_in, check_out, nights, rate, total

    def _free(self, room_type, check_in, check_out, exclude_reservation_id=None):
        from apps.reservations.services import AvailabilityService
        return AvailabilityService.room_type_free_count(
            self.property.id, room_type.id, check_in, check_out,
            exclude_reservation_id=exclude_reservation_id,
        )

    def _apply(self, webhook_data):
        guest_data, data, booking_id, status_value = self._parse(webhook_data)

        # of=('self',): Postgres can't lock the nullable side of the
        # reservation outer join, so lock only the ChannelReservation row.
        existing = ChannelReservation.objects.select_for_update(of=('self',)).filter(
            property_channel=self.property_channel, channel_booking_id=booking_id,
        ).select_related('reservation').first()

        if status_value in CANCEL_STATUSES:
            return self._cancel(existing, booking_id, data)

        mapping = self._mapping(data.get('room_type_code'))
        check_in, check_out, nights, rate, total = self._stay(data)
        # Same lock as direct bookings: one booking per room type at a time
        room_type = RoomType.objects.select_for_update().get(pk=mapping.room_type_id)

        if existing and existing.reservation_id:
            return self._modify(existing, room_type, data, check_in, check_out, nights, rate, total)
        if existing:
            raise ChannelBookingRejected(
                f'Booking {booking_id} was already received but has no reservation '
                f'(status {existing.status}); resolve it in the PMS.', status_code=409)

        guest = self._find_or_create_guest(guest_data)
        overbooked = self._free(room_type, check_in, check_out) < 1
        notes = f'Booked via {self.channel.name} (ref {booking_id})'
        if overbooked:
            # The OTA has already sold it: keep the booking (it still holds
            # inventory so nothing else is sold) but leave it PENDING for staff.
            notes += f' - OVERBOOKED: no {room_type.name} room free for these dates'

        reservation = Reservation.objects.create(
            hotel=self.property,
            guest=guest,
            check_in_date=check_in,
            check_out_date=check_out,
            adults=int(data.get('adults') or 1),
            children=int(data.get('children') or 0),
            status='PENDING' if overbooked else 'CONFIRMED',
            source=Reservation.Source.OTA,
            channel=self.channel,
            external_id=booking_id,
            internal_notes=notes,
            total_amount=total,
            special_requests=data.get('special_requests', '') or '',
        )
        ReservationRoom.objects.create(
            reservation=reservation,
            room_type=room_type,
            rate_per_night=rate,
            total_rate=total,
            adults=reservation.adults,
            children=reservation.children,
            guest_name=guest.full_name,
        )
        ChannelReservation.objects.create(
            property_channel=self.property_channel,
            reservation=reservation,
            channel_booking_id=booking_id,
            guest_name=guest.full_name,
            check_in_date=check_in,
            check_out_date=check_out,
            room_type_code=data.get('room_type_code') or '',
            rate_amount=rate,
            total_amount=total,
            status='PROCESSED',
            processed_at=timezone.now(),
            error_message=notes if overbooked else '',
            raw_data=data,
        )
        if overbooked:
            return reservation, 'overbooked', (
                f'OVERBOOKED reservation from {self.channel.name}: {reservation.confirmation_number} '
                f'stored as PENDING - no {room_type.name} room free {check_in} to {check_out}'
            )
        return reservation, 'created', (
            f'Created reservation from {self.channel.name}: {reservation.confirmation_number}'
        )

    def _modify(self, existing, room_type, data, check_in, check_out, nights, rate, total):
        reservation = Reservation.objects.select_for_update().get(pk=existing.reservation_id)
        res_room = reservation.rooms.order_by('id').first()
        unchanged = (
            reservation.check_in_date == check_in
            and reservation.check_out_date == check_out
            and res_room is not None and res_room.room_type_id == room_type.id
            and reservation.total_amount == total
        )
        if unchanged or reservation.status == 'CANCELLED':
            # Retry of a booking we already have (or of one cancelled since)
            return reservation, 'duplicate', (
                f'Duplicate reservation webhook {existing.channel_booking_id} from '
                f'{self.channel.name}: {reservation.confirmation_number}'
            )
        if reservation.status not in ('PENDING', 'CONFIRMED'):
            raise ChannelBookingRejected(
                f'Reservation {reservation.confirmation_number} is {reservation.status} '
                f'and can no longer be modified by the channel.', status_code=409)
        if self._free(room_type, check_in, check_out, exclude_reservation_id=reservation.id) < 1:
            raise ChannelBookingRejected(
                f'No {room_type.name} room free {check_in} to {check_out} for the '
                f'modification of {reservation.confirmation_number}.', status_code=409)

        reservation.check_in_date = check_in
        reservation.check_out_date = check_out
        reservation.total_amount = total
        if 'adults' in data:
            reservation.adults = int(data.get('adults') or 1)
        if 'children' in data:
            reservation.children = int(data.get('children') or 0)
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
        existing.check_in_date = check_in
        existing.check_out_date = check_out
        existing.room_type_code = data.get('room_type_code') or ''
        existing.rate_amount = rate
        existing.total_amount = total
        existing.raw_data = data
        existing.processed_at = timezone.now()
        existing.save()
        return reservation, 'modified', (
            f'Modified reservation from {self.channel.name}: {reservation.confirmation_number}'
        )

    def _cancel(self, existing, booking_id, data):
        if existing is None or not existing.reservation_id:
            raise ChannelBookingRejected(f'Unknown booking {booking_id}; nothing to cancel.',
                                         status_code=404)
        reservation = Reservation.objects.select_for_update().get(pk=existing.reservation_id)
        if reservation.status == 'CANCELLED':
            return reservation, 'duplicate', (
                f'Duplicate cancellation {booking_id} from {self.channel.name}'
            )
        if reservation.status in ('CHECKED_IN', 'CHECKED_OUT'):
            raise ChannelBookingRejected(
                f'Reservation {reservation.confirmation_number} is {reservation.status}; '
                f'it cannot be cancelled by the channel.', status_code=409)
        reservation.status = 'CANCELLED'
        reservation.cancelled_at = timezone.now()
        reservation.cancellation_reason = str(
            data.get('cancellation_reason') or f'Cancelled via {self.channel.name}')[:1000]
        reservation.save()
        existing.status = 'CANCELLED'
        existing.processed_at = timezone.now()
        existing.save(update_fields=['status', 'processed_at'])
        return reservation, 'cancelled', (
            f'Cancelled reservation from {self.channel.name}: {reservation.confirmation_number}'
        )

    def _find_or_create_guest(self, guest_data: Dict[str, Any]) -> Guest:
        """Find this property's guest by email, or create one for this property."""
        email = (guest_data.get('email') or '').strip()

        if email:
            guest = Guest.objects.filter(email__iexact=email, home_property=self.property).first()
            if guest:
                return guest

        # Create new guest
        return Guest.objects.create(
            first_name=guest_data.get('first_name', '') or '',
            last_name=guest_data.get('last_name', '') or '',
            email=email,
            phone=guest_data.get('phone', '') or '',
            country=guest_data.get('country', '') or '',
            address=guest_data.get('address', '') or '',
            city=guest_data.get('city', '') or '',
            postal_code=guest_data.get('postal_code', '') or '',
            home_property=self.property,
        )


def sync_channel_rates(property_channel_id: int, start_date: date, end_date: date) -> Dict[str, Any]:
    """Convenience function to sync rates for a channel"""
    property_channel = PropertyChannel.objects.get(id=property_channel_id)
    service = RateSyncService(property_channel)
    return service.sync_rates(start_date, end_date)


def sync_channel_availability(property_channel_id: int, start_date: date, end_date: date) -> Dict[str, Any]:
    """Convenience function to sync availability for a channel"""
    property_channel = PropertyChannel.objects.get(id=property_channel_id)
    service = AvailabilitySyncService(property_channel)
    return service.sync_availability(start_date, end_date)


def process_channel_webhook(property_channel_id: int, webhook_data: Dict[str, Any]) -> Reservation:
    """Convenience function to process OTA webhook"""
    property_channel = PropertyChannel.objects.get(id=property_channel_id)
    service = ReservationWebhookService(property_channel)
    return service.process_reservation(webhook_data)


def handle_channel_webhook(property_channel: PropertyChannel, webhook_data: Dict[str, Any]):
    """Process an OTA webhook; returns (reservation, outcome). See ReservationWebhookService.process."""
    return ReservationWebhookService(property_channel).process(webhook_data)
