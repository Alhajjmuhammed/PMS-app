"""
Changing permissions and staff accounts (Dec 2026) - one set of rules for the
Roles & Permissions API, the user management API and anything else that changes who may
do what.

  - nothing is saved by reading (a role without a saved set uses the defaults)
  - only known permissions are saved; implied ones are added (edit => view ...)
  - the system admin and the hotel owner (ADMIN) may give anything the property has
    (not the switched-off modules); anybody else ("delegate", e.g. a manager given
    roles.manage / users.manage) only what he has himself, never the power to manage
    people (users.manage / roles.manage), and only to people whose permissions are all
    within his own
  - nobody changes his own role or permissions
  - every change is written to the audit log (who, what, before, after)
"""
from django.db import transaction

from api import perms as P
from api.audit import audit
from api.permission_registry import (
    ALL_CODES, CONFIGURABLE_ROLES, CONFIGURABLE_ROLE_CODES, DESCRIPTIONS, IMPLIES, LABELS, MODULES,
    OWNER_ROLE, PERMISSIONS, SWITCHABLE_MODULES, module_of,
)


class PermError(Exception):
    """A refused change; str() is a message for the person. status: HTTP status to answer."""

    def __init__(self, message, status=403, permission=None):
        super().__init__(message)
        self.status = status
        self.permission = permission


# ── reading ───────────────────────────────────────────────────────────────────

def catalogue():
    modules = []
    for code, (label, description) in MODULES.items():
        modules.append({
            'code': code, 'label': label, 'description': description,
            'switchable': code in SWITCHABLE_MODULES,
            'permissions': [p[0] for p in PERMISSIONS if module_of(p[0]) == code],
        })
    return {
        'modules': modules,
        'permissions': [{'code': c, 'label': lbl, 'description': d, 'module': module_of(c)}
                        for c, lbl, d in PERMISSIONS],
        'implies': {k: list(v) for k, v in IMPLIES.items()},
        'roles': [{'code': c, 'label': lbl} for c, lbl in CONFIGURABLE_ROLES],
        'owner_role': OWNER_ROLE,
    }


def grouped(codes):
    """{module: [codes]} in catalogue order (only modules with codes)."""
    codes = set(codes)
    out = {}
    for c, _l, _d in PERMISSIONS:
        if c in codes:
            out.setdefault(module_of(c), []).append(c)
    return out


def role_set_info(prop, role_code, actor=None):
    current, saved = P.role_permissions(prop.pk, role_code)
    defaults = P.role_defaults(role_code)
    effective = P.without_modules(current, P.disabled_modules(prop))
    info = {
        'role': role_code,
        'label': dict(CONFIGURABLE_ROLES)[role_code],
        'permissions': sorted(current),
        'effective_permissions': sorted(effective),
        'defaults': sorted(defaults),
        'is_default': not saved,
        'users': prop.users.filter(role=role_code, custom_role__isnull=True).count(),
    }
    if actor is not None:
        info['editable'] = _role_set_editable(actor, prop, role_code) is None
    return info


def custom_role_info(cr, actor=None):
    prop = cr.property
    info = {
        'id': cr.pk, 'name': cr.name, 'description': cr.description, 'base_role': cr.base_role,
        'permissions': sorted(P.expand(cr.permissions)),
        'effective_permissions': sorted(P.without_modules(P.expand(cr.permissions), P.disabled_modules(prop))),
        'users': [{'id': u.pk, 'email': u.email, 'name': u.get_full_name()}
                  for u in cr.assigned_users.all().order_by('email')],
        'created_at': cr.created_at, 'updated_at': cr.updated_at,
        'updated_by': cr.updated_by.email if cr.updated_by_id else None,
    }
    if actor is not None:
        info['editable'] = _custom_role_editable(actor, cr) is None
    return info


def preview(user):
    have = P.effective_permissions(user)
    return {
        'user': user.pk,
        'role': user.role,
        'custom_role': {'id': user.custom_role.pk, 'name': user.custom_role.name} if user.custom_role_id else None,
        'permissions': sorted(have),
        'by_module': grouped(have),
        'modules': P.enabled_modules(user),
        'is_property_admin': P.is_property_admin(user),
    }


def visible_users(user):
    """
    Accounts user may see (staff list, previews, staff profiles): the system admin all
    (only the property chosen with X-Property-Id, if any); others their property's,
    without system admins; a delegate (not the owner) also does not see owner accounts.
    """
    from apps.accounts.models import User
    qs = User.objects.select_related('assigned_property', 'custom_role')
    if P.is_system_admin(user):
        if getattr(user, '_acting_property_id', None):
            qs = qs.filter(assigned_property_id=user._acting_property_id)
        return qs
    if not getattr(user, 'assigned_property_id', None):
        return qs.none()
    qs = qs.filter(assigned_property_id=user.assigned_property_id).exclude(is_superuser=True)
    if not P.is_property_admin(user):
        qs = qs.exclude(role=OWNER_ROLE)
    return qs


# ── checks ────────────────────────────────────────────────────────────────────

def _clean(codes):
    if not isinstance(codes, (list, tuple, set)):
        raise PermError('permissions must be a list of permission codes.', 400)
    if not all(isinstance(c, str) for c in codes):
        raise PermError('permissions must be a list of permission codes (text).', 400)
    unknown = sorted({c for c in codes if c not in ALL_CODES})
    if unknown:
        raise PermError('Unknown permission: ' + ', '.join(unknown[:5]), 400)
    return P.expand(codes)


def _can_manage_permissions(actor, prop):
    if P.is_full_editor(actor, prop.pk):
        return True
    return actor.assigned_property_id == prop.pk and P.has_perm(actor, 'roles.manage')


def _check_grant(actor, prop, codes, what='these permissions'):
    """New codes must be within the actor's ceiling; delegates never hand out management."""
    ceiling = P.grant_ceiling(actor, prop)
    missing = sorted(set(codes) - ceiling)
    if missing:
        off = [c for c in missing if module_of(c) in P.disabled_modules(prop)]
        if off and len(off) == len(missing):
            raise PermError('These permissions belong to modules switched off for this property: '
                            + ', '.join(off[:8]), 400)
        raise PermError(f'You can only give permissions you have yourself. Not yours: {", ".join(missing[:8])}',
                        permission=missing[0])
    if not P.is_full_editor(actor, prop.pk) and set(codes) & P.MANAGER_PERMS:
        raise PermError('Only the hotel owner can give the power to manage staff or roles.',
                        permission=sorted(set(codes) & P.MANAGER_PERMS)[0])


def _role_set_editable(actor, prop, role_code):
    """None when actor may change this role's set, else the reason."""
    if not _can_manage_permissions(actor, prop):
        return 'You are not allowed to change permissions.'
    if P.is_full_editor(actor, prop.pk):
        return None
    if actor.role == role_code and not actor.custom_role_id:
        return 'You cannot change the permissions of your own role.'
    current, _saved = P.role_permissions(prop.pk, role_code)
    if current & P.MANAGER_PERMS:
        return 'Only the hotel owner can change a role that manages staff.'
    return None


def _custom_role_editable(actor, cr):
    if not _can_manage_permissions(actor, cr.property):
        return 'You are not allowed to change permissions.'
    if P.is_full_editor(actor, cr.property_id):
        return None
    if actor.custom_role_id == cr.pk:
        return 'You cannot change your own role.'
    if P.expand(cr.permissions) & P.MANAGER_PERMS:
        return 'Only the hotel owner can change a role that manages staff.'
    return None


# ── role sets ─────────────────────────────────────────────────────────────────

def _check_role(role_code):
    if role_code not in CONFIGURABLE_ROLE_CODES:
        raise PermError('Unknown role (the owner role and guests cannot be configured).', 404)


@transaction.atomic
def save_role_set(actor, prop, role_code, codes, request=None):
    _check_role(role_code)
    reason = _role_set_editable(actor, prop, role_code)
    if reason:
        raise PermError(reason)
    codes = _clean(codes)
    before, _saved = P.role_permissions(prop.pk, role_code)
    if not P.is_full_editor(actor, prop.pk):
        # a delegate neither gives nor takes away what he does not have himself
        codes |= set(before) - set(P.effective_permissions(actor))
    _check_grant(actor, prop, set(codes) - set(before))
    from apps.accounts.models import RolePermissionSet
    row, _ = RolePermissionSet.objects.select_for_update(no_key=True).get_or_create(property=prop, role_code=role_code)
    row.permissions = sorted(codes)
    row.updated_by = actor
    row.save()
    audit(request, 'PERMISSIONS', f'Permissions of role {role_code} changed', target=row, prop=prop,
          extra={'role': role_code, 'added': sorted(set(codes) - set(before)),
                 'removed': sorted(set(before) - set(codes))})
    return row


@transaction.atomic
def reset_role_set(actor, prop, role_code, request=None):
    _check_role(role_code)
    reason = _role_set_editable(actor, prop, role_code)
    if reason:
        raise PermError(reason)
    before, saved = P.role_permissions(prop.pk, role_code)
    if not saved:
        return
    after = P.role_defaults(role_code)
    if not P.is_full_editor(actor, prop.pk):
        mine = set(P.effective_permissions(actor))
        if not (set(before) - after) <= mine:
            raise PermError('This role has permissions you do not have; you cannot take them away.')
        _check_grant(actor, prop, after - set(before))
    from apps.accounts.models import RolePermissionSet
    RolePermissionSet.objects.filter(property=prop, role_code=role_code).delete()
    audit(request, 'PERMISSIONS', f'Permissions of role {role_code} reset to the defaults', prop=prop,
          model_name='RolePermissionSet', extra={'role': role_code, 'added': sorted(after - set(before)),
                                                 'removed': sorted(set(before) - after), 'reset': True})


# ── custom roles ──────────────────────────────────────────────────────────────

@transaction.atomic
def save_custom_role(actor, prop, data, custom_role=None, request=None):
    from apps.accounts.models import CustomRole
    if custom_role is not None:
        if custom_role.property_id != prop.pk:
            raise PermError('Role not found.', 404)
        reason = _custom_role_editable(actor, custom_role)
    else:
        reason = None if _can_manage_permissions(actor, prop) else 'You are not allowed to change permissions.'
    if reason:
        raise PermError(reason)
    name = data.get('name', custom_role.name if custom_role else '') or ''
    if not isinstance(name, str):
        raise PermError('The name must be text.', 400)
    name = name.strip()
    if not name:
        raise PermError('Give the role a name.', 400)
    if len(name) > 100:
        raise PermError('The name is too long (100 characters at most).', 400)
    base_role = data.get('base_role', custom_role.base_role if custom_role else None)
    if not isinstance(base_role, str) or base_role not in CONFIGURABLE_ROLE_CODES:
        raise PermError('base_role must be one of: ' + ', '.join(CONFIGURABLE_ROLE_CODES), 400)
    description = data.get('description', custom_role.description if custom_role else '') or ''
    if not isinstance(description, str):
        raise PermError('The description must be text.', 400)
    description = description[:255]
    if CustomRole.objects.filter(property=prop, name__iexact=name).exclude(
            pk=getattr(custom_role, 'pk', None)).exists():
        raise PermError('A role with this name already exists.', 400)
    before = P.expand(custom_role.permissions) if custom_role else set()
    if 'permissions' in data or custom_role is None:
        codes = _clean(data.get('permissions') or [])
    else:
        codes = set(before)
    if not P.is_full_editor(actor, prop.pk):
        codes |= before - set(P.effective_permissions(actor))
    _check_grant(actor, prop, codes - before)
    if custom_role is None:
        custom_role = CustomRole.objects.create(property=prop, name=name, description=description,
                                                base_role=base_role, permissions=sorted(codes),
                                                created_by=actor, updated_by=actor)
        audit(request, 'PERMISSIONS', f'Custom role "{name}" created', target=custom_role, prop=prop,
              extra={'permissions': sorted(codes), 'base_role': base_role})
    else:
        old = {'name': custom_role.name, 'base_role': custom_role.base_role}
        custom_role.name, custom_role.description, custom_role.base_role = name, description, base_role
        custom_role.permissions = sorted(codes)
        custom_role.updated_by = actor
        custom_role.save()
        audit(request, 'PERMISSIONS', f'Custom role "{name}" changed', target=custom_role, prop=prop,
              extra={'before': old, 'added': sorted(codes - before), 'removed': sorted(before - codes)})
    return custom_role


@transaction.atomic
def delete_custom_role(actor, prop, custom_role, request=None):
    if custom_role.property_id != prop.pk:
        raise PermError('Role not found.', 404)
    reason = _custom_role_editable(actor, custom_role)
    if reason:
        raise PermError(reason)
    holders = list(custom_role.assigned_users.all())
    if not P.is_full_editor(actor, prop.pk):
        mine = set(P.effective_permissions(actor))
        for holder in holders:
            if holder.pk == actor.pk:
                raise PermError('You cannot delete your own role.')
            if not P.may_manage_user(actor, holder):
                raise PermError(f'You cannot delete this role: you cannot manage {holder.email}, who has it.',
                                permission='users.manage')
            before = P.permissions_for(holder)
            after = P.permissions_for(holder, custom_role=None)
            if not after <= mine or after & P.MANAGER_PERMS:
                raise PermError(f'Deleting this role would give {holder.email} permissions you do not have '
                                '(holders go back to the permissions of their role).')
            if not (before - after) <= mine:
                raise PermError(f'Deleting this role would take from {holder.email} permissions you do not '
                                'have yourself; only the hotel owner can do that.')
    name, pk = custom_role.name, custom_role.pk
    custom_role.delete()   # holders go back to their role's permissions (SET_NULL)
    audit(request, 'PERMISSIONS', f'Custom role "{name}" deleted', prop=prop, model_name='CustomRole',
          object_id=pk, extra={'holders': [h.email for h in holders]})


@transaction.atomic
def assign_custom_role(actor, target, custom_role, request=None):
    """Give target the custom role (None: back to his role's permissions)."""
    prop = target.assigned_property
    if prop is None:
        raise PermError('This user has no property.', 400)
    if custom_role is not None and custom_role.property_id != prop.pk:
        raise PermError('Role not found.', 404)
    check_user_change(actor, target, {'custom_role': custom_role})
    before = target.custom_role.name if target.custom_role_id else None
    target.custom_role = custom_role
    target.save(update_fields=['custom_role', 'updated_at'])
    P.forget(target)
    audit(request, 'PERMISSIONS',
          f'{target.email}: custom role {before or "none"} -> {custom_role.name if custom_role else "none"}',
          target=target, prop=prop, extra={'before': before, 'after': custom_role.name if custom_role else None})
    return target


# ── module switches (system admin) ────────────────────────────────────────────

@transaction.atomic
def set_disabled_modules(actor, prop, modules, request=None):
    if not P.is_system_admin(actor):
        raise PermError('Only the system administrator can switch modules on or off.', permission='system_admin')
    if not isinstance(modules, (list, tuple)):
        raise PermError('disabled_modules must be a list of module codes.', 400)
    if not all(isinstance(m, str) for m in modules):
        raise PermError('disabled_modules must be a list of module codes (text).', 400)
    unknown = sorted({m for m in modules if m not in MODULES})
    if unknown:
        raise PermError('Unknown module: ' + ', '.join(unknown), 400)
    core = sorted({m for m in modules if m not in SWITCHABLE_MODULES})
    if core:
        raise PermError('These modules cannot be switched off: ' + ', '.join(core), 400)
    # The row as it is now: the plan may have changed since the page was opened
    now = type(prop).objects.select_for_update(no_key=True).get(pk=prop.pk)
    for code in sorted(P.plan_hides(now) - set(modules)):
        raise PermError(f'The plan of this hotel does not use the module {MODULES[code][0]}. It stays off.', 400)
    before = P.disabled_modules(now)
    prop.disabled_modules = P.clean_modules(modules)
    prop.save(update_fields=['disabled_modules', 'updated_at'])
    audit(request, 'PERMISSIONS', f'Modules changed for {prop.name}', target=prop, prop=prop,
          extra={'switched_off': sorted(set(prop.disabled_modules) - set(before)),
                 'switched_on': sorted(set(before) - set(prop.disabled_modules))})
    return prop


# ── staff accounts ────────────────────────────────────────────────────────────

ACCOUNT_FIELDS = ('role', 'custom_role', 'assigned_property', 'is_active')


def check_user_create(actor, prop, role, custom_role=None):
    """May actor create an account with this role / custom role at prop? Raises PermError."""
    if not P.has_perm(actor, 'users.manage') or (actor.assigned_property_id != getattr(prop, 'pk', None)
                                                 and not P.is_system_admin(actor)):
        raise PermError('You are not allowed to create staff accounts here.', permission='users.manage')
    if prop is None:
        raise PermError('Every staff account needs a property.', 400)
    if role == OWNER_ROLE and not P.is_system_admin(actor):
        raise PermError('Only the system administrator can create hotel owner (ADMIN) accounts.',
                        permission='system_admin')
    if custom_role is not None and custom_role.property_id != prop.pk:
        raise PermError('Custom role not found.', 400)
    if P.is_full_editor(actor, prop.pk):
        return
    from apps.accounts.models import User
    probe = User(role=role, assigned_property=prop, is_active=True, custom_role=custom_role)
    # what the account gets now, and what its stored role gives once the custom role goes
    _check_grant(actor, prop, set(P._compute(probe, custom_role)) | set(P._compute(probe, None)))


def check_user_change(actor, target, changes):
    """
    May actor make these changes ({field: new value}) to target's account? Raises PermError.
    Fields other than ACCOUNT_FIELDS / password / email only need may_manage_user.
    """
    if target.pk == actor.pk:
        touched = [f for f in ACCOUNT_FIELDS if f in changes and changes[f] != getattr(target, f)]
        if touched:
            raise PermError('You cannot change your own role, permissions, property or status.')
        if 'password' in changes or ('email' in changes and changes['email'] != target.email):
            raise PermError('Change your own email or password on your profile (it asks for your password).')
        return
    if not P.may_manage_user(actor, target):
        raise PermError('You cannot change this account (it has permissions you do not have, '
                        'or belongs to the owner / another property).', permission='users.manage')
    if 'assigned_property' in changes and getattr(changes['assigned_property'], 'pk', None) != \
            target.assigned_property_id:
        if not P.is_system_admin(actor):
            raise PermError('Only the system administrator can move an account to another property.')
        if changes['assigned_property'] is None and not target.is_superuser:
            raise PermError('Every staff account needs a property.', 400)
    role = changes.get('role', target.role)
    if role == OWNER_ROLE and target.role != OWNER_ROLE and not P.is_system_admin(actor):
        raise PermError('Only the system administrator can make someone a hotel owner (ADMIN).',
                        permission='system_admin')
    prop = changes.get('assigned_property', target.assigned_property)
    if 'custom_role' in changes:
        custom_role = changes['custom_role']
    elif custom_role_dropped_by_move(target, changes):
        custom_role = None   # moving to another property drops the custom role (see the view)
    else:
        custom_role = target.custom_role if target.custom_role_id else None
    if custom_role is not None and prop is not None and custom_role.property_id != prop.pk:
        raise PermError('Custom role not found.', 400)
    if prop is None or P.is_full_editor(actor, prop.pk):
        return
    if any(f in changes for f in ('role', 'custom_role', 'is_active')):
        # what the account gets, and what its stored role gives once the custom role goes
        # (a delegate must not leave a "dormant" manager behind a harmless custom role)
        after = set(P.permissions_for(target, role=role, custom_role=custom_role, prop=prop))
        after |= set(P.permissions_for(target, role=role, custom_role=None, prop=prop))
        _check_grant(actor, prop, after)


def custom_role_dropped_by_move(target, changes):
    """True when changes move target to another property without naming a custom role while
    he has one of his old property (it is cleared instead of failing)."""
    if 'assigned_property' not in changes or 'custom_role' in changes or not target.custom_role_id:
        return False
    new_prop = changes['assigned_property']
    return getattr(new_prop, 'pk', None) != target.custom_role.property_id


def check_user_delete(actor, target):
    if target.pk == actor.pk:
        raise PermError('You cannot delete your own account.')
    if not P.may_manage_user(actor, target):
        raise PermError('You cannot delete this account.', permission='users.manage')


def label(code):
    return LABELS.get(code, code)


def description(code):
    return DESCRIPTIONS.get(code, '')
