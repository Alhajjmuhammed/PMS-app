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
from api.ratelimit import client_ip_key
from api.throttling import MFAVerifyThrottle
from .serializers import (
    LoginSerializer, MFAVerifySerializer, UserSerializer, ChangePasswordSerializer,
    UserManagementSerializer, PermissionSerializer, RoleSerializer
)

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
            return Response({
                'token': token.key,
                'user': UserSerializer(user).data
            })
        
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
            
            return Response({
                'token': token.key,
                'user': UserSerializer(user).data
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
        return Response({'message': 'Logged out successfully'})


class ProfileView(APIView):
    permission_classes = [IsAuthenticated]
    
    def get(self, request):
        serializer = UserSerializer(request.user)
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
        serializer = UserSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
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

        # Invalidate the current auth token so the client must log in again
        try:
            request.user.auth_token.delete()
        except Token.DoesNotExist:
            pass

        return Response({'message': 'Password changed successfully. Please log in again.'})


class UserListCreateView(generics.ListCreateAPIView):
    """List and create users (admin only)."""
    permission_classes = [IsAuthenticated, CanManageUsers]
    serializer_class = UserManagementSerializer

    def perform_create(self, serializer):
        user = self.request.user
        # Non-superadmins can only create users in their own property.
        if not user.is_superuser and user.assigned_property:
            # MANAGER cannot assign ADMIN or MANAGER roles (privilege escalation)
            if user.role == 'MANAGER':
                requested_role = serializer.validated_data.get('role', '')
                if requested_role in ('ADMIN', 'MANAGER'):
                    from rest_framework.exceptions import PermissionDenied
                    raise PermissionDenied('Managers cannot create Admin or Manager accounts.')
            serializer.save(assigned_property=user.assigned_property)
        else:
            serializer.save()

    def get_queryset(self):
        queryset = User.objects.all().order_by('-date_joined')

        # Superadmin sees everyone; others see only their property
        if not self.request.user.is_superuser and self.request.user.assigned_property:
            queryset = queryset.filter(assigned_property=self.request.user.assigned_property)

        # MANAGER can only see roles they are allowed to manage (not ADMIN or MANAGER)
        if not self.request.user.is_superuser and self.request.user.role == 'MANAGER':
            queryset = queryset.exclude(role__in=('ADMIN', 'MANAGER'))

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
    """Retrieve, update, or delete a user (admin only)."""
    permission_classes = [IsAuthenticated, CanManageUsers]
    serializer_class = UserManagementSerializer

    def perform_update(self, serializer):
        user = self.request.user
        # Non-superadmins cannot move a user to a different property.
        if not user.is_superuser and user.assigned_property:
            # MANAGER cannot promote a user to ADMIN or MANAGER
            if user.role == 'MANAGER':
                requested_role = serializer.validated_data.get('role')
                if requested_role in ('ADMIN', 'MANAGER'):
                    from rest_framework.exceptions import PermissionDenied
                    raise PermissionDenied('Managers cannot assign Admin or Manager roles.')
            serializer.save(assigned_property=user.assigned_property)
        else:
            serializer.save()

    def get_queryset(self):
        qs = User.objects.all()
        if not self.request.user.is_superuser and self.request.user.assigned_property:
            qs = qs.filter(assigned_property=self.request.user.assigned_property)
        # Managers cannot view/edit/delete Admin or Manager accounts (same rule as the list)
        if not self.request.user.is_superuser and self.request.user.role == 'MANAGER':
            qs = qs.exclude(role__in=('ADMIN', 'MANAGER'))
        # Nobody but a superuser can edit a superuser account through the API
        if not self.request.user.is_superuser:
            qs = qs.exclude(is_superuser=True)
        return qs

    def perform_destroy(self, instance):
        if instance.pk == self.request.user.pk:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied('You cannot delete your own account.')
        instance.delete()


class PermissionListView(APIView):
    """List all available permissions."""
    permission_classes = [IsAuthenticated]
    
    def get(self, request):
        # Get all permissions
        permissions = Permission.objects.select_related('content_type').all()
        serializer = PermissionSerializer(permissions, many=True)
        return Response(serializer.data)


class CanModifyGlobalRoles(BasePermission):
    """
    Django Groups are global (shared by every property) and can carry any
    permission, so only superusers and ADMINs may create / rename / delete
    them or change their permissions. MANAGERs keep read access.
    """
    message = 'Only administrators can modify roles.'

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        user = request.user
        return bool(user and user.is_authenticated and (user.is_superuser or user.role == 'ADMIN'))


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
