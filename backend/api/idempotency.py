"""
One entry for one press of the button. The apps send an ``idempotency_key`` with every
entry that must not be made twice and use the same key again when no answer came.

Payments, refunds, charges and discounts keep the key on their own row
(apps/billing/payments.py); bookings, orders, salary advances and repayments use
``send_once`` below.
"""
import hashlib
import json
import re

from django.db import IntegrityError, transaction
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.properties.models import SentRequest


def idempotency_key(request):
    """
    The key the app made for this entry (body ``idempotency_key`` or header
    ``Idempotency-Key``), or None for apps that do not send one.
    """
    raw = request.data.get('idempotency_key') if hasattr(request.data, 'get') else None
    raw = raw or request.headers.get('Idempotency-Key')
    if raw in (None, ''):
        return None
    if not isinstance(raw, str) or not re.fullmatch(r'[A-Za-z0-9_-]{8,64}', raw.strip()):
        raise ValidationError({'idempotency_key': ['Use 8 to 64 letters, digits, "-" or "_" (for example a UUID).']})
    return raw.strip()


def _digest(request, prop):
    sent = {k: v for k, v in request.data.items() if k != 'idempotency_key'} if hasattr(request.data, 'items') else request.data
    text = json.dumps([prop and prop.pk, request.path, sent], sort_keys=True, default=str)
    return hashlib.sha256(text.encode()).hexdigest()


def send_once(request, kind, prop, make, again):
    """
    The answer of ``make()``, which creates one entry and answers with its ``id``. When
    this request was already answered, ``again(id)`` gives the entry it made, with
    ``replayed``. A refusal is not remembered: the same key may then try again.

    The key is written before anything else, so that the second of two requests at the
    same moment waits for the first and finds what it made.
    """
    key = idempotency_key(request)
    if key is None:
        with transaction.atomic():
            return make()
    digest = _digest(request, prop)
    with transaction.atomic():
        try:
            with transaction.atomic():
                sent = SentRequest.objects.create(property=prop, kind=kind, key=key, digest=digest)
        except IntegrityError:
            sent = SentRequest.objects.filter(kind=kind, key=key).first()
            answer = again(sent.object_id) if sent and sent.digest == digest else None
            if answer is None:   # used for something else, or the entry was deleted since
                return Response({
                    'error': 'This request was already used for another entry. Check the list before trying again.',
                    'code': 'IDEMPOTENCY_KEY_REUSED'}, status=409)
            return Response({**answer, 'replayed': True})
        resp = make()
        if resp.status_code >= 400:
            sent.delete()
        else:
            sent.object_id = resp.data['id']
            sent.save(update_fields=['object_id'])
        return resp
