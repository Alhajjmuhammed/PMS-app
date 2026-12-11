"""
Business-date helpers.

A hotel's "business date" is its own local date (Property.timezone), not the
server's. The night audit closes a business date; it must not close a date
before the evening of that date, so a run that happens after local midnight
(a delayed or catch-up run) closes the previous date instead.
"""
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.utils import timezone

# Local hour from which "today" may be closed by the night audit. Before this
# hour the audit closes yesterday. Override with settings.NIGHT_AUDIT_CUTOFF_HOUR.
DEFAULT_NIGHT_AUDIT_CUTOFF_HOUR = 18


def night_audit_cutoff_hour():
    try:
        hour = int(getattr(settings, 'NIGHT_AUDIT_CUTOFF_HOUR', DEFAULT_NIGHT_AUDIT_CUTOFF_HOUR))
    except (TypeError, ValueError):
        hour = DEFAULT_NIGHT_AUDIT_CUTOFF_HOUR
    return min(max(hour, 0), 23)


def property_tz(prop):
    """The property's timezone, or the server default if it is missing/invalid."""
    name = (getattr(prop, 'timezone', '') or '').strip()
    if name:
        try:
            return ZoneInfo(name)
        except Exception:
            pass
    return timezone.get_default_timezone()


def property_now(prop, now=None):
    return timezone.localtime(now or timezone.now(), property_tz(prop))


def property_today(prop, now=None):
    """The property's current local date."""
    return property_now(prop, now).date()


def audit_business_date(prop, now=None):
    """
    The latest business date the night audit may close for ``prop`` right now:
    today (local) once the cutoff hour has passed, otherwise yesterday.
    """
    local = property_now(prop, now)
    if local.hour >= night_audit_cutoff_hour():
        return local.date()
    return local.date() - timedelta(days=1)
