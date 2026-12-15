/**
 * Permissions (Dec 2026).
 *
 * The server sends the signed-in user's effective permission codes
 * (`<module>.<action>`, implications already expanded) in /auth/me and the login
 * response. The web app decides what to show ONLY from those codes - never from
 * role names. The role is used only for display and, when an old server does
 * not send `permissions`, to fall back to the role defaults below.
 *
 * ROLE_DEFAULTS / IMPLIES / ALL_CODES are a copy of backend/api/permission_registry.py
 * (kept in sync by src/lib/__tests__/permissions.test.ts).
 */

export type PermissionCode = string;

export const OWNER_ROLE = 'ADMIN';

/** code -> codes it includes (transitive, see expand). Copy of the server's IMPLIES. */
export const IMPLIES: Record<string, string[]> = {
  'property.settings': ['property.view'],
  'users.manage': ['users.view'],
  'roles.manage': ['users.view'],
  'rooms.edit': ['rooms.view'],
  'rooms.delete': ['rooms.edit'],
  'rooms.status': ['rooms.view'],
  'rooms.blocks': ['rooms.view'],
  'reservations.create': ['reservations.view'],
  'reservations.edit': ['reservations.view'],
  'reservations.cancel': ['reservations.view'],
  'reservations.reinstate': ['reservations.cancel'],
  'guests.documents': ['guests.view'],
  'guests.edit': ['guests.view'],
  'guests.delete': ['guests.edit'],
  'guests.companies': ['guests.edit'],
  'loyalty.redeem': ['loyalty.view'],
  'loyalty.adjust': ['loyalty.redeem'],
  'loyalty.manage': ['loyalty.adjust'],
  'frontdesk.checkin': ['frontdesk.view'],
  'frontdesk.checkout': ['frontdesk.view'],
  'frontdesk.checkout_unpaid': ['frontdesk.checkout'],
  'frontdesk.room_move': ['frontdesk.view'],
  'frontdesk.messages': ['frontdesk.view'],
  'frontdesk.convert': ['frontdesk.checkin'],
  'housekeeping.work': ['housekeeping.view'],
  'housekeeping.tasks': ['housekeeping.work'],
  'housekeeping.inspect': ['housekeeping.view'],
  'housekeeping.stock': ['housekeeping.view'],
  'housekeeping.inventory': ['housekeeping.stock'],
  'housekeeping.supervise': ['housekeeping.view'],
  'housekeeping.manage': ['housekeeping.tasks', 'housekeeping.inspect', 'housekeeping.inventory', 'housekeeping.supervise'],
  'maintenance.work': ['maintenance.view', 'maintenance.report'],
  'maintenance.supervise': ['maintenance.view'],
  'maintenance.assign': ['maintenance.work', 'maintenance.supervise'],
  'maintenance.manage': ['maintenance.assign'],
  'billing.edit': ['billing.view'],
  'billing.charge': ['billing.view'],
  'billing.payment': ['billing.view'],
  'billing.close': ['billing.view'],
  'billing.void': ['billing.view'],
  'billing.refund': ['billing.view'],
  'billing.discount': ['billing.view'],
  'billing.fiscal_correct': ['billing.view'],
  'cashier.reconcile': ['cashier.shift'],
  'cashier.close_others': ['cashier.shift'],
  'payroll.employees': ['payroll.view'],
  'payroll.run': ['payroll.view'],
  'payroll.approve': ['payroll.view'],
  'payroll.pay': ['payroll.view'],
  'payroll.rates': ['payroll.view'],
  'pos.order': ['pos.view'],
  'pos.discount': ['pos.order'],
  'pos.void': ['pos.order'],
  'pos.menu': ['pos.view'],
  'rates.manage': ['rates.view'],
  'channels.view': ['channels.updates'],
  'channels.manage': ['channels.view'],
  'reports.financial': ['reports.view'],
  'reports.export': ['reports.view'],
  'night_audit.run': ['night_audit.view'],
  'night_audit.rollback': ['night_audit.run'],
  'night_audit.force': ['night_audit.run'],
  'notifications.send': ['notifications.logs'],
};

/** Every permission code (copy of the server's PERMISSIONS, in display order). */
export const ALL_CODES: PermissionCode[] = [
  'property.view', 'property.settings',
  'users.view', 'users.manage', 'roles.manage', 'audit.view',
  'rooms.view', 'rooms.edit', 'rooms.delete', 'rooms.status', 'rooms.blocks',
  'reservations.view', 'reservations.create', 'reservations.edit', 'reservations.cancel', 'reservations.reinstate',
  'guests.view', 'guests.documents', 'guests.edit', 'guests.delete', 'guests.companies',
  'loyalty.view', 'loyalty.redeem', 'loyalty.adjust', 'loyalty.manage',
  'frontdesk.view', 'frontdesk.checkin', 'frontdesk.checkout', 'frontdesk.checkout_unpaid',
  'frontdesk.room_move', 'frontdesk.convert',
  'frontdesk.messages',
  'housekeeping.view', 'housekeeping.work', 'housekeeping.tasks', 'housekeeping.inspect', 'housekeeping.stock',
  'housekeeping.inventory', 'housekeeping.supervise', 'housekeeping.manage',
  'maintenance.view', 'maintenance.report', 'maintenance.work', 'maintenance.supervise', 'maintenance.assign',
  'maintenance.manage',
  'billing.view', 'billing.edit', 'billing.charge', 'billing.payment', 'billing.close',
  'billing.void', 'billing.refund', 'billing.discount',
  'billing.fiscal_correct',
  'cashier.shift', 'cashier.reconcile', 'cashier.close_others',
  'payroll.own', 'payroll.view', 'payroll.employees', 'payroll.run', 'payroll.approve', 'payroll.pay', 'payroll.rates',
  'pos.view', 'pos.order', 'pos.discount', 'pos.void', 'pos.menu',
  'rates.view', 'rates.manage',
  'channels.updates', 'channels.view', 'channels.manage',
  'reports.view', 'reports.financial', 'reports.export',
  'night_audit.view', 'night_audit.run', 'night_audit.rollback', 'night_audit.force',
  'notifications.templates', 'notifications.logs', 'notifications.send',
];

/** The power to manage people: never given by a delegate (only owner / system admin). */
export const MANAGER_PERMS: PermissionCode[] = ['users.manage', 'roles.manage'];

/** Only the owner (and whoever he gives them to) has these by default. */
export const OWNER_ONLY_BY_DEFAULT: PermissionCode[] = [
  'roles.manage', 'cashier.close_others', 'night_audit.force',
  'payroll.own', 'payroll.view', 'payroll.employees', 'payroll.run', 'payroll.approve', 'payroll.pay', 'payroll.rates',
];

/** Built-in role defaults (unexpanded), copy of the server's ROLE_DEFAULTS. */
export const ROLE_DEFAULTS: Record<string, PermissionCode[]> = {
  MANAGER: ALL_CODES.filter((c) => !OWNER_ONLY_BY_DEFAULT.includes(c)),
  FRONT_DESK: [
    'rooms.view',
    'reservations.view', 'reservations.create', 'reservations.edit', 'reservations.cancel',
    'guests.view', 'guests.documents', 'guests.edit', 'guests.delete',
    'loyalty.view', 'loyalty.redeem',
    'frontdesk.view', 'frontdesk.checkin', 'frontdesk.checkout', 'frontdesk.room_move', 'frontdesk.messages',
    'billing.view', 'billing.close',
    'maintenance.report',
    'pos.view',
    'rates.view',
    'channels.updates',
  ],
  HOUSEKEEPING: [
    'rooms.view', 'rooms.status',
    'housekeeping.view', 'housekeeping.work', 'housekeeping.tasks', 'housekeeping.inspect',
    'housekeeping.stock',
  ],
  MAINTENANCE: ['rooms.view', 'maintenance.view', 'maintenance.report', 'maintenance.work'],
  ACCOUNTANT: [
    'billing.view', 'billing.edit', 'billing.charge', 'billing.payment', 'billing.close',
    'cashier.shift', 'cashier.reconcile',
    'reports.view', 'reports.financial', 'reports.export',
    'night_audit.view',
    'guests.view', 'reservations.view',
    'payroll.own', 'payroll.view', 'payroll.employees', 'payroll.run', 'payroll.pay',
  ],
  POS_STAFF: ['pos.view', 'pos.order', 'cashier.shift'],
};

export function moduleOf(code: PermissionCode): string {
  return code.split('.', 1)[0];
}

/** codes plus everything they imply (transitively). */
export function expand(codes: Iterable<PermissionCode>, implies: Record<string, string[]> = IMPLIES): Set<PermissionCode> {
  const out = new Set<PermissionCode>();
  const stack = Array.from(codes);
  while (stack.length) {
    const c = stack.pop() as string;
    if (out.has(c)) continue;
    out.add(c);
    for (const sub of implies[c] || []) stack.push(sub);
  }
  return out;
}

/** The fields of the signed-in user that decide permissions. */
export interface PermissionSubject {
  role?: string | null;
  is_superuser?: boolean;
  is_system_admin?: boolean;
  is_active?: boolean;
  assigned_property?: { id: number; name?: string } | number | null;
  permissions?: PermissionCode[] | null;
  modules?: string[] | null;
}

/**
 * The user's effective permissions. Uses the server's list when present;
 * otherwise (old server) the role defaults, fail-closed for unknown roles.
 */
export function permissionsOf(user: PermissionSubject | null | undefined): Set<PermissionCode> {
  if (!user) return new Set();
  if (Array.isArray(user.permissions)) return new Set(user.permissions);
  if (user.is_active === false) return new Set();
  if (user.is_superuser || user.is_system_admin) return new Set(ALL_CODES);
  if (!user.assigned_property) return new Set();
  let codes: Set<PermissionCode>;
  if (user.role === OWNER_ROLE) codes = new Set(ALL_CODES);
  else if (user.role && ROLE_DEFAULTS[user.role]) codes = expand(ROLE_DEFAULTS[user.role]);
  else return new Set();
  if (Array.isArray(user.modules)) {
    const on = new Set(user.modules);
    codes = new Set(Array.from(codes).filter((c) => on.has(moduleOf(c))));
  }
  return codes;
}

export function can(perms: Set<PermissionCode> | null | undefined, code: PermissionCode): boolean {
  return !!perms && perms.has(code);
}

export function canAny(perms: Set<PermissionCode> | null | undefined, ...codes: PermissionCode[]): boolean {
  return !!perms && codes.some((c) => perms.has(c));
}

export function canAll(perms: Set<PermissionCode> | null | undefined, ...codes: PermissionCode[]): boolean {
  return !!perms && codes.every((c) => perms.has(c));
}

/**
 * Is a module switched on for the user's property? (`modules` from /auth/me;
 * an old server without the list: assume on.) Endpoints of one module that write
 * into another refuse when the other is off, e.g. POS "post to room" needs billing.
 */
export function moduleOn(user: Pick<PermissionSubject, 'modules'> | null | undefined, module: string): boolean {
  if (!user || !Array.isArray(user.modules)) return true;
  return user.modules.includes(module);
}
