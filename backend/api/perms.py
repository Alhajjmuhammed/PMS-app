"""
The one place that decides what a person may see and do (Dec 2026).

Views, serializers and the apps ask this module - never a role name:

    from api.perms import has_perm
    if has_perm(request.user, 'billing.charge'): ...

What a person has (effective_permissions):
  - system admin (is_superuser, active): every permission, on every property; while he
    works on one property (X-Property-Id) minus the modules switched off there;
  - inactive users, GUEST, and anybody else without an assigned property: nothing
    (fail closed);
  - hotel owner (role ADMIN): every permission of his property except the modules the
    system admin switched off there;
  - staff: their custom role if they have one, else their property's permission set for
    their role (RolePermissionSet), else the built-in defaults of the role
    (permission_registry.ROLE_DEFAULTS); everything those imply (IMPLIES); minus the
    switched-off modules.

The answer is remembered on the user object; any change to permission data bumps a
generation counter (signals at the bottom), so a remembered answer is never used after
a change in this process. Other processes load users fresh for every request.
"""
from functools import wraps

from rest_framework import exceptions
from rest_framework.permissions import BasePermission

from api.permission_registry import (
    ALL_CODES, CONFIGURABLE_ROLE_CODES, IMPLIES, LABELS, MODULES, NO_PERMISSION_ROLES, OWNER_ROLE,
    ROLE_DEFAULTS, SWITCHABLE_MODULES, module_of,
)

SAFE_METHODS = ('GET', 'HEAD', 'OPTIONS')

_generation = [0]


def bump(*args, **kwargs):
    """Forget every remembered answer (permission data changed)."""
    _generation[0] += 1


# ── implications / modules ────────────────────────────────────────────────────

_closure_cache = {}


def _closure(code):
    if code not in _closure_cache:
        seen, todo = set(), [code]
        while todo:
            c = todo.pop()
            if c in seen:
                continue
            seen.add(c)
            todo.extend(IMPLIES.get(c, ()))
        _closure_cache[code] = frozenset(seen)
    return _closure_cache[code]


def expand(codes):
    """The codes plus everything they imply (unknown codes are dropped)."""
    out = set()
    for c in codes or ():
        if c in ALL_CODES:
            out |= _closure(c)
    return out


def clean_modules(modules):
    """Known, switchable module codes only."""
    return sorted({m for m in (modules or ()) if m in SWITCHABLE_MODULES})


def disabled_modules(prop):
    if prop is None:
        return []
    return clean_modules(getattr(prop, 'disabled_modules', None) or [])


def plan_hides(prop):
    """Modules that the plan of a hotel keeps off: the small restaurant module. No plan chosen: none."""
    return {'pos'} if prop is not None and prop.plan else set()


def without_modules(codes, modules):
    modules = set(modules or ())
    if not modules:
        return set(codes)
    return {c for c in codes if module_of(c) not in modules}


def property_ceiling(prop):
    """Everything anybody at this property may have: all minus switched-off modules."""
    return without_modules(ALL_CODES, disabled_modules(prop))


# ── role sets ─────────────────────────────────────────────────────────────────

def role_defaults(role_code):
    return expand(ROLE_DEFAULTS.get(role_code, ()))


def saved_role_set(prop_id, role_code):
    """The property's saved permissions for a built-in role, or None (defaults apply)."""
    if prop_id is None or role_code not in CONFIGURABLE_ROLE_CODES:
        return None
    from apps.accounts.models import RolePermissionSet
    row = RolePermissionSet.objects.filter(property_id=prop_id, role_code=role_code).only('permissions').first()
    if row is None:
        return None
    return expand(row.permissions)


def role_permissions(prop_id, role_code):
    """(permissions, is_saved) of a built-in role at a property, before module switches."""
    saved = saved_role_set(prop_id, role_code)
    if saved is not None:
        return saved, True
    return role_defaults(role_code), False


# ── effective permissions ─────────────────────────────────────────────────────

def _real_property(user):
    """The user's own property (not a system admin's X-Property-Id selection)."""
    return getattr(user, 'assigned_property', None)


def _compute(user, custom_role=Ellipsis):
    """custom_role: pass a CustomRole / None to ask "what if" (management previews)."""
    if user is None or not getattr(user, 'is_authenticated', False) or not getattr(user, 'is_active', False):
        return frozenset()
    if getattr(user, 'is_superuser', False):
        # While he works on one property (X-Property-Id) the modules switched off there
        # are off for him too, so the apps and the server agree (his SUPERUSER-only
        # endpoints, e.g. switching modules back on, do not depend on permission codes).
        if getattr(user, '_acting_property_id', None):
            return frozenset(property_ceiling(_real_property(user)))
        return frozenset(ALL_CODES)
    role = getattr(user, 'role', None)
    prop = _real_property(user)
    if prop is None or role in NO_PERMISSION_ROLES or not role:
        return frozenset()
    if role == OWNER_ROLE:
        return frozenset(property_ceiling(prop))
    if custom_role is Ellipsis:
        custom_role = user.custom_role if getattr(user, 'custom_role_id', None) else None
    if custom_role is not None and custom_role.property_id == prop.pk:
        base = expand(custom_role.permissions)
    elif role in CONFIGURABLE_ROLE_CODES:
        base, _saved = role_permissions(prop.pk, role)
    else:
        base = set()
    return frozenset(without_modules(base, disabled_modules(prop)))


def _cache_key(user):
    return (_generation[0], getattr(user, 'pk', None), getattr(user, 'role', None),
            getattr(user, 'custom_role_id', None), getattr(user, 'assigned_property_id', None),
            getattr(user, 'is_active', None), getattr(user, 'is_superuser', None),
            getattr(user, '_acting_property_id', None))


def effective_permissions(user):
    """Every permission this person has right now (frozenset of codes)."""
    if user is None:
        return frozenset()
    key = _cache_key(user)
    cached = getattr(user, '_perm_cache', None)
    if cached is not None and cached[0] == key:
        return cached[1]
    perms = _compute(user)
    try:
        user._perm_cache = (key, perms)
    except Exception:
        pass
    return perms


def forget(user):
    try:
        del user._perm_cache
    except AttributeError:
        pass


def has_perm(user, code):
    return code in effective_permissions(user)


def has_any(user, *codes):
    perms = effective_permissions(user)
    return any(c in perms for c in codes)


def has_all(user, *codes):
    perms = effective_permissions(user)
    return all(c in perms for c in codes)


def module_on(prop, module):
    """Is this module switched on at the property? (Endpoints of one module that write
    into another - POS posting to a folio, check-in opening a folio... - ask this.)"""
    return module not in disabled_modules(prop)


def require_module(prop, module):
    """403 (standard body, permission null) when the module is switched off at prop."""
    if prop is not None and not module_on(prop, module):
        raise PermissionDenied(None, f'The {MODULES[module][0]} module is switched off for this property.')


def enabled_modules(user):
    """Modules this person's property has switched on (all for a system admin, except
    while he works on one property with X-Property-Id: that property's - endpoints of
    one module that write into another ask module_on() for him too)."""
    if getattr(user, 'is_superuser', False):
        if not getattr(user, '_acting_property_id', None):
            return sorted(MODULES)
        off = set(disabled_modules(_real_property(user)))
        return [m for m in MODULES if m not in off]
    prop = _real_property(user)
    if prop is None:
        return []
    off = set(disabled_modules(prop))
    return [m for m in MODULES if m not in off]


def is_system_admin(user):
    return bool(user and getattr(user, 'is_authenticated', False) and getattr(user, 'is_active', False)
                and getattr(user, 'is_superuser', False))


def is_property_admin(user):
    """The hotel owner: active ADMIN with a property (not a system admin)."""
    return bool(user and getattr(user, 'is_authenticated', False) and getattr(user, 'is_active', False)
                and not getattr(user, 'is_superuser', False) and getattr(user, 'role', None) == OWNER_ROLE
                and getattr(user, 'assigned_property_id', None))


# ── granting rules ────────────────────────────────────────────────────────────

# Holders of these manage other people: a delegate (not the owner) never manages them.
MANAGER_PERMS = frozenset({'users.manage', 'roles.manage'})


def is_full_editor(actor, prop_id):
    """May give anything the property allows: the system admin, or the owner of that property."""
    if is_system_admin(actor):
        return True
    return is_property_admin(actor) and actor.assigned_property_id == prop_id


def grant_ceiling(actor, prop):
    """The most this actor may give to people / roles of this property."""
    if is_full_editor(actor, getattr(prop, 'pk', None)):
        return set(property_ceiling(prop))
    if getattr(actor, 'assigned_property_id', None) != getattr(prop, 'pk', None):
        return set()
    return set(effective_permissions(actor))


def may_grant(actor, codes, prop=None):
    """May actor give these permissions (with what they imply) at prop (default: his own)?"""
    if prop is None:
        prop = _real_property(actor)
    if prop is None:
        return is_system_admin(actor)
    return expand(codes) <= grant_ceiling(actor, prop)


def may_manage_user(actor, target):
    """
    May actor change / deactivate / delete target, or change target's role / permissions?
      - never yourself (nobody changes his own role or permissions)
      - system admin: anybody else
      - nobody else manages a system admin, an ADMIN (owner) account, or people of
        another property
      - the owner (ADMIN) manages everybody else of his property
      - a delegate with users.manage / roles.manage: only people whose permissions are
        all within his own, and none who manage people themselves
    """
    if actor is None or target is None or not getattr(actor, 'is_authenticated', False):
        return False
    if getattr(target, 'pk', None) is not None and target.pk == actor.pk:
        return False
    if is_system_admin(actor):
        return True
    if getattr(target, 'is_superuser', False) or getattr(target, 'role', None) == OWNER_ROLE:
        return False
    prop_id = getattr(actor, 'assigned_property_id', None)
    if not prop_id or getattr(target, 'assigned_property_id', None) != prop_id:
        return False
    mine = effective_permissions(actor)
    if not (mine & MANAGER_PERMS):
        return False
    if is_property_admin(actor):
        return True
    theirs = _compute(target) if getattr(target, 'is_active', False) else _compute_as_active(target)
    if theirs & MANAGER_PERMS:
        return False
    return set(theirs) <= set(mine)


def _compute_as_active(user):
    """Permissions an inactive user would get back if re-activated."""
    was = user.is_active
    try:
        user.is_active = True
        return _compute(user)
    finally:
        user.is_active = was


def permissions_for(user, role=None, custom_role=Ellipsis, prop=None):
    """What user would have with another role / custom role / property (what-if, no save)."""
    saved = (user.role, user.custom_role_id, getattr(user, 'assigned_property', None), user.is_active)
    saved_custom = user.custom_role if user.custom_role_id else None
    try:
        if role is not None:
            user.role = role
        if prop is not None:
            user.assigned_property = prop
        user.is_active = True
        return _compute(user, custom_role)
    finally:
        user.role = saved[0]
        user.assigned_property = saved[2]
        user.custom_role = saved_custom
        user.custom_role_id = saved[1]
        user.is_active = saved[3]
        forget(user)


# ── DRF ───────────────────────────────────────────────────────────────────────

DEFAULT_MESSAGE = 'You do not have permission to do this. Ask your manager or the hotel owner.'


class PermissionDenied(exceptions.PermissionDenied):
    """403 with a machine-readable body: {"detail", "code", "permission"}."""

    def __init__(self, permission=None, message=None):
        body = {'detail': message or DEFAULT_MESSAGE, 'code': 'permission_denied', 'permission': permission}
        super().__init__(detail=body)


def denial_message(user, code):
    acting_admin = getattr(user, 'is_superuser', False) and getattr(user, '_acting_property_id', None)
    if acting_admin and code in ALL_CODES:
        prop = _real_property(user)
        if prop is not None and module_of(code) in disabled_modules(prop):
            return f'The {MODULES[module_of(code)][0]} module is switched off for this property.'
        return DEFAULT_MESSAGE
    if code in ALL_CODES and not getattr(user, 'is_superuser', False):
        prop = _real_property(user)
        if prop is not None and module_of(code) in disabled_modules(prop):
            return f'The {MODULES[module_of(code)][0]} module is switched off for this property.'
        if prop is None:
            return 'Your account is not assigned to a property. Ask the system administrator.'
        return f'You do not have the permission "{LABELS[code]}". Ask your manager or the hotel owner.'
    return DEFAULT_MESSAGE


def check_policy(user, policy):
    """(allowed, permission code for the 403 body or None)."""
    from api.endpoint_perms import AUTH, PUBLIC, SUPERUSER
    if policy == PUBLIC:
        return True, None
    if not getattr(user, 'is_authenticated', False):
        return False, None
    if policy == AUTH:
        return True, None
    if policy == SUPERUSER:
        return is_system_admin(user), 'system_admin'
    if isinstance(policy, str):
        policy = (policy,)
    if isinstance(policy, (tuple, list, set, frozenset)) and policy:
        return has_any(user, *policy), sorted(policy)[0] if len(policy) == 1 else ' | '.join(policy)
    return False, None


def view_key(view_or_cls):
    cls = view_or_cls if isinstance(view_or_cls, type) else type(view_or_cls)
    key = f'{cls.__module__}.{cls.__qualname__}'
    return key[len('api.v1.'):] if key.startswith('api.v1.') else key


_MISSING = object()


def view_policy(view, method):
    """
    The policy that applies to view for method (an action name is tried first for
    viewsets), from view.required_perms / the handler's @perm_required / the
    endpoint table. _MISSING when nobody said anything.
    """
    from api.endpoint_perms import AUTH, VIEW_PERMS
    method = (method or 'GET').upper()
    if method == 'OPTIONS':
        return AUTH
    lookup = 'GET' if method == 'HEAD' else method
    declared = getattr(view, 'required_perms', None)
    if declared is not None:
        if not isinstance(declared, dict):
            return declared
        action = getattr(view, 'action', None)
        if action and action in declared:
            return declared[action]
        if lookup in declared:
            return declared[lookup]
        if '*' in declared:
            return declared['*']
    handler = getattr(view, lookup.lower(), None)
    marked = getattr(handler, 'required_perms', None)
    if marked is not None:
        return marked
    for klass in type(view).__mro__:
        entry = VIEW_PERMS.get(view_key(klass))
        if entry is not None:
            return entry.get(lookup, _MISSING)
    return _MISSING


class HasPerm(BasePermission):
    """
    Allows the request when the user has the permission the view needs for this method
    (view_policy). A view without any policy is refused (fail closed).
    """
    fallback = _MISSING   # legacy classes: what to require if the view has no policy

    def has_permission(self, request, view):
        policy = view_policy(view, request.method)
        if policy is _MISSING:
            policy = self.fallback_for(request)
        if policy is _MISSING:
            if not getattr(request.user, 'is_authenticated', False):
                return False
            raise PermissionDenied(None, 'This endpoint has no permission rule; access is refused.')
        ok, code = check_policy(request.user, policy)
        if ok:
            return True
        if not getattr(request.user, 'is_authenticated', False):
            return False   # DRF answers 401
        if code == 'system_admin':
            raise PermissionDenied(code, 'Only the system administrator can do this.')
        first = code.split(' | ')[0] if code else None
        raise PermissionDenied(code, denial_message(request.user, first))

    def fallback_for(self, request):
        fb = self.fallback
        if isinstance(fb, dict):
            m = 'GET' if request.method in SAFE_METHODS else 'WRITE'
            return fb.get(request.method, fb.get(m, _MISSING))
        return fb


def perm_required(*codes):
    """
    For APIView handler methods (def post(self, request, ...)) and plain function views:
    refuse with the standard 403 unless the user has any of the codes.
    HasPerm also reads it, so a decorated handler counts as the view's policy.
    """
    policy = codes[0] if len(codes) == 1 else tuple(codes)

    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            request = args[0] if hasattr(args[0], 'method') and hasattr(args[0], 'user') else args[1]
            ok, code = check_policy(request.user, policy)
            if not ok:
                if not getattr(request.user, 'is_authenticated', False):
                    raise exceptions.NotAuthenticated()
                raise PermissionDenied(code, denial_message(request.user, code.split(' | ')[0] if code else None))
            return fn(*args, **kwargs)
        wrapper.required_perms = policy
        return wrapper
    return deco


def require_perm(request, *codes):
    """Inline check inside a view: raises the standard 403 unless the user has any of the codes."""
    if not has_any(request.user, *codes):
        raise PermissionDenied(codes[0] if len(codes) == 1 else ' | '.join(codes),
                               denial_message(request.user, codes[0]))


# ── property selection for system admins ──────────────────────────────────────

PROPERTY_HEADER = 'HTTP_X_PROPERTY_ID'


def apply_acting_property(request):
    """
    A system admin may work on one property by sending the header X-Property-Id: views
    then see request.user.assigned_property = that property (in memory only, never
    saved). Others: the header is ignored. An unknown id is a 400.
    """
    user = getattr(request, 'user', None)
    raw = request.META.get(PROPERTY_HEADER)
    if not raw or not is_system_admin(user):
        return
    from api.params import to_id
    from apps.properties.models import Property
    prop = Property.objects.filter(pk=to_id(raw)).first() if to_id(raw) else None
    if prop is None:
        raise exceptions.ValidationError({'detail': 'Unknown property in X-Property-Id.', 'code': 'bad_property'})
    if getattr(user, '_acting_property_id', None) == prop.pk and user.assigned_property_id == prop.pk:
        return
    if not hasattr(user, '_real_assigned_property_id'):
        user._real_assigned_property_id = user.assigned_property_id
    user.assigned_property = prop
    user._acting_property_id = prop.pk


def install():
    """
    Hook the acting-property header into every DRF view (idempotent). The request then
    runs in the time zone of the property: timezone.localdate() and the __date lookups
    mean the hotel's day (api/middleware.py puts the server's zone back afterwards).
    """
    from django.utils import timezone
    from apps.core.business_date import property_tz
    from rest_framework.views import APIView

    if getattr(APIView.perform_authentication, '_acting_property', False):
        return
    original = APIView.perform_authentication

    def perform_authentication(self, request):
        original(self, request)
        apply_acting_property(request)
        timezone.activate(property_tz(getattr(request.user, 'assigned_property', None)))

    perform_authentication._acting_property = True
    APIView.perform_authentication = perform_authentication


def _keep_real_property(sender, instance, **kwargs):
    """Never save a system admin's X-Property-Id selection into his account."""
    real = getattr(instance, '_real_assigned_property_id', _MISSING)
    if real is not _MISSING and instance.assigned_property_id != real:
        instance._acting_restore = instance.assigned_property
        instance.assigned_property_id = real


def _restore_acting_property(sender, instance, **kwargs):
    acting = getattr(instance, '_acting_restore', None)
    if acting is not None:
        instance.assigned_property = acting
        del instance._acting_restore


def connect_signals():
    from django.db.models.signals import post_delete, post_save, pre_save
    from apps.accounts.models import CustomRole, RolePermissionSet, User
    from apps.properties.models import Property
    for model in (CustomRole, RolePermissionSet, User, Property):
        post_save.connect(bump, sender=model, dispatch_uid=f'perm_bump_save_{model.__name__}')
        post_delete.connect(bump, sender=model, dispatch_uid=f'perm_bump_del_{model.__name__}')
    pre_save.connect(_keep_real_property, sender=User, dispatch_uid='perm_keep_real_property')
    post_save.connect(_restore_acting_property, sender=User, dispatch_uid='perm_restore_acting_property')
