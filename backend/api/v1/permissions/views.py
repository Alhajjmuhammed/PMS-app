"""
Roles & Permissions API (Dec 2026). Rules: api/perm_admin.py. Who may call what:
api/endpoint_perms.py ('permissions.views.*').

The property worked on is the caller's own; a system admin chooses one with the
X-Property-Id header (or ?property=<id>).
"""
from django.contrib.auth import get_user_model
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from api import perm_admin as A
from api import perms as P
from api.params import to_id
from api.permission_registry import CONFIGURABLE_ROLE_CODES, MODULES, SWITCHABLE_MODULES
from apps.accounts.models import CustomRole
from apps.properties.models import Property

User = get_user_model()


def _property(request):
    user = request.user
    if P.is_system_admin(user):
        if getattr(user, '_acting_property_id', None):
            return user.assigned_property
        raw = request.query_params.get('property')
        if raw:
            prop = Property.objects.filter(pk=to_id(raw)).first() if to_id(raw) else None
            if prop is None:
                raise ValidationError({'detail': 'Unknown property.', 'code': 'bad_property'})
            return prop
        if user.assigned_property_id:
            return user.assigned_property
        raise ValidationError({'detail': 'Choose a property (X-Property-Id header or ?property=<id>).',
                               'code': 'property_required'})
    return user.assigned_property


def _error(exc):
    if exc.status == 403:
        raise P.PermissionDenied(exc.permission, str(exc))
    return Response({'detail': str(exc), 'code': 'invalid' if exc.status == 400 else 'not_found'},
                    status=exc.status)


class CatalogueView(APIView):
    """Every permission, module, implication and configurable role."""

    def get(self, request):
        return Response(A.catalogue())


class MyPermissionsView(APIView):
    """What the caller may do (same as /auth/me permissions)."""

    def get(self, request):
        return Response(A.preview(request.user))


class RoleSetListView(APIView):
    def get(self, request):
        prop = _property(request)
        return Response({
            'property': {'id': prop.pk, 'name': prop.name},
            'disabled_modules': P.disabled_modules(prop),
            'roles': [A.role_set_info(prop, r, request.user) for r in CONFIGURABLE_ROLE_CODES],
        })


class RoleSetDetailView(APIView):
    """GET a role's permissions; PUT {"permissions": [...]} saves them; DELETE resets to the defaults."""

    def _role(self, role):
        if role not in CONFIGURABLE_ROLE_CODES:
            return None
        return role

    def get(self, request, role):
        if not self._role(role):
            return Response({'detail': 'Unknown role.', 'code': 'not_found'}, status=404)
        return Response(A.role_set_info(_property(request), role, request.user))

    def put(self, request, role):
        prop = _property(request)
        try:
            A.save_role_set(request.user, prop, role, request.data.get('permissions'), request)
        except A.PermError as exc:
            return _error(exc)
        return Response(A.role_set_info(prop, role, request.user))

    def delete(self, request, role):
        prop = _property(request)
        try:
            A.reset_role_set(request.user, prop, role, request)
        except A.PermError as exc:
            return _error(exc)
        return Response(A.role_set_info(prop, role, request.user))


class CustomRoleListCreateView(APIView):
    def get(self, request):
        prop = _property(request)
        roles = CustomRole.objects.filter(property=prop).select_related('property', 'updated_by') \
            .prefetch_related('assigned_users')
        return Response([A.custom_role_info(cr, request.user) for cr in roles])

    def post(self, request):
        prop = _property(request)
        try:
            cr = A.save_custom_role(request.user, prop, request.data, None, request)
        except A.PermError as exc:
            return _error(exc)
        return Response(A.custom_role_info(cr, request.user), status=status.HTTP_201_CREATED)


class CustomRoleDetailView(APIView):
    def _get(self, request, pk):
        return get_object_or_404(CustomRole.objects.select_related('property'), pk=pk,
                                 property=_property(request))

    def get(self, request, pk):
        return Response(A.custom_role_info(self._get(request, pk), request.user))

    def put(self, request, pk):
        cr = self._get(request, pk)
        try:
            cr = A.save_custom_role(request.user, cr.property, request.data, cr, request)
        except A.PermError as exc:
            return _error(exc)
        return Response(A.custom_role_info(cr, request.user))

    def patch(self, request, pk):
        return self.put(request, pk)

    def delete(self, request, pk):
        cr = self._get(request, pk)
        try:
            A.delete_custom_role(request.user, cr.property, cr, request)
        except A.PermError as exc:
            return _error(exc)
        return Response(status=status.HTTP_204_NO_CONTENT)


def _user_of_property(request, pk):
    """A staff member of the property worked on, among the accounts the caller may see
    (the same rules as /api/v1/auth/users/: delegates never see owners or system admins)."""
    prop = _property(request)
    return get_object_or_404(A.visible_users(request.user).filter(assigned_property=prop), pk=pk)


class AssignCustomRoleView(APIView):
    """POST {"custom_role": <id> | null}: give a staff member a custom role (null: back to his role)."""

    def post(self, request, pk):
        target = _user_of_property(request, pk)
        raw = request.data.get('custom_role')
        cr = None
        if raw not in (None, '', 0):
            cr = CustomRole.objects.filter(pk=to_id(raw), property_id=target.assigned_property_id).first() \
                if to_id(raw) else None
            if cr is None:
                return Response({'detail': 'Custom role not found.', 'code': 'not_found'}, status=404)
        try:
            A.assign_custom_role(request.user, target, cr, request)
        except A.PermError as exc:
            return _error(exc)
        return Response(A.preview(target))


class UserPermissionsPreviewView(APIView):
    """What a staff member can do (?role=X&custom_role=<id|none> previews a change without saving)."""

    def get(self, request, pk):
        target = _user_of_property(request, pk)
        role = request.query_params.get('role')
        raw_cr = request.query_params.get('custom_role')
        if role is None and raw_cr is None:
            return Response(A.preview(target))
        custom = Ellipsis
        if raw_cr is not None:
            if raw_cr in ('', 'none', 'null'):
                custom = None
            else:
                custom = CustomRole.objects.filter(pk=to_id(raw_cr), property_id=target.assigned_property_id) \
                    .first() if to_id(raw_cr) else None
                if custom is None:
                    return Response({'detail': 'Custom role not found.', 'code': 'not_found'}, status=404)
        if role is not None and role not in dict(User.Role.choices):
            return Response({'detail': 'Unknown role.', 'code': 'invalid'}, status=400)
        have = P.permissions_for(target, role=role, custom_role=custom)
        return Response({'user': target.pk, 'role': role or target.role, 'permissions': sorted(have),
                         'by_module': A.grouped(have), 'preview': True})


class ModuleSwitchView(APIView):
    """GET the property's modules; PUT {"disabled_modules": [...]} (system admin only)."""

    def _info(self, prop):
        off = set(P.disabled_modules(prop))
        by_plan = P.plan_hides(prop) & off
        return {
            'property': {'id': prop.pk, 'name': prop.name},
            'disabled_modules': sorted(off),
            'modules': [{'code': m, 'label': MODULES[m][0], 'enabled': m not in off,
                         'switchable': m in SWITCHABLE_MODULES and m not in by_plan,
                         'off_by_plan': m in by_plan} for m in MODULES],
        }

    def get(self, request):
        return Response(self._info(_property(request)))

    def put(self, request):
        prop = _property(request)
        try:
            A.set_disabled_modules(request.user, prop, request.data.get('disabled_modules'), request)
        except A.PermError as exc:
            return _error(exc)
        prop.refresh_from_db()
        return Response(self._info(prop))
