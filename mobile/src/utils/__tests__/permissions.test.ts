import {
  ALL_PERMISSIONS,
  IMPLIES,
  ROLE_DEFAULTS,
  SCREEN_PERMS,
  ruleCodes,
  TAB_ORDER,
  can,
  canAny,
  canAll,
  canAccessScreen,
  canEditHousekeepingTask,
  canWorkOnHousekeepingTask,
  canWorkOnMaintenanceRequest,
  effectivePermissions,
  expandPermissions,
  isSystemAdmin,
  maintenanceStartScreen,
  visibleTabs,
} from '../permissions';
import { dashboardSource } from '../dashboard';

const role = (r: string, extra: object = {}) => ({ id: 7, role: r, ...extra });

describe('permission helpers', () => {
  it('uses the server permission list when present, not the role', () => {
    // A FRONT_DESK whose owner took cancelling away and gave reports
    const user = role('FRONT_DESK', { permissions: ['reservations.view', 'reports.view'] });
    expect(can(user, 'reservations.view')).toBe(true);
    expect(can(user, 'reservations.cancel')).toBe(false);
    expect(can(user, 'reports.view')).toBe(true);
    expect(can(user, 'frontdesk.checkin')).toBe(false);
  });

  it('an empty server list means nothing (even for ADMIN)', () => {
    expect(effectivePermissions(role('ADMIN', { permissions: [] })).size).toBe(0);
  });

  it('expands implied codes from the server list', () => {
    const user = role('X', { permissions: ['maintenance.manage'] });
    expect(canAll(user, ['maintenance.assign', 'maintenance.work', 'maintenance.view', 'maintenance.report'])).toBe(true);
  });

  it('falls back to role defaults when the server sends no permissions', () => {
    expect(can(role('FRONT_DESK'), 'frontdesk.checkin')).toBe(true);
    expect(can(role('FRONT_DESK'), 'rooms.status')).toBe(false);
    expect(can(role('FRONT_DESK'), 'maintenance.report')).toBe(true);
    expect(can(role('FRONT_DESK'), 'maintenance.view')).toBe(false);
    expect(can(role('HOUSEKEEPING'), 'rooms.status')).toBe(true);
    expect(can(role('ACCOUNTANT'), 'reports.financial')).toBe(true);
    expect(can(role('ACCOUNTANT'), 'reservations.create')).toBe(false);
    expect(can(role('POS_STAFF'), 'pos.order')).toBe(true);
    expect(can(role('POS_STAFF'), 'pos.discount')).toBe(false);
    expect(can(role('MANAGER'), 'roles.manage')).toBe(false);
    expect(can(role('MANAGER'), 'cashier.close_others')).toBe(false);
    expect(can(role('MANAGER'), 'night_audit.force')).toBe(false);
    expect(can(role('MANAGER'), 'housekeeping.supervise')).toBe(true);
    expect(can(role('MANAGER'), 'maintenance.supervise')).toBe(true);
    expect(can(role('ADMIN'), 'night_audit.force')).toBe(true);
    expect(can(role('MAINTENANCE'), 'maintenance.supervise')).toBe(false);
    expect(can(role('MANAGER'), 'reports.financial')).toBe(true);
    expect(can(role('ADMIN'), 'roles.manage')).toBe(true);
    expect(can(role('MAINTENANCE'), 'maintenance.manage')).toBe(false);
  });

  it('fails closed: no user, GUEST, unknown role, inactive', () => {
    expect(effectivePermissions(null).size).toBe(0);
    expect(effectivePermissions(role('GUEST')).size).toBe(0);
    expect(effectivePermissions(role('SOMETHING_NEW')).size).toBe(0);
    expect(effectivePermissions(role('MANAGER', { is_active: false })).size).toBe(0);
    expect(effectivePermissions(role('MANAGER', { is_active: false, permissions: ['rooms.view'] })).size).toBe(0);
  });

  it('superuser fallback has everything; isSystemAdmin from either flag', () => {
    const su = { id: 1, role: 'GUEST', is_superuser: true };
    expect(canAll(su, ALL_PERMISSIONS)).toBe(true);
    expect(isSystemAdmin(su)).toBe(true);
    expect(isSystemAdmin({ is_system_admin: true })).toBe(true);
    expect(isSystemAdmin(role('ADMIN'))).toBe(false);
  });

  it('canAny', () => {
    const user = role('X', { permissions: ['maintenance.report'] });
    expect(canAny(user, ['maintenance.view', 'maintenance.report'])).toBe(true);
    expect(canAny(user, ['maintenance.view', 'maintenance.work'])).toBe(false);
  });

  it('catalogue copies are consistent', () => {
    const all = new Set(ALL_PERMISSIONS);
    for (const [code, implied] of Object.entries(IMPLIES)) {
      expect(all.has(code)).toBe(true);
      implied.forEach((c) => expect(all.has(c)).toBe(true));
    }
    for (const codes of Object.values(ROLE_DEFAULTS)) codes.forEach((c) => expect(all.has(c)).toBe(true));
    expect(expandPermissions(['rooms.delete'])).toEqual(new Set(['rooms.delete', 'rooms.edit', 'rooms.view']));
  });
});

describe('screens', () => {
  it('denies unknown screens (default deny)', () => {
    const admin = role('ADMIN');
    expect(canAccessScreen(admin, 'SomeNewScreen')).toBe(false);
    expect(canAccessScreen(null, 'Dashboard')).toBe(false);
  });

  it('every screen rule uses real permission codes', () => {
    const all = new Set(ALL_PERMISSIONS);
    for (const rule of Object.values(SCREEN_PERMS)) {
      if (rule === 'AUTH') continue;
      ruleCodes(rule).forEach((c) => expect(all.has(c)).toBe(true));
    }
  });

  it.each([
    ['ADMIN', [...TAB_ORDER]],
    ['MANAGER', TAB_ORDER.filter((x) => x !== 'Payslips')],
    ['FRONT_DESK', ['Dashboard', 'Reservations', 'Guests', 'FrontDesk', 'Rooms', 'Maintenance', 'Billing', 'POS',
      'Notifications', 'Profile']],
    ['HOUSEKEEPING', ['Dashboard', 'Rooms', 'Housekeeping', 'Notifications', 'Profile']],
    ['MAINTENANCE', ['Dashboard', 'Rooms', 'Maintenance', 'Notifications', 'Profile']],
    ['ACCOUNTANT', ['Dashboard', 'Reservations', 'Guests', 'Billing', 'Reports', 'Payslips', 'Notifications', 'Profile']],
    ['POS_STAFF', ['Dashboard', 'POS', 'Notifications', 'Profile']],
    ['GUEST', ['Dashboard', 'Notifications', 'Profile']],
  ])('tabs of %s (role defaults)', (r, tabs) => {
    expect(visibleTabs(role(r))).toEqual(tabs);
  });

  it('tabs follow a custom permission set', () => {
    const user = role('FRONT_DESK', { permissions: ['housekeeping.view'] });
    expect(visibleTabs(user)).toEqual(['Dashboard', 'Housekeeping', 'Notifications', 'Profile']);
  });

  it('read-only reservations user may list but not create / edit / check in', () => {
    const user = role('ACCOUNTANT');
    expect(canAccessScreen(user, 'ReservationDetail')).toBe(true);
    expect(canAccessScreen(user, 'CreateReservation')).toBe(false);
    expect(canAccessScreen(user, 'ReservationEdit')).toBe(false);
    expect(canAccessScreen(user, 'CheckIn')).toBe(false);
    expect(canAccessScreen(user, 'PaymentScreen')).toBe(true);
  });

  it('front desk cannot take invoice payments by default, can check in/out', () => {
    const fd = role('FRONT_DESK');
    expect(canAccessScreen(fd, 'PaymentScreen')).toBe(false);
    expect(canAccessScreen(fd, 'CheckIn')).toBe(true);
    expect(canAccessScreen(fd, 'CheckOut')).toBe(true);
    expect(canAccessScreen(fd, 'POSScreen')).toBe(false);
  });

  it('maintenance tab starts on the report form for report-only users', () => {
    expect(maintenanceStartScreen(role('FRONT_DESK'))).toBe('CreateMaintenance');
    expect(maintenanceStartScreen(role('MAINTENANCE'))).toBe('MaintenanceList');
    expect(canAccessScreen(role('FRONT_DESK'), 'MaintenanceList')).toBe(false);
  });
});

describe('record rules (backend/api/object_perms.py)', () => {
  const hk = role('HOUSEKEEPING', { id: 5, permissions: ['housekeeping.view', 'housekeeping.work'] });
  const hkTasks = role('HOUSEKEEPING', { id: 5, permissions: ['housekeeping.tasks'] });
  const hkSupervisor = role('X', { id: 9, permissions: ['housekeeping.work', 'housekeeping.supervise'] });
  const hkManager = role('MANAGER', { id: 9, permissions: ['housekeeping.manage'] });
  const viewer = role('X', { id: 5, permissions: ['housekeeping.view'] });

  it('housekeeping: own (assigned or created) or unassigned tasks only, unless supervise', () => {
    expect(canWorkOnHousekeepingTask(hk, { assigned_to: null }, 'start')).toBe(true);
    expect(canWorkOnHousekeepingTask(hk, { assigned_to: 5 }, 'start')).toBe(true);
    expect(canWorkOnHousekeepingTask(hk, { assigned_to: 6 }, 'start')).toBe(false);
    expect(canWorkOnHousekeepingTask(hk, { assigned_to: 5 }, 'complete')).toBe(true);
    expect(canWorkOnHousekeepingTask(hk, { assigned_to: { id: 5 } }, 'complete')).toBe(true);
    expect(canWorkOnHousekeepingTask(hk, { assigned_to: 6 }, 'complete')).toBe(false);
    expect(canWorkOnHousekeepingTask(hk, { assigned_to: 6, created_by: 5 }, 'complete')).toBe(true);
    expect(canWorkOnHousekeepingTask(hk, { assigned_to: null }, 'complete')).toBe(false);
    expect(canWorkOnHousekeepingTask(hkSupervisor, { assigned_to: 6 }, 'complete')).toBe(true);
    expect(canWorkOnHousekeepingTask(hkManager, { assigned_to: 6 }, 'complete')).toBe(true);
    expect(canWorkOnHousekeepingTask(viewer, { assigned_to: 5 }, 'start')).toBe(false);
    // the HOUSEKEEPING default has no supervise
    expect(canWorkOnHousekeepingTask(role('HOUSEKEEPING', { id: 5 }), { assigned_to: 6 }, 'complete')).toBe(false);
  });

  it('housekeeping edit: tasks permission, own tasks unless supervise', () => {
    expect(canEditHousekeepingTask(hk, { assigned_to: 5 })).toBe(false);
    expect(canEditHousekeepingTask(hkTasks, { assigned_to: 5 })).toBe(true);
    expect(canEditHousekeepingTask(hkTasks, { assigned_to: 6, created_by: 5 })).toBe(true);
    expect(canEditHousekeepingTask(hkTasks, { assigned_to: 6 })).toBe(false);
    expect(canEditHousekeepingTask(hkManager, { assigned_to: 6 })).toBe(true);
  });

  it('maintenance: reported / assigned requests (pool only to start), anyone with supervise', () => {
    const tech = role('MAINTENANCE', { id: 5 });
    expect(canWorkOnMaintenanceRequest(tech, { assigned_to: null }, 'start')).toBe(true);
    expect(canWorkOnMaintenanceRequest(tech, { assigned_to: null })).toBe(false);
    expect(canWorkOnMaintenanceRequest(tech, { assigned_to: null, reported_by: 5 })).toBe(true);
    expect(canWorkOnMaintenanceRequest(tech, { assigned_to: 5 })).toBe(true);
    expect(canWorkOnMaintenanceRequest(tech, { assigned_to: 8 })).toBe(false);
    expect(canWorkOnMaintenanceRequest(tech, { assigned_to: 8 }, 'start')).toBe(false);
    expect(canWorkOnMaintenanceRequest(tech, { assigned_to: 8, reported_by: 5 })).toBe(true);
    const supervisor = role('X', { id: 1, permissions: ['maintenance.work', 'maintenance.supervise'] });
    expect(canWorkOnMaintenanceRequest(supervisor, { assigned_to: 8 })).toBe(true);
    // maintenance.assign implies supervise
    expect(canWorkOnMaintenanceRequest(role('X', { id: 1, permissions: ['maintenance.assign'] }), { assigned_to: 8 })).toBe(true);
    expect(canWorkOnMaintenanceRequest(role('MANAGER', { id: 1 }), { assigned_to: 8 })).toBe(true);
    expect(canWorkOnMaintenanceRequest(role('FRONT_DESK', { id: 5 }), { assigned_to: null }, 'start')).toBe(false);
  });
});

describe('dashboard', () => {
  it('only calls endpoints the user may use', () => {
    expect(dashboardSource(role('MANAGER'))).toBe('reports');
    expect(dashboardSource(role('ACCOUNTANT'))).toBe('reports');
    expect(dashboardSource(role('FRONT_DESK'))).toBe('frontdesk');
    expect(dashboardSource(role('HOUSEKEEPING'))).toBeNull();
    expect(dashboardSource(role('POS_STAFF'))).toBeNull();
    expect(dashboardSource(role('FRONT_DESK', { permissions: ['reports.view'] }))).toBe('reports');
  });
});
