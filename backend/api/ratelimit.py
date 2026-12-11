"""
Rate limiting decorators and utilities for API endpoints.
"""

import ipaddress

from django_ratelimit.decorators import ratelimit
from functools import wraps
from django.conf import settings
from django.http import JsonResponse


# Reverse proxies whose X-Real-IP / X-Forwarded-For headers we trust. In
# production nginx runs on the same host and proxies to gunicorn on
# 127.0.0.1, so REMOTE_ADDR is always the loopback address there.
DEFAULT_TRUSTED_PROXIES = ('127.0.0.1', '::1')


def _valid_ip(value):
    if not value:
        return None
    value = value.strip()
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return None
    return value


def get_client_ip(request):
    """
    Return the real client IP address.

    Behind nginx REMOTE_ADDR is 127.0.0.1 for every request, so keying rate
    limits on it puts every client in one shared bucket. nginx sets
    X-Real-IP (and overwrites X-Forwarded-For) with the real address, but
    those headers are only trusted when the request actually came from a
    trusted proxy (settings.RATELIMIT_TRUSTED_PROXIES). A client talking to
    the app directly cannot spoof its address this way.

    Also used as django-ratelimit's RATELIMIT_IP_META_KEY, so key='ip'
    resolves to the real client address everywhere.
    """
    meta = getattr(request, 'META', {})
    remote_addr = meta.get('REMOTE_ADDR', '') or ''
    trusted = getattr(settings, 'RATELIMIT_TRUSTED_PROXIES', DEFAULT_TRUSTED_PROXIES)
    if remote_addr in trusted:
        real_ip = _valid_ip(meta.get('HTTP_X_REAL_IP'))
        if real_ip:
            return real_ip
        xff = meta.get('HTTP_X_FORWARDED_FOR', '')
        if xff:
            # Right-most entry is the one added by the nearest proxy.
            forwarded = _valid_ip(xff.split(',')[-1])
            if forwarded:
                return forwarded
    return remote_addr or '0.0.0.0'


def client_ip_key(group, request):
    """django-ratelimit key function: real client IP (see get_client_ip)."""
    return get_client_ip(request)


def token_user_or_ip_key(group, request):
    """
    django-ratelimit key function for DRF views.

    ratelimit decorators on dispatch run before DRF authentication, so
    request.user is AnonymousUser for token clients and key='user' puts all
    of them in a single 'None' bucket. This resolves the user from the
    'Authorization: Token <key>' header (one indexed lookup), falling back to
    the real client IP for anonymous / invalid-token requests.
    """
    user = getattr(request, 'user', None)
    if user is not None and getattr(user, 'is_authenticated', False):
        return f'user:{user.pk}'
    auth = request.META.get('HTTP_AUTHORIZATION', '')
    parts = auth.split()
    if len(parts) == 2 and parts[0].lower() in ('token', 'bearer'):
        from rest_framework.authtoken.models import Token
        user_id = Token.objects.filter(key=parts[1]).values_list('user_id', flat=True).first()
        if user_id is not None:
            return f'user:{user_id}'
    return f'ip:{get_client_ip(request)}'


def api_ratelimit(key='ip', rate='60/m', method=['GET', 'POST', 'PUT', 'PATCH', 'DELETE']):
    """
    Decorator for rate limiting API endpoints.
    
    Usage:
        @api_ratelimit(key='ip', rate='60/m')
        class MyAPIView(APIView):
            ...
    
    Args:
        key: What to use for rate limiting (ip, user, or user_or_ip)
        rate: Rate limit string (e.g., '60/m', '100/h', '1000/d')
        method: HTTP methods to rate limit
    """
    def decorator(view_func):
        @wraps(view_func)
        @ratelimit(key=key, rate=rate, method=method, block=True)
        def wrapped_view(request, *args, **kwargs):
            # Check if request was rate limited
            if getattr(request, 'limited', False):
                return JsonResponse({
                    'error': 'Rate limit exceeded. Please try again later.',
                    'detail': f'Maximum {rate} requests allowed.'
                }, status=429)
            return view_func(request, *args, **kwargs)
        return wrapped_view
    return decorator


# Predefined rate limits for different endpoint types

def strict_ratelimit(view_func):
    """Very strict rate limiting for sensitive operations (e.g., login, password reset)"""
    return api_ratelimit(key=token_user_or_ip_key, rate='5/m', method=['POST'])(view_func)


def moderate_ratelimit(view_func):
    """Moderate rate limiting for write operations"""
    return api_ratelimit(key=token_user_or_ip_key, rate='60/m', method=['POST', 'PUT', 'PATCH', 'DELETE'])(view_func)


def relaxed_ratelimit(view_func):
    """Relaxed rate limiting for read operations"""
    return api_ratelimit(key=token_user_or_ip_key, rate='200/m', method=['GET'])(view_func)


def public_ratelimit(view_func):
    """Rate limiting for public endpoints (no authentication required)"""
    return api_ratelimit(key='ip', rate='30/m')(view_func)
