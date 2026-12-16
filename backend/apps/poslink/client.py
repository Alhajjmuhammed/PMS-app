"""
Calls from the hotel to the restaurant POS.

The address comes from the POS itself when it connects, so it is not trusted: only https
to public internet addresses, checked again on every call, and the connection goes to the
very address that was checked. Redirects are not followed and no proxy is used.
"""
import email.utils
import http.client
import ipaddress
import json
import socket
import ssl
import time
import urllib.parse

from django.conf import settings

from .signing import WINDOW
from .signing import headers as signed_headers

TIMEOUT = 8
MAX_ANSWER = 2 * 1024 * 1024
BAD_ADDRESS = 'The address of the restaurant system must be a public https address.'


class LinkError(Exception):
    """
    The POS could not be asked, or did not give a usable answer (``status``: what it answered;
    ``clock_off``: how many seconds its clock is ahead of ours, by the Date of its answer).
    """

    def __init__(self, message, status=None, clock_off=0):
        super().__init__(message)
        self.status = status
        self.clock_off = clock_off

    @property
    def wrong_clock(self):
        """Our signature was refused and the times differ too much: a new code would not help."""
        return self.status == 401 and abs(self.clock_off) >= WINDOW - 10


def _clock_off(date):
    try:
        return round(email.utils.parsedate_to_datetime(date).timestamp() - time.time())
    except (TypeError, ValueError, OverflowError):
        return 0


def local_allowed():
    """http://127.0.0.1 for development and tests, never on a real server."""
    return bool(getattr(settings, 'EASYFIX_LINK_ALLOW_LOCAL', False)
                and (settings.DEBUG or getattr(settings, 'EASYFIX_LINK_TESTING', False)))


def _is_public(address):
    ip = ipaddress.ip_address(address.split('%', 1)[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
                                 or ip.is_multicast or ip.is_unspecified)


def _resolve(host, port):
    """The first address of ``host`` when all its addresses are public."""
    addresses = [info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    if not addresses or not all(_is_public(a) for a in addresses):
        raise LinkError(BAD_ADDRESS)
    return addresses[0]


def clean_base_url(url):
    """The base address with a final slash, or ValueError. Names are looked up at every call."""
    url = url.strip() if isinstance(url, str) else ''
    try:
        parts = urllib.parse.urlsplit(url)
        port = parts.port
        host = parts.hostname or ''
    except ValueError:
        raise ValueError(BAD_ADDRESS) from None
    if not url.isascii() or any(c.isspace() for c in url) or parts.username or parts.password \
            or parts.query or parts.fragment or len(url) > 290:
        raise ValueError(BAD_ADDRESS)
    if parts.scheme == 'http':
        if not (host == '127.0.0.1' and local_allowed()):
            raise ValueError(BAD_ADDRESS)
    elif parts.scheme != 'https' or '.' not in host and ':' not in host:
        raise ValueError(BAD_ADDRESS)
    else:
        try:
            public = _is_public(host)
        except ValueError:
            public = True   # a name
        if not public:
            raise ValueError(BAD_ADDRESS)
    place = f'[{host}]' if ':' in host else host
    path = parts.path if parts.path.endswith('/') else parts.path + '/'
    return f"{parts.scheme}://{place}{f':{port}' if port else ''}{path}"


class _CheckedHTTPSConnection(http.client.HTTPSConnection):
    """Connects to the address that was checked; the certificate is checked for the name."""

    def connect(self):
        sock = socket.create_connection((_resolve(self.host, self.port), self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def call(link, method, path, *, query=None, body=None, timeout=TIMEOUT, key=None):
    """
    One signed call, ``path`` below the POS's base address. Returns the answer (a dict).
    LinkError when there is no answer, or another one than 2xx.
    """
    try:
        base = clean_base_url(link.base_url)
    except ValueError as exc:
        raise LinkError(str(exc)) from None
    parts = urllib.parse.urlsplit(base)
    target = parts.path + path + (f'?{urllib.parse.urlencode(query)}' if query else '')
    raw = b'' if body is None else json.dumps(body, separators=(',', ':')).encode()
    sent = {**signed_headers(link.link_id, key or link.key, method, target, raw),
            'Accept': 'application/json', 'User-Agent': 'Easyfix-PMS-link/1', 'Connection': 'close'}
    if raw:
        sent['Content-Type'] = 'application/json'
    if parts.scheme == 'https':
        connection = _CheckedHTTPSConnection(parts.hostname, parts.port or 443, timeout=timeout,
                                             context=ssl.create_default_context())
    else:
        connection = http.client.HTTPConnection(parts.hostname, parts.port or 80, timeout=timeout)
    until = time.monotonic() + timeout
    try:
        connection.request(method, target, body=raw or None, headers=sent)
        response = connection.getresponse()
        chunks, size = [], 0
        while True:
            if time.monotonic() > until:
                raise LinkError('The restaurant system did not answer in time.')
            chunk = response.read1(65536)
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_ANSWER:
                raise LinkError('The restaurant system sent an answer that cannot be read.')
            chunks.append(chunk)
        status, answer, date = response.status, b''.join(chunks), response.getheader('Date')
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise LinkError('The restaurant system cannot be reached.') from exc
    finally:
        connection.close()
    if not 200 <= status < 300:
        raise LinkError(f'The restaurant system answered with an error ({status}).', status=status,
                        clock_off=_clock_off(date))
    try:
        data = json.loads(answer or b'{}')
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise LinkError('The restaurant system sent an answer that cannot be read.')
    return data
