"""
Custom permission classes for role-based access control.
"""
from rest_framework.permissions import BasePermission


class IsSuperuser(BasePermission):
    """
    Permission class that allows access only to superusers.
    Used for: Properties, Users, System Settings
    """
    def has_permission(self, request, view):
        return request.user and request.user.is_superuser


class IsAdminOrManager(BasePermission):
    """
    Permission class that allows access to Admin and Manager roles.
    Used for: Property management, Staff management
    """
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        return request.user.is_superuser or request.user.role in ['ADMIN', 'MANAGER']


class IsFrontDeskOrAbove(BasePermission):
    """
    Permission class for Front Desk staff and above.
    Used for: Reservations, Guest management, Check-in/out
    """
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        allowed_roles = ['ADMIN', 'MANAGER', 'FRONT_DESK']
        return request.user.is_superuser or request.user.role in allowed_roles


class IsHousekeepingStaff(BasePermission):
    """
    Permission class for Housekeeping staff.
    Used for: Housekeeping tasks, Room status updates
    """
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        allowed_roles = ['ADMIN', 'MANAGER', 'HOUSEKEEPING']
        return request.user.is_superuser or request.user.role in allowed_roles


class IsMaintenanceStaff(BasePermission):
    """
    Permission class for Maintenance staff.
    Used for: Maintenance requests, Work orders
    """
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        allowed_roles = ['ADMIN', 'MANAGER', 'MAINTENANCE']
        return request.user.is_superuser or request.user.role in allowed_roles


class IsAccountantOrAbove(BasePermission):
    """
    Permission class for Accountants and above.
    Used for: Financial reports, Billing, Revenue data
    """
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        allowed_roles = ['ADMIN', 'MANAGER', 'ACCOUNTANT']
        return request.user.is_superuser or request.user.role in allowed_roles


class IsPOSStaff(BasePermission):
    """
    Permission class for POS staff.
    Used for: POS operations, Menu management, Order processing
    """
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        allowed_roles = ['ADMIN', 'MANAGER', 'POS_STAFF']
        return request.user.is_superuser or request.user.role in allowed_roles


class IsAccountantOrPOS(BasePermission):
    """
    Permission class for Accountants and POS staff.
    Used for: Cashier shifts — both POS staff (open/close drawer) and
    Accountants (reconciliation) need access.
    """
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        allowed_roles = ['ADMIN', 'MANAGER', 'ACCOUNTANT', 'POS_STAFF']
        return request.user.is_superuser or request.user.role in allowed_roles


class IsGuest(BasePermission):
    """
    Permission class for Guest users.
    Used for: Guest portal, View own reservations, Own bills
    """
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        return request.user.role == 'GUEST'


class CanViewInvoices(BasePermission):
    """
    Permission class for viewing invoices.
    Front Desk can view invoices for check-out, but not full billing access.
    """
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        allowed_roles = ['ADMIN', 'MANAGER', 'ACCOUNTANT', 'FRONT_DESK']
        # Front desk can only read invoices, not create/modify
        if request.user.role == 'FRONT_DESK':
            return request.method in ['GET', 'HEAD', 'OPTIONS']
        return request.user.is_superuser or request.user.role in allowed_roles


class IsReadOnly(BasePermission):
    """
    Permission class that allows read-only access.
    Allows: GET, HEAD, OPTIONS
    Denies: POST, PUT, PATCH, DELETE
    """
    def has_permission(self, request, view):
        return request.method in ['GET', 'HEAD', 'OPTIONS']


class CanManageUsers(BasePermission):
    """
    Permission class for user management.
    Superusers and Admins can manage users system-wide.
    Managers can manage staff within their own property (view filters queryset accordingly).
    """
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        allowed_roles = ['ADMIN', 'MANAGER']
        return request.user.is_superuser or request.user.role in allowed_roles


class CanManageProperties(BasePermission):
    """
    Permission class for property management.
    Superusers, Admins, and Managers can manage properties.
    """
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        
        # Superusers, Admins, Managers can do everything
        allowed_roles = ['ADMIN', 'MANAGER']
        return request.user.is_superuser or request.user.role in allowed_roles


class IsFrontDeskOrPOS(BasePermission):
    """
    Permission class for POS order read access.
    FRONT_DESK staff need to view POS orders (e.g. to post charges to rooms).
    POS_STAFF, ADMIN, MANAGER can also access.
    """
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        allowed_roles = ['ADMIN', 'MANAGER', 'FRONT_DESK', 'POS_STAFF']
        return request.user.is_superuser or request.user.role in allowed_roles


class IsFrontDeskOrMaintenance(BasePermission):
    """
    Permission for submitting maintenance requests.
    FRONT_DESK can report issues; MAINTENANCE workers can create/manage tasks.
    ADMIN and MANAGER have full access.
    """
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        allowed_roles = ['ADMIN', 'MANAGER', 'FRONT_DESK', 'MAINTENANCE']
        return request.user.is_superuser or request.user.role in allowed_roles


class IsAccountantOrFrontDesk(BasePermission):
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        allowed_roles = ['ADMIN', 'MANAGER', 'ACCOUNTANT', 'FRONT_DESK']
        return request.user.is_superuser or request.user.role in allowed_roles


class IsFrontDeskOrHousekeeping(BasePermission):
    """
    Permission class for rooms listing (read-only list).
    ADMIN, MANAGER, FRONT_DESK, HOUSEKEEPING and MAINTENANCE can list rooms
    (maintenance staff report issues by room).
    """
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        allowed_roles = ['ADMIN', 'MANAGER', 'FRONT_DESK', 'HOUSEKEEPING', 'MAINTENANCE']
        return request.user.is_superuser or request.user.role in allowed_roles


class CanViewBilling(BasePermission):
    """
    ADMIN, MANAGER, ACCOUNTANT: full access.
    FRONT_DESK: read-only (GET/HEAD/OPTIONS).
    """
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        if request.user.is_superuser or request.user.role in ('ADMIN', 'MANAGER', 'ACCOUNTANT'):
            return True
        if request.user.role == 'FRONT_DESK':
            return request.method in ('GET', 'HEAD', 'OPTIONS')
        return False


class IsAdminForWrite(BasePermission):
    """
    Read for anyone the other permission classes allow; create/update/delete only
    for superusers and the ADMIN role. Used for global master data shared by all
    properties (e.g. OTA channels) - a property manager must not change it.
    """
    SAFE = ('GET', 'HEAD', 'OPTIONS')

    def has_permission(self, request, view):
        if request.method in self.SAFE:
            return True
        user = request.user
        return bool(user and user.is_authenticated and (user.is_superuser or user.role == 'ADMIN'))


class IsAdminToCreateOrDeleteProperty(BasePermission):
    """
    Creating a new property or deleting one (which cascades and wipes all of its
    data) is limited to superusers and the ADMIN role. Managers may still edit
    their own property.
    """
    def has_permission(self, request, view):
        if request.method not in ('POST', 'DELETE'):
            return True
        user = request.user
        return bool(user and user.is_authenticated and (user.is_superuser or user.role == 'ADMIN'))
