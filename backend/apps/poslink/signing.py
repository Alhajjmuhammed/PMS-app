"""The signature on every call between the hotel and the restaurant POS, both directions."""
import hashlib
import hmac
import time

LINK_HEADER = 'X-Easyfix-Link'
TIME_HEADER = 'X-Easyfix-Timestamp'
SIGNATURE_HEADER = 'X-Easyfix-Signature'
WINDOW = 300   # seconds


def sign(key, timestamp, method, path, body=b''):
    """``path``: path and query exactly as sent; ``body``: the raw bytes."""
    message = f'{timestamp}.{method.upper()}.{path}.'.encode() + (body or b'')
    return hmac.new(key.encode(), message, hashlib.sha256).hexdigest()


def is_fresh(timestamp, now=None):
    if not (isinstance(timestamp, str) and timestamp.isascii() and timestamp.isdigit() and len(timestamp) <= 12):
        return False
    return abs((time.time() if now is None else now) - int(timestamp)) <= WINDOW


def matches(key, signature, timestamp, method, path, body=b''):
    good = sign(key, timestamp, method, path, body)
    return hmac.compare_digest(good.encode(), (signature or '').encode('utf-8', 'replace'))


def headers(link_id, key, method, path, body=b''):
    timestamp = str(int(time.time()))
    return {LINK_HEADER: link_id, TIME_HEADER: timestamp,
            SIGNATURE_HEADER: sign(key, timestamp, method, path, body)}
