from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny, BasePermission, SAFE_METHODS
from rest_framework.authtoken.models import Token
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.models import Group, Permission
from django.utils.decorators import method_decorator
from django.utils import timezone
from django.db import transaction
from django.core.cache import cache
from django_ratelimit.decorators import ratelimit
from django_ratelimit.core import is_ratelimited
import secrets

from apps.accounts.mfa_utils import MFAManager, EmailMFA, SMSMFA
from api.permissions import CanManageUsers, IsAdminOrManager
from api.perms import HasPerm
from api.endpoint_perms import SUPERUSER
from api.ratelimit import client_ip_key
from api.throttling import MFAVerifyThrottle
from .serializers import (
    LoginSerializer, MFAVerifySerializer, MeSerializer, ChangePasswordSerializer,
    UserManagementSerializer, PermissionSerializer, RoleSerializer
)
from api import perm_admin
from api.audit import audit
from api.perms import PermissionDenied as PermDenied

User = get_user_model()

# Brute-force limits for login / MFA. IP limits key on the real client IP
# (X-Real-IP from nginx, see api.ratelimit.get_client_ip) - REMOTE_ADDR is
# always 127.0.0.1 behind the proxy.
LOGIN_IP_RATE = '10/m'
LOGIN_EMAIL_RATES = ('5/m', '20/h')
MFA_IP_RATE = '5/m'
MFA_MAX_ATTEMPTS_PER_TOKEN = 5  # wrong codes before the mfa_token is invalidated

_TOO_MANY_LOGINS = 'Too many login attempts. Please try again later.'


def _mfa_attempts_key(mfa_token):
    return f"mfa_attempts:{mfa_token}"


def _login_email_key(group, request):
    return (request.data.get('email') or '').strip().lower() if hasattr(request, 'data') else ''


@method_decorator(ratelimit(group='auth-login-ip', key=client_ip_key, rate=LOGIN_IP_RATE, method='POST', block=False), name='dispatch')
class LoginView(APIView):
    throttle_classes = []  # Rate limiting handled by django-ratelimit (per IP + per email)
    """
    User login endpoint with MFA enforcement.
    
    Returns:
        - If MFA is not enabled: Returns auth token immediately
        - If MFA is enabled: Returns mfa_required=True and temporary mfa_token
    """
    permission_classes = [AllowAny]
    
    def post(self, request):
        # Check if rate limited
        if getattr(request, 'limited', False):
            return Response(
                {'error': _TOO_MANY_LOGINS},
                status=status.HTTP_429_TOO_MANY_REQUESTS
            )
        
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # Per-account limit, so one account cannot be brute-forced from many IPs
        email_limited = False
        for rate in LOGIN_EMAIL_RATES:
            if is_ratelimited(request, group=f'auth-login-email-{rate}', key=_login_email_key,
                              rate=rate, method='POST', increment=True):
                email_limited = True
        if email_limited:
            return Response(
                {'error': _TOO_MANY_LOGINS},
                status=status.HTTP_429_TOO_MANY_REQUESTS
            )
        
        user = authenticate(
            email=serializer.validated_data['email'],
            password=serializer.validated_data['password']
        )
        
        if user:
            # Reject login if the user's assigned property is deactivated
            if (
                user.assigned_property is not None
                and not user.assigned_property.is_active
            ):
                return Response(
                    {'error': 'Your property is inactive. Please contact the administrator.'},
                    status=status.HTTP_403_FORBIDDEN
                )
            
            # Check if MFA is enabled for this user
            if user.mfa_enabled:
                # Generate temporary MFA session token
                mfa_token = secrets.token_urlsafe(32)
                
                # Store user ID in cache for 5 minutes
                cache_key = f"mfa_session:{mfa_token}"
                cache.set(cache_key, user.id, timeout=300)  # 5 minutes
                
                # Send MFA code based on user's MFA method. SMS users get the
                # code by email while no SMS provider is configured.
                mfa_method = MFAManager.effective_method(user)
                if mfa_method is None:
                    cache.delete(cache_key)
                    return Response(
                        {'error': 'SMS verification is unavailable and no email address is on file. '
                                  'Please contact your administrator.'},
                        status=status.HTTP_503_SERVICE_UNAVAILABLE
                    )
                if mfa_method == 'TOTP':
                    # TOTP doesn't need to send anything, user has app
                    mfa_message = "Enter the 6-digit code from your authenticator app"
                elif mfa_method == 'EMAIL':
                    # Send email with code — call EmailMFA directly to avoid re-fetching user
                    EmailMFA.send_code(user)
                    mfa_message = f"A 6-digit code has been sent to {user.email}"
                elif mfa_method == 'SMS':
                    # Send SMS with code — call SMSMFA directly to avoid re-fetching user
                    SMSMFA.send_code(user)
                    mfa_message = f"A 6-digit code has been sent to {user.phone}"
                else:
                    mfa_message = "MFA is enabled. Please enter your verification code."
                
                return Response({
                    'mfa_required': True,
                    'mfa_token': mfa_token,
                    # The method the code is actually delivered by (EMAIL for
                    # SMS users while SMS is unavailable)
                    'mfa_method': mfa_method,
                    'message': mfa_message
                }, status=status.HTTP_200_OK)
            
            # No MFA - proceed with normal login
            token, created = Token.objects.get_or_create(user=user)
            # Always update token.created to reset expiration on login (sliding window)
            token.created = timezone.now()
            token.save(update_fields=['created'])
            audit(request, 'LOGIN', f'{user.email} signed in', user=user, target=user)
            return Response({
                'token': token.key,
                'user': MeSerializer(user).data
            })
        
        known = User.objects.filter(email__iexact=serializer.validated_data['email']) \
            .select_related('assigned_property').first()
        audit(request, 'LOGIN_FAILED', f'Failed sign-in for {serializer.validated_data["email"]}', user=None,
              target=known, prop=known.assigned_property if known else None)
        return Response(
            {'error': 'Invalid credentials'},
            status=status.HTTP_401_UNAUTHORIZED
        )


@method_decorator(ratelimit(group='auth-mfa-verify-ip', key=client_ip_key, rate=MFA_IP_RATE, method='POST', block=False), name='dispatch')
class MFAVerifyView(APIView):
    """
    Verify MFA code and complete login.
    
    Requires:
        - mfa_token: Temporary session token from login response
        - mfa_code: 6-digit verification code
    """
    permission_classes = [AllowAny]
    throttle_classes = [MFAVerifyThrottle]

    @transaction.atomic
    def post(self, request):
        if getattr(request, 'limited', False):
            return Response(
                {'error': 'Too many verification attempts. Please try again later.'},
                status=status.HTTP_429_TOO_MANY_REQUESTS
            )

        serializer = MFAVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        mfa_token = serializer.validated_data['mfa_token']
        mfa_code = serializer.validated_data['mfa_code']
        
        # Get user ID from cache
        cache_key = f"mfa_session:{mfa_token}"
        user_id = cache.get(cache_key)
        
        if not user_id:
            return Response(
                {'error': 'Invalid or expired MFA session. Please log in again.'},
                status=status.HTTP_401_UNAUTHORIZED
            )
        
        try:
            user = User.objects.get(id=user_id, is_active=True)
        except User.DoesNotExist:
            return Response(
                {'error': 'User not found'},
                status=status.HTTP_401_UNAUTHORIZED
            )
        
        # Verify the MFA code against the user being verified (never look the
        # user up again by phone/email - phones are not unique)
        is_valid = MFAManager.verify_user_code(user, mfa_code)
        
        # Also check backup codes
        if not is_valid and user.backup_codes:
            is_valid = MFAManager.verify_backup_code(user, mfa_code)
            if is_valid:
                # Backup code was used - save the updated list
                user.save(update_fields=['backup_codes'])
        
        if is_valid:
            # Delete the MFA session from cache
            cache.delete(cache_key)
            cache.delete(_mfa_attempts_key(mfa_token))
            
            # Create auth token
            token, created = Token.objects.get_or_create(user=user)
            token.created = timezone.now()
            token.save(update_fields=['created'])
            audit(request, 'LOGIN', f'{user.email} signed in (with MFA)', user=user, target=user)
            
            return Response({
                'token': token.key,
                'user': MeSerializer(user).data
            })
        
        # Cap wrong codes per MFA session: after N failures the mfa_token is
        # invalidated and the user has to log in (password) again.
        attempts_key = _mfa_attempts_key(mfa_token)
        if cache.add(attempts_key, 1, timeout=300):
            attempts = 1
        else:
            try:
                attempts = cache.incr(attempts_key)
            except ValueError:
                attempts = 1
                cache.set(attempts_key, 1, timeout=300)
        if attempts >= MFA_MAX_ATTEMPTS_PER_TOKEN:
            cache.delete(cache_key)
            cache.delete(attempts_key)
            # 401 like an expired MFA session, which clients already handle
            return Response(
                {'error': 'Too many invalid codes. Please log in again.'},
                status=status.HTTP_401_UNAUTHORIZED
            )

        return Response(
            {'error': 'Invalid verification code'},
            status=status.HTTP_401_UNAUTHORIZED
        )


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]
    
    def post(self, request):
        try:
            request.user.auth_token.delete()
        except Token.DoesNotExist:
            pass
        audit(request, 'LOGOUT', f'{request.user.email} signed out', target=request.user)
        return Response({'message': 'Logged out successfully'})


class ProfileView(APIView):
    permission_classes = [IsAuthenticated]
    
    def get(self, request):
        serializer = MeSerializer(request.user)
        return Response(serializer.data)
    
    def put(self, request):
        # Changing the login email requires the current password (a stolen
        # token must not be enough to take over the account via reset).
        new_email = request.data.get('email')
        if (
            isinstance(new_email, str)
            and new_email.strip().lower() != (request.user.email or '').lower()
        ):
            current_password = request.data.get('current_password')
            if not current_password or not request.user.check_password(current_password):
                return Response(
                    {'error': 'Current password is required to change your email address.'},
                    status=status.HTTP_400_BAD_REQUEST
                )
        old_email = request.user.email
        serializer = MeSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        if request.user.email != old_email:
            audit(request, 'UPDATE', f'{old_email} changed the login email to {request.user.email}',
                  target=request.user, extra={'before': old_email, 'after': request.user.email})
        return Response(serializer.data)

    def patch(self, request):
        return self.put(request)


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]
    
    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        if not request.user.check_password(serializer.validated_data['old_password']):
            return Response(
                {'error': 'Current password is incorrect'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        request.user.set_password(serializer.validated_data['new_password'])
        request.user.save()
        audit(request, 'PASSWORD', f'{request.user.email} changed the password', target=request.user)

        # Invalidate the current auth token so the client must log in again
        try:
            request.user.auth_token.delete()
        except Token.DoesNotExist:
            pass

        return Response({'message': 'Password changed successfully. Please log in again.'})


def _deny(exc):
    """perm_admin.PermError -> the standard 403 / a 400."""
    from rest_framework.exceptions import ValidationError
    if exc.status == 403:
        raise PermDenied(exc.permission, str(exc))
    raise ValidationError({'detail': str(exc)})


def _staff_queryset(request):
    """Accounts the caller may see: system admin all; others their property's, without
    system admins (a delegate also does not see the owner accounts)."""
    from api.perms import is_property_admin, is_system_admin
    user = request.user
    qs = User.objects.select_related('assigned_property', 'custom_role')
    if is_system_admin(user):
        if getattr(user, '_acting_property_id', None):
            qs = qs.filter(assigned_property_id=user._acting_property_id)
        return qs
    if not user.assigned_property_id:
        return qs.none()
    qs = qs.filter(assigned_property_id=user.assigned_property_id).exclude(is_superuser=True)
    if not is_property_admin(user):
        qs = qs.exclude(role=User.Role.ADMIN)
    return qs


def _account_snapshot(u):
    return {'role': u.role, 'custom_role': u.custom_role.name if u.custom_role_id else None,
            'assigned_property': u.assigned_property_id, 'is_active': u.is_active, 'email': u.email}


class UserListCreateView(generics.ListCreateAPIView):
    """List and create staff accounts (users.view / users.manage, see api/perm_admin.py)."""
    permission_classes = [IsAuthenticated, CanManageUsers]
    serializer_class = UserManagementSerializer

    def perform_create(self, serializer):
        from api.perms import is_system_admin
        user = self.request.user
        data = serializer.validated_data
        if is_system_admin(user):
            prop = data.get('assigned_property') or (
                user.assigned_property if getattr(user, '_acting_property_id', None) else None)
        else:
            # Non-superadmins can only create users in their own property.
            prop = user.assigned_property
        role = data.get('role', User.Role.FRONT_DESK)
        try:
            perm_admin.check_user_create(user, prop, role, data.get('custom_role'))
        except perm_admin.PermError as exc:
            _deny(exc)
        created = serializer.save(assigned_property=prop)
        audit(self.request, 'CREATE', f'Account {created.email} created ({created.role})', target=created,
              prop=prop, extra=_account_snapshot(created))

    def get_queryset(self):
        queryset = _staff_queryset(self.request).order_by('-date_joined')

        # Filter by role
        role = self.request.query_params.get('role')
        if role:
            queryset = queryset.filter(role=role)

        # Filter by active status
        is_active = self.request.query_params.get('is_active')
        if is_active is not None:
            queryset = queryset.filter(is_active=is_active.lower() == 'true')

        return queryset


class UserDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update, or delete a staff account (see api/perm_admin.py for the rules)."""
    permission_classes = [IsAuthenticated, CanManageUsers]
    serializer_class = UserManagementSerializer

    def perform_update(self, serializer):
        actor = self.request.user
        target = serializer.instance
        changes = dict(serializer.validated_data)
        try:
            perm_admin.check_user_change(actor, target, changes)
        except perm_admin.PermError as exc:
            _deny(exc)
        before = _account_snapshot(target)
        password_changed = bool(changes.get('password'))
        if 'assigned_property' not in changes:
            saved = serializer.save()
        else:
            saved = serializer.save(assigned_property=changes['assigned_property'])
        after = _account_snapshot(saved)
        diff = {k: [before[k], after[k]] for k in before if before[k] != after[k]}
        if diff or password_changed:
            kind = 'PERMISSIONS' if set(diff) & {'role', 'custom_role', 'assigned_property', 'is_active'} \
                else 'UPDATE'
            desc = f'Account {saved.email} changed: ' + ', '.join(sorted(diff) + (['password'] if password_changed else []))
            audit(self.request, kind, desc, target=saved, prop=saved.assigned_property,
                  extra={'changes': diff, 'password_reset': password_changed})

    def get_queryset(self):
        return _staff_queryset(self.request)

    def perform_destroy(self, instance):
        try:
            perm_admin.check_user_delete(self.request.user, instance)
        except perm_admin.PermError as exc:
            _deny(exc)
        snap = _account_snapshot(instance)
        prop, pk, email = instance.assigned_property, instance.pk, instance.email
        instance.delete()
        audit(self.request, 'DELETE', f'Account {email} deleted', prop=prop, model_name='User', object_id=pk,
              extra=snap)


class PermissionListView(APIView):
    """List all Django permissions (system admin only; property permissions: /api/v1/permissions/catalogue/)."""
    permission_classes = [IsAuthenticated, HasPerm]
    
    def get(self, request):
        # Get all permissions
        permissions = Permission.objects.select_related('content_type').all()
        serializer = PermissionSerializer(permissions, many=True)
        return Response(serializer.data)


class CanModifyGlobalRoles(HasPerm):
    """
    Django Groups are global (shared by every property) and can carry any Django
    permission: the system admin only (see api/endpoint_perms.py). The apps do not use
    them; property roles are managed under /api/v1/permissions/.
    """
    fallback = SUPERUSER


class RoleListCreateView(APIView):
    """List and create roles (groups)."""
    permission_classes = [IsAuthenticated, IsAdminOrManager, CanModifyGlobalRoles]
    
    def get(self, request):
        groups = Group.objects.prefetch_related('permissions').all()
        data = []
        for group in groups:
            data.append({
                'id': group.id,
                'name': group.name,
                'description': '',  # Groups don't have description by default
                'permissions': [{
                    'id': p.id,
                    'name': p.name,
                    'codename': p.codename
                } for p in group.permissions.all()]
            })
        return Response(data)
    
    @transaction.atomic
    def post(self, request):
        serializer = RoleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        # Create group
        group = Group.objects.create(name=serializer.validated_data['name'])
        
        # Add permissions
        permission_ids = serializer.validated_data.get('permissions', [])
        if permission_ids:
            permissions = Permission.objects.filter(id__in=permission_ids)
            group.permissions.set(permissions)
        
        return Response({
            'id': group.id,
            'name': group.name,
            'description': '',
            'permissions': [{
                'id': p.id,
                'name': p.name,
                'codename': p.codename
            } for p in group.permissions.all()]
        }, status=status.HTTP_201_CREATED)


class RoleDetailView(APIView):
    """Retrieve, update, or delete a role (group)."""
    permission_classes = [IsAuthenticated, IsAdminOrManager, CanModifyGlobalRoles]
    
    def get(self, request, pk):
        try:
            group = Group.objects.prefetch_related('permissions').get(pk=pk)
            return Response({
                'id': group.id,
                'name': group.name,
                'description': '',
                'permissions': [{
                    'id': p.id,
                    'name': p.name,
                    'codename': p.codename
                } for p in group.permissions.all()]
            })
        except Group.DoesNotExist:
            return Response(
                {'error': 'Role not found'},
                status=status.HTTP_404_NOT_FOUND
            )
    
    def patch(self, request, pk):
        try:
            group = Group.objects.get(pk=pk)
        except Group.DoesNotExist:
            return Response(
                {'error': 'Role not found'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        serializer = RoleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        # Update group
        if 'name' in serializer.validated_data:
            group.name = serializer.validated_data['name']
            group.save()
        
        # Update permissions
        if 'permissions' in serializer.validated_data:
            permission_ids = serializer.validated_data['permissions']
            permissions = Permission.objects.filter(id__in=permission_ids)
            group.permissions.set(permissions)
        
        return Response({
            'id': group.id,
            'name': group.name,
            'description': '',
            'permissions': [{
                'id': p.id,
                'name': p.name,
                'codename': p.codename
            } for p in group.permissions.all()]
        })
    
    def delete(self, request, pk):
        try:
            group = Group.objects.get(pk=pk)
            group.delete()
            return Response(status=status.HTTP_204_NO_CONTENT)
        except Group.DoesNotExist:
            return Response(
                {'error': 'Role not found'},
                status=status.HTTP_404_NOT_FOUND
            )
