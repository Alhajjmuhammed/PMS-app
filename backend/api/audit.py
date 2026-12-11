"""
Server-written audit trail (ActivityLog). The API can only read it.

    from api.audit import audit
    audit(request, 'UPDATE', 'User x: role FRONT_DESK -> MANAGER', target=user, prop=user.assigned_property,
          extra={'before': ..., 'after': ...})

Logging never breaks the action being logged.
"""
import logging

logger = logging.getLogger(__name__)


def _ip(request):
    if request is None:
        return None
    try:
        from api.ratelimit import get_client_ip
        return get_client_ip(request)
    except Exception:
        return request.META.get('REMOTE_ADDR') if hasattr(request, 'META') else None


def _jsonable(value):
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_jsonable(v) for v in (sorted(value) if isinstance(value, (set, frozenset)) else value)]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def audit(request, action, description, *, user=Ellipsis, target=None, prop=Ellipsis, model_name='',
          object_id='', extra=None):
    """
    Write one ActivityLog entry.
      user:   who did it (default: request.user when signed in)
      target: the changed object (fills model_name / object_id)
      prop:   the property it belongs to (default: the actor's own property)
    """
    try:
        from apps.accounts.models import ActivityLog
        if user is Ellipsis:
            u = getattr(request, 'user', None) if request is not None else None
            user = u if getattr(u, 'is_authenticated', False) else None
        if prop is Ellipsis:
            # a system admin's X-Property-Id selection counts: he acted on that property
            prop = getattr(user, 'assigned_property', None) if user is not None else None
        if target is not None:
            model_name = model_name or type(target).__name__
            object_id = object_id or str(getattr(target, 'pk', '') or '')
        ua = ''
        if request is not None and hasattr(request, 'META'):
            ua = (request.META.get('HTTP_USER_AGENT') or '')[:500]
        ActivityLog.objects.create(
            user=user, action=action, model_name=model_name, object_id=str(object_id or ''),
            description=description[:2000], ip_address=_ip(request), user_agent=ua,
            property=prop if getattr(prop, 'pk', None) else None, extra=_jsonable(extra or {}),
        )
    except Exception:
        logger.exception('Could not write audit log entry: %s', description)
