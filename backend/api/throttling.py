"""
Custom throttling classes for rate limiting sensitive operations.
"""

from rest_framework.throttling import AnonRateThrottle, UserRateThrottle, ScopedRateThrottle


class WebhookThrottle(AnonRateThrottle):
    """
    Throttle for webhook endpoints to prevent abuse.
    Allows 60 webhook requests per minute per IP address.
    """
    scope = 'webhook'
    rate = '60/minute'
    
    def get_cache_key(self, request, view):
        """
        Use IP + property_channel_id for rate limiting.
        This prevents one malicious actor from exhausting limits for all channels.
        """
        # Get property_channel_id from URL kwargs
        property_channel_id = view.kwargs.get('property_channel_id', 'unknown')
        ident = self.get_ident(request)
        
        return self.cache_format % {
            'scope': self.scope,
            'ident': f"{ident}:{property_channel_id}"
        }


class MFAVerifyThrottle(AnonRateThrottle):
    """
    Strict throttle for MFA verification to prevent brute force attacks.
    Allows only 5 attempts per minute per user/IP.
    """
    scope = 'mfa_verify'
    rate = '5/minute'
    
    def get_cache_key(self, request, view):
        """
        Rate limit by IP address only. Never trust client-supplied identifiers.
        """
        ident = self.get_ident(request)
        return self.cache_format % {
            'scope': self.scope,
            'ident': ident
        }


class MFASendThrottle(UserRateThrottle):
    """
    Throttle for sending MFA codes (email/SMS).
    Prevents spam and SMS bombing attacks.
    Allows 3 requests per minute per user.
    """
    scope = 'mfa_send'
    rate = '3/minute'


class LoginThrottle(AnonRateThrottle):
    """
    Throttle for login attempts to prevent brute force attacks.
    Allows 10 login attempts per hour per IP.
    """
    scope = 'login'
    rate = '10/hour'


class RealClientIPMixin:
    """
    Identify anonymous clients by their real IP (X-Real-IP from a trusted
    proxy, see api.ratelimit.get_client_ip) instead of DRF's default, which
    trusts any X-Forwarded-For value.
    """

    def get_ident(self, request):
        from api.ratelimit import get_client_ip
        return get_client_ip(request)


class SensitiveRateThrottle(RealClientIPMixin, ScopedRateThrottle):
    """
    Per-IP throttle for unauthenticated sensitive endpoints (password reset).
    Uses the view's throttle_scope ('sensitive'); the rate is configured in
    REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']['sensitive'].
    """

    def get_cache_key(self, request, view):
        # Always key on the client IP (even if a session user is attached) so
        # the limit cannot be sidestepped.
        return self.cache_format % {
            'scope': self.scope,
            'ident': self.get_ident(request),
        }
