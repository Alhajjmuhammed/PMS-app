"""
Object-level permission rules (Dec 2026) - which records a person may see or touch
inside an endpoint he may use. Decided by permissions only (api/perms.py), never by
role names.

Housekeeping
  housekeeping.supervise: work on everybody's tasks, see every room in the room list,
  the whole-property dashboard and every stock movement. Without it a person works
  only on tasks assigned to him or created by him (edit / delete / start / complete);
  starting an unassigned task assigns it to him.

Maintenance
  maintenance.supervise: see and work on every request. Without it a person sees the
  requests he reported or is assigned to plus the open pool (unassigned, PENDING), and
  works only on requests he reported or is assigned to (he may start / claim a pool
  request, which assigns it to him).
  maintenance.assign: needed to change who a request is assigned to, on the assign
  endpoints and on PUT/PATCH of a request alike.
"""
from django.db.models import Q

from api.perms import PermissionDenied, denial_message, has_any, has_perm


# ── housekeeping ──────────────────────────────────────────────────────────────

def hk_supervises(user):
    return has_perm(user, 'housekeeping.supervise')


def hk_room_list_limited(user):
    """
    The room list shows only the rooms of the person's own tasks: housekeepers without
    housekeeping.supervise. People who need the whole house for other work (front desk,
    room editors) always see every room.
    """
    return (has_perm(user, 'housekeeping.work')
            and not has_any(user, 'housekeeping.supervise', 'frontdesk.view', 'rooms.edit'))


def hk_own_tasks_q(user):
    return Q(assigned_to=user) | Q(created_by=user)


def hk_limit_rooms(user, rooms):
    """Room querysets shown to people (room list, housekeeping room-status board): only the
    rooms of the person's own tasks when hk_room_list_limited."""
    if not hk_room_list_limited(user):
        return rooms
    from apps.housekeeping.models import HousekeepingTask
    own = HousekeepingTask.objects.filter(assigned_to=user).values_list('room_id', flat=True)
    return rooms.filter(id__in=own)


def hk_is_own_task(user, task):
    return task.assigned_to_id == user.pk or task.created_by_id == user.pk


def check_hk_task(user, task, allow_unassigned=False):
    """
    Raise the standard 403 unless user may change / start / complete this task.
    allow_unassigned: an unassigned task may be taken (starting it assigns it to the user).
    """
    if hk_supervises(user) or hk_is_own_task(user, task):
        return
    if allow_unassigned and task.assigned_to_id is None:
        return
    raise PermissionDenied('housekeeping.supervise',
                           'This task belongs to somebody else. You can only work on tasks assigned to you.')


# ── maintenance ───────────────────────────────────────────────────────────────

def mt_supervises(user):
    return has_perm(user, 'maintenance.supervise')


def mt_visible_q(user):
    """Requests a technician without maintenance.supervise may see."""
    return Q(assigned_to=user) | Q(reported_by=user) | Q(assigned_to__isnull=True, status='PENDING')


def mt_scope(user, qs):
    return qs if mt_supervises(user) else qs.filter(mt_visible_q(user))


def check_mt_request(user, req, allow_pool=False):
    """
    Raise the standard 403 unless user may work on this request. allow_pool: an
    unassigned request may be taken (start / claim assign it to the user).
    """
    if mt_supervises(user):
        return
    if req.assigned_to_id == user.pk or req.reported_by_id == user.pk:
        return
    if allow_pool and req.assigned_to_id is None:
        return
    raise PermissionDenied('maintenance.supervise',
                           'This request is assigned to somebody else. '
                           'You can only work on requests you reported or that are assigned to you.')


def require_mt_assign(user):
    if not has_perm(user, 'maintenance.assign'):
        raise PermissionDenied('maintenance.assign', denial_message(user, 'maintenance.assign'))


# ── assignable staff (pickers) ────────────────────────────────────────────────

def assignable_staff(request, work_code):
    """
    Active people of the request user's property who hold work_code (e.g.
    maintenance.work), as [{id, name, email, role}] sorted by name - for "assign to"
    pickers, so assigning does not need users.view.
    """
    from api.perms import effective_permissions
    from apps.accounts.models import User
    prop = getattr(request.user, 'assigned_property', None)
    if prop is None:
        return []
    out = []
    for u in User.objects.filter(assigned_property=prop, is_active=True).select_related('custom_role'):
        if work_code in effective_permissions(u):
            out.append({'id': u.pk, 'name': u.get_full_name(), 'email': u.email, 'role': u.role})
    out.sort(key=lambda r: (r['name'].lower(), r['id']))
    return out
