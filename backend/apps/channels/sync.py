"""
Send rooms and prices for one connection and keep the log. A row says "sent" and the
connection gets a ``last_sync`` only after the provider accepted the data.
"""
import logging
from datetime import date
from decimal import Decimal

from django.utils import timezone

from .models import AvailabilityUpdate, RateUpdate, SyncLog
from .payloads import availability_payload, rates_payload
from .providers import AVAILABILITY, NOT_CONNECTED_TEXT, RATES, ProviderError, get_provider

logger = logging.getLogger(__name__)

LABEL = {AVAILABILITY: 'Free rooms', RATES: 'Prices'}


def log_sync(property_channel, kind, status, message, records=0):
    return SyncLog.objects.create(
        channel=property_channel.channel, property_channel=property_channel, type=kind, status=status,
        message=message, records_synced=records,
        error_details='' if status == SyncLog.Status.SUCCESS else message)


def _result(kind, code, message, records=0):
    return {'kind': kind, 'success': code == 'SENT', 'connected': code != 'NOT_CONNECTED', 'code': code,
            'message': message, 'total_synced': records, 'errors': [] if code == 'SENT' else [message]}


def sync(property_channel, kind, start, end):
    """Send AVAILABILITY or RATES for start..end (both included). Returns a result dict."""
    def failed(code, message, status=SyncLog.Status.FAILED):
        log_sync(property_channel, kind, status, message)
        return _result(kind, code, message)

    provider = get_provider(property_channel)
    if provider is None:
        return failed('NOT_CONNECTED', NOT_CONNECTED_TEXT, SyncLog.Status.NOT_CONNECTED)
    if not (property_channel.sync_availability if kind == AVAILABILITY else property_channel.sync_rates):
        return failed('SWITCHED_OFF', f'{LABEL[kind]} are switched off for this booking site.')
    build = availability_payload if kind == AVAILABILITY else rates_payload
    payload = build(property_channel, start, end)
    if not payload['room_types']:
        return failed('NO_ROOM_TYPES', 'No room type is linked to this booking site, so there was nothing to send.')
    try:
        provider.send(property_channel, kind, payload)
    except ProviderError as exc:
        return failed('REFUSED', str(exc) or 'The booking site did not accept the data.')
    except Exception:
        logger.exception('Sending %s for connection %s failed', kind, property_channel.pk)
        return failed('FAILED', f'{LABEL[kind]} could not be sent. Please try again later.')

    records = _write_rows(property_channel, kind, payload)
    property_channel.last_sync = timezone.now()
    property_channel.save(update_fields=['last_sync'])
    message = f'{LABEL[kind]} sent for {start:%d %b %Y} to {end:%d %b %Y}.'
    log_sync(property_channel, kind, SyncLog.Status.SUCCESS, message, records)
    return _result(kind, 'SENT', message, records)


def _write_rows(property_channel, kind, payload):
    """The history of what the provider accepted."""
    room_types = {m.channel_room_code: m.room_type for m in property_channel.room_mappings.select_related('room_type')}
    common = {'property_channel': property_channel, 'status': 'SENT', 'sent_at': timezone.now()}
    if kind == AVAILABILITY:
        rows = [AvailabilityUpdate(room_type=room_types[room['room_type_code']], availability=day['available'],
                                   date=date.fromisoformat(day['date']), **common)
                for room in payload['room_types'] for day in room['availability']]
        AvailabilityUpdate.objects.bulk_create(rows)
        return len(rows)
    plans = {m.channel_rate_code: m.rate_plan for m in property_channel.rate_mappings.select_related('rate_plan')}
    if property_channel.rate_plan:
        plans.setdefault(property_channel.rate_plan.code, property_channel.rate_plan)
    rows, count = [], 0
    for room in payload['room_types']:
        for plan in room['rate_plans']:
            for night in plan['nights']:
                count += 1
                # (a row needs a rate plan: the usual price without one is only in the log)
                if plan['rate_code'] in plans and night['price'] is not None:
                    rows.append(RateUpdate(
                        room_type=room_types[room['room_type_code']], rate_plan=plans[plan['rate_code']],
                        date=date.fromisoformat(night['date']), rate=Decimal(night['price']), **common))
    RateUpdate.objects.bulk_create(rows)
    return count
