"""
Notifications on the staff's phones, through Expo's push service (the app registers an
Expo push token, see mobile/PUSH_NOTIFICATIONS.md).

  send_waiting    sends the PENDING notifications; a row is taken with one UPDATE, so it
                  goes out once
  check_receipts  asks later what became of them; phones without the app are forgotten

A phone belongs to whoever signed in on it last. Before sending it is checked again that
the person still works at the hotel the notification is about.
"""
import logging
from datetime import timedelta

import requests
from django.conf import settings
from django.utils import timezone

from .models import Notification, PushDeviceToken, PushTicket

logger = logging.getLogger(__name__)

SEND_URL = 'https://exp.host/--/api/v2/push/send'
RECEIPTS_URL = 'https://exp.host/--/api/v2/push/getReceipts'
CHUNK = 100            # the most the service takes at once
RECEIPT_CHUNK = 300
TIMEOUT = 10
# A notification nobody could send for this long is old news: it stays in the app's list.
GIVE_UP_AFTER = timedelta(minutes=30)
RECEIPTS_AFTER = timedelta(minutes=15)
RECEIPTS_KEPT = timedelta(hours=24)


def push_ready():
    return bool(getattr(settings, 'PUSH_NOTIFICATIONS_ENABLED', False))


def is_expo_token(token):
    return token.startswith(('ExponentPushToken[', 'ExpoPushToken[')) and token.endswith(']')


def _post(url, body):
    headers = {'Accept': 'application/json'}
    if getattr(settings, 'EXPO_ACCESS_TOKEN', ''):
        headers['Authorization'] = f'Bearer {settings.EXPO_ACCESS_TOKEN}'
    return requests.post(url, json=body, headers=headers, timeout=TIMEOUT)


def _may_have(notification):
    """The person is still there and still works at the hotel it is about."""
    from api.perms import module_on
    user = notification.user
    if not user.is_active:
        return False
    if notification.property_id is None:
        return True
    return user.assigned_property_id == notification.property_id and module_on(notification.property, 'notifications')


def _message(notification, device):
    from .events import push_text
    title, body = push_text(notification)
    return {
        'to': device.token, 'title': title, 'body': body, 'sound': 'default', 'channelId': 'default',
        'priority': 'high' if notification.priority in ('HIGH', 'URGENT') else 'default',
        # No names or texts here: the app asks the server for them after the tap.
        'data': {'notification_id': notification.pk, 'link': notification.link},
    }


def send_waiting(limit=500):
    """Send what is waiting. Returns how many phones the service took a message for."""
    Notification.objects.filter(
        push_status='PENDING', created_at__lt=timezone.now() - GIVE_UP_AFTER).update(push_status='FAILED')
    if not push_ready():
        return 0
    pairs = []
    waiting = Notification.objects.filter(push_status='PENDING').select_related(
        'user', 'property').order_by('pk')[:limit]
    for notification in list(waiting):
        if not Notification.objects.filter(pk=notification.pk, push_status='PENDING').update(push_status='SENDING'):
            continue   # another worker has it
        devices = [d for d in notification.user.push_devices.filter(is_active=True) if is_expo_token(d.token)] \
            if _may_have(notification) else []
        if devices:
            pairs += [(notification, device) for device in devices]
        else:
            _mark([notification], '')
    return sum(_send_chunk(pairs[i:i + CHUNK]) for i in range(0, len(pairs), CHUNK))


def _mark(notifications, status):
    Notification.objects.filter(pk__in={n.pk for n in notifications}).update(push_status=status)


def _send_chunk(pairs):
    notifications = [notification for notification, _device in pairs]
    try:
        response = _post(SEND_URL, [_message(*pair) for pair in pairs])
        if response.status_code == 429 or response.status_code >= 500:
            logger.warning('Push service is busy (%s); trying again later', response.status_code)
            _mark(notifications, 'PENDING')
            return 0
        tickets = response.json().get('data')
        if response.status_code != 200 or not isinstance(tickets, list) or len(tickets) != len(pairs):
            logger.error('Push service refused the messages (%s): %s', response.status_code, response.text[:500])
            _mark(notifications, 'FAILED')
            return 0
    except requests.ConnectionError as exc:
        logger.warning('Push service not reached: %s', exc)
        _mark(notifications, 'PENDING')
        return 0
    except (requests.RequestException, ValueError, AttributeError) as exc:
        # e.g. no answer in time: they may have gone out, so not again
        logger.error('Push messages failed: %s', exc)
        _mark(notifications, 'FAILED')
        return 0

    sent, kept = set(), []
    for (notification, device), ticket in zip(pairs, tickets):
        if ticket.get('status') == 'ok':
            sent.add(notification)
            if ticket.get('id'):
                kept.append(PushTicket(ticket_id=str(ticket['id'])[:100], device=device))
        else:
            _failed(device, ticket)
    _mark([n for n in notifications if n not in sent], 'FAILED')
    _mark(sent, 'SENT')
    PushTicket.objects.bulk_create(kept, ignore_conflicts=True)
    return len(kept)


def _failed(device, answer):
    error = (answer.get('details') or {}).get('error')
    if error == 'DeviceNotRegistered':   # the app was removed, or notifications were refused
        PushDeviceToken.objects.filter(pk=device.pk).delete()
    else:
        logger.error('Push to device %s failed: %s %s', device.pk, error, answer.get('message'))


def check_receipts(now=None):
    """Ask what became of sent messages; forget phones that no longer have the app."""
    now = now or timezone.now()
    PushTicket.objects.filter(created_at__lt=now - RECEIPTS_KEPT).delete()   # no longer kept there
    if not push_ready():
        return 0
    tickets = list(PushTicket.objects.filter(created_at__lte=now - RECEIPTS_AFTER).select_related('device')[:3000])
    removed = 0
    for i in range(0, len(tickets), RECEIPT_CHUNK):
        chunk = {ticket.ticket_id: ticket for ticket in tickets[i:i + RECEIPT_CHUNK]}
        try:
            receipts = _post(RECEIPTS_URL, {'ids': list(chunk)}).json().get('data') or {}
        except (requests.RequestException, ValueError, AttributeError) as exc:
            logger.warning('Push receipts could not be read: %s', exc)
            return removed
        for ticket_id, receipt in receipts.items():
            ticket = chunk.get(ticket_id)
            if ticket is None:
                continue
            if receipt.get('status') == 'error':
                before = PushDeviceToken.objects.filter(pk=ticket.device_id).exists()
                _failed(ticket.device, receipt)
                removed += before and not PushDeviceToken.objects.filter(pk=ticket.device_id).exists()
            PushTicket.objects.filter(pk=ticket.pk).delete()
    return removed
