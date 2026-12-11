"""
DRF permission classes (Dec 2026: all decided by permissions, see api/perms.py).

Every class below asks the permission engine for the permission the view needs for
this request (view.required_perms, a @perm_required handler, or the endpoint table in
api/endpoint_perms.py). So a view guarded by, say, IsFrontDeskOrAbove follows the
permissions of the property - custom roles, role sets and module switches included -
without any change to the view.

Only when a view has no rule at all does a class fall back to its own permission(s),
chosen so that the built-in roles keep exactly the access the old role list gave them:

    class                     old roles (+ superuser)       fallback permission
    IsAdminOrManager          ADMIN MANAGER                 users.manage
    IsFrontDeskOrAbove        + FRONT_DESK                  reservations.create
    IsHousekeepingStaff       + HOUSEKEEPING                housekeeping.view
    IsMaintenanceStaff        + MAINTENANCE                 maintenance.view
    IsAccountantOrAbove       + ACCOUNTANT                  billing.charge
    IsPOSStaff                + POS_STAFF                   pos.order
    IsAccountantOrPOS         + ACCOUNTANT POS_STAFF        cashier.shift
    IsFrontDeskOrPOS          + FRONT_DESK POS_STAFF        pos.view
    IsFrontDeskOrMaintenance  + FRONT_DESK MAINTENANCE      maintenance.report
    IsAccountantOrFrontDesk   + ACCOUNTANT FRONT_DESK       billing.close
    IsFrontDeskOrHousekeeping + FD HOUSEKEEPING MAINTENANCE rooms.view
    CanViewBilling / CanViewInvoices: read billing.view, write billing.edit
    CanManageUsers            ADMIN MANAGER                 users.manage
    CanManageProperties       ADMIN MANAGER                 property.settings
    IsAdminForWrite           read: other classes decide; write: system admin
    IsAdminToCreateOrDeleteProperty  POST/DELETE: system admin

New code: use HasPerm with ``required_perms`` on the view (see api/endpoint_perms.py).
"""
from rest_framework.permissions import BasePermission

from api.endpoint_perms import SUPERUSER
from api.perms import HasPerm, is_system_admin, perm_required, PermissionDenied  # noqa: F401

SAFE = ('GET', 'HEAD', 'OPTIONS')


class IsSuperuser(BasePermission):
    """The system administrator only."""
    def has_permission(self, request, view):
        return is_system_admin(request.user)


class IsAdminOrManager(HasPerm):
    fallback = 'users.manage'


class IsFrontDeskOrAbove(HasPerm):
    fallback = 'reservations.create'


class IsHousekeepingStaff(HasPerm):
    fallback = 'housekeeping.view'


class IsMaintenanceStaff(HasPerm):
    fallback = 'maintenance.view'


class IsAccountantOrAbove(HasPerm):
    fallback = 'billing.charge'


class IsPOSStaff(HasPerm):
    fallback = 'pos.order'


class IsAccountantOrPOS(HasPerm):
    fallback = 'cashier.shift'


class IsGuest(BasePermission):
    """Guest accounts (no staff permissions). Unused by the API today."""
    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_active and getattr(user, 'role', None) == 'GUEST')


class CanViewInvoices(HasPerm):
    fallback = {'GET': 'billing.view', 'WRITE': 'billing.edit'}


class IsReadOnly(BasePermission):
    """Allows only GET, HEAD, OPTIONS."""
    def has_permission(self, request, view):
        return request.method in SAFE


class CanManageUsers(HasPerm):
    fallback = 'users.manage'


class CanManageProperties(HasPerm):
    fallback = 'property.settings'


class IsFrontDeskOrPOS(HasPerm):
    fallback = 'pos.view'


class IsFrontDeskOrMaintenance(HasPerm):
    fallback = 'maintenance.report'


class IsAccountantOrFrontDesk(HasPerm):
    fallback = 'billing.close'


class IsFrontDeskOrHousekeeping(HasPerm):
    fallback = 'rooms.view'


class CanViewBilling(HasPerm):
    fallback = {'GET': 'billing.view', 'WRITE': 'billing.edit'}


class IsAdminForWrite(HasPerm):
    """Global master data: writes by the system admin only (reads: the view's rule)."""
    fallback = {'GET': '@authenticated', 'WRITE': SUPERUSER}


class IsAdminToCreateOrDeleteProperty(HasPerm):
    """Creating or deleting a property: the system admin only."""
    fallback = {'GET': 'property.view', 'POST': SUPERUSER, 'DELETE': SUPERUSER, 'WRITE': 'property.settings'}
