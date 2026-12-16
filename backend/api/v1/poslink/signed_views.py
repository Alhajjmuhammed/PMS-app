"""
What a connected restaurant POS calls. Nobody signs in here: every call is signed with the
key of its connection (apps/poslink/signing.py), and the hotel always comes from that
connection, never from the request.
"""
import json
from datetime import timedelta

from django.core.exceptions import RequestDataTooBig
from django.utils import timezone
from django.utils.encoding import escape_uri_path
from rest_framework.permissions import AllowAny
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from api.audit import audit
from api.endpoint_perms import PUBLIC
from api.ratelimit import get_client_ip
from apps.core.business_date import property_today
from apps.poslink import order_copy, services
from apps.poslink.models import PosLink, new_key
from apps.poslink.services import LinkRefused
from apps.poslink.signing import LINK_HEADER, SIGNATURE_HEADER, TIME_HEADER, is_fresh, matches

UNSIGNED = 'This call is not signed correctly.'
_NOBODY = new_key()   # checked for an unknown connection, so that it takes as long as a known one


class _PerAddress(SimpleRateThrottle):
    scope = 'pos_link_ip'

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': get_client_ip(request)}


class _PerLink(SimpleRateThrottle):
    scope = 'pos_link'

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': view.link.pk}


def signed_path(request):
    """Path and query as they were sent (the paths here are plain ASCII)."""
    query = request.META.get('QUERY_STRING', '')
    return escape_uri_path(request.path) + (f'?{query}' if query else '')


class _SignedView(APIView):
    """``keys``: which keys of the connection may be used for this call."""
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [_PerAddress]
    renderer_classes = [JSONRenderer]

    def keys(self, link, now):
        return [link.key] if link.is_connected else []

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        try:
            self.raw = request._request.body
        except RequestDataTooBig:
            raise LinkRefused('This call is too large.', 'INVALID', 413) from None
        self.link, self.used_key = self._check(request)
        waits = _PerLink()
        if not waits.allow_request(request, self):
            self.throttled(request, waits.wait())
        PosLink.objects.filter(pk=self.link.pk).update(last_call_at=timezone.now())

    def _check(self, request):
        """(connection, key) of a good signature. Every mistake gets the same answer."""
        link_id = request.headers.get(LINK_HEADER, '')
        link = PosLink.objects.select_related('property').filter(
            link_id=link_id).first() if link_id.isascii() and len(link_id) == 32 else None
        timestamp, signature = request.headers.get(TIME_HEADER, ''), request.headers.get(SIGNATURE_HEADER, '')
        keys = [k for k in self.keys(link, timezone.now()) if k] if link else []
        good = None
        for key in keys or [_NOBODY]:
            if matches(key, signature, timestamp, request.method, signed_path(request), self.raw) and keys:
                good = key
        if good is None or not is_fresh(timestamp):
            raise LinkRefused(UNSIGNED, 'UNAUTHORIZED', 401)
        return link, good

    def handle_exception(self, exc):
        if isinstance(exc, LinkRefused):
            response = Response(exc.body(), status=exc.status)
            response.exception = True
            return response
        response = super().handle_exception(exc)
        if isinstance(response.data, dict) and 'error' not in response.data:
            response.data = {'error': str(response.data.get('detail', 'This call cannot be used.')),
                             'code': 'TOO_MANY' if response.status_code == 429 else 'INVALID'}
        return response

    def body(self):
        try:
            return json.loads(self.raw or b'{}')
        except (ValueError, RecursionError):
            raise LinkRefused('The body must be JSON.', 'INVALID', 400) from None


def _settling(link, now):
    """Open charges can be settled after a new code (a day) and after disconnecting (90 days)."""
    keys = []
    if link.key and (link.is_connected or _recently_disconnected(link, now)):
        keys.append(link.key)
    if link.old_key and link.old_key_until and link.old_key_until > now:
        keys.append(link.old_key)
    return keys


def _recently_disconnected(link, now):
    return bool(link.disconnected_at
                and link.disconnected_at + timedelta(days=services.DISCONNECTED_DAYS) > now)


class _AlsoDisconnected(_SignedView):
    """A disconnected restaurant is told LINK_OFF for some weeks, then nothing any more."""

    def keys(self, link, now):
        return [link.key] if link.is_connected or _recently_disconnected(link, now) else []


class ConnectView(_SignedView):
    required_perms = {'POST': PUBLIC}

    def keys(self, link, now):
        return [link.pending_key if link.pending_until and link.pending_until > now else '',
                link.key if link.is_connected and link.repeat_until and link.repeat_until > now else '']

    def post(self, request):
        answer, fresh = services.connect(self.link.pk, self.used_key, self.body())
        if answer is None:
            raise LinkRefused(UNSIGNED, 'UNAUTHORIZED', 401)
        if fresh:
            self.link.refresh_from_db()
            audit(request, 'UPDATE', f'Restaurant connected: {self.link.name}', user=None, target=self.link,
                  prop=self.link.property, extra={'address': self.link.base_url})
        return Response(answer)


class PingView(_AlsoDisconnected):
    """Answers a disconnected restaurant for some weeks too: it then shows the true reason."""
    required_perms = {'GET': PUBLIC}

    def get(self, request):
        return Response(services.ping_answer(self.link))


class RoomsView(_AlsoDisconnected):
    required_perms = {'GET': PUBLIC}

    def get(self, request):
        return Response(services.find_rooms(self.link, request.query_params.get('q')))


class QuoteView(_AlsoDisconnected):
    """What an amount of the restaurant would be on the bill now; the cashier's order in ``order_ref``."""
    required_perms = {'GET': PUBLIC}

    def get(self, request):
        if not self.link.is_connected:
            raise LinkRefused('The connection with the hotel was ended.', 'LINK_OFF', why='disconnected')
        params = request.query_params
        return Response(services.quote(
            self.link, params.get('currency'), params.getlist('amount'), params.get('order_ref', '')))


class ChargesView(_AlsoDisconnected):
    required_perms = {'GET': PUBLIC, 'POST': PUBLIC}

    def get(self, request):
        if not self.link.is_connected:
            raise LinkRefused('The connection with the hotel was ended.', 'LINK_OFF')
        params = request.query_params
        start, end = services.parse_days(params, property_today(self.link.property))
        page = params.get('page') or '1'
        if not (page.isascii() and page.isdigit() and 1 <= int(page[:9]) <= 100000):
            raise LinkRefused('"page" must be a number.', 'INVALID', 400)
        return Response(services.charges_page(self.link, start, end, int(page)))

    def post(self, request):
        body = self.body()
        charge, created = services.post_charge(
            self.link, request.headers.get('Idempotency-Key', ''), services.read_charge(body))
        order_copy.keep(charge, body.get('order'))   # for the reception only; never changes the charge or its answer
        return Response(services.answer_of(charge), status=201 if created else 200)


class ChargeView(_SignedView):
    required_perms = {'GET': PUBLIC}

    def keys(self, link, now):
        return _settling(link, now)

    def get(self, request, key):
        return Response(services.answer_of(services.get_charge(self.link, key)))


class ReverseView(_SignedView):
    required_perms = {'POST': PUBLIC}

    def keys(self, link, now):
        return _settling(link, now)

    def post(self, request, key):
        body = self.body()
        body = body if isinstance(body, dict) else {}
        services.reverse_charge(self.link, key, reason=_short(body.get('reason'), 255), by=_short(body.get('by'), 100))
        return Response({'reversed': True})


def _short(value, length):
    return ' '.join(value.replace('\x00', '').split())[:length] if isinstance(value, str) else ''
