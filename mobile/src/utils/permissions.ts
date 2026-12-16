/**
 * Permissions for the mobile app.
 *
 * The server sends the signed-in user's permission codes (`permissions`, implied
 * codes included) with login, MFA verify and /auth/me. The app decides what to
 * show ONLY from those codes - never from the role name.
 *
 * Fallback for an old server that does not send `permissions`: the built-in role
 * defaults below (a copy of backend/api/permission_registry.py ROLE_DEFAULTS /
 * IMPLIES - keep them in step; src/utils/__tests__/permissionRegistry.test.ts
 * compares them with that file).
 */

export type UserRole =
  | 'ADMIN'
  | 'MANAGER'
  | 'FRONT_DESK'
  | 'HOUSEKEEPING'
  | 'MAINTENANCE'
  | 'ACCOUNTANT'
  | 'POS_STAFF'
  | 'GUEST';

/** The parts of the signed-in user the permission helpers read. */
export interface PermUser {
  role?: string | null;
  is_active?: boolean;
  is_superuser?: boolean;
  is_system_admin?: boolean;
  is_property_admin?: boolean;
  permissions?: string[] | null;
  modules?: string[] | null;
  /** System admin: the property chosen (X-Property-Id), from /auth/me. */
  acting_property?: { id: number; name?: string } | null;
}

/** Every permission code of the server catalogue (backend/api/permission_registry.py). */
export const ALL_PERMISSIONS: readonly string[] = [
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

/** code -> codes it includes (transitive). Copy of the server's IMPLIES. */
export const IMPLIES: Record<string, readonly string[]> = {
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
  'housekeeping.manage': ['housekeeping.tasks', 'housekeeping.inspect', 'housekeeping.inventory',
    'housekeeping.supervise'],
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

/** Only the owner (ADMIN) has these by default (server OWNER_ONLY_BY_DEFAULT). */
export const OWNER_ONLY_BY_DEFAULT: readonly string[] = [
  'roles.manage', 'cashier.close_others', 'night_audit.force',
  'payroll.own', 'payroll.view', 'payroll.employees', 'payroll.run', 'payroll.approve', 'payroll.pay', 'payroll.rates',
];

/** Built-in role defaults (server ROLE_DEFAULTS). ADMIN: everything; GUEST: nothing. */
export const ROLE_DEFAULTS: Record<string, readonly string[]> = {
  MANAGER: ALL_PERMISSIONS.filter((c) => !OWNER_ONLY_BY_DEFAULT.includes(c)),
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
  MAINTENANCE: [
    'rooms.view',
    'maintenance.view', 'maintenance.report', 'maintenance.work',
  ],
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

/** The codes plus every code they imply. */
export function expandPermissions(codes: Iterable<string>): Set<string> {
  const out = new Set<string>();
  const stack = Array.from(codes);
  while (stack.length) {
    const code = stack.pop() as string;
    if (out.has(code)) continue;
    out.add(code);
    for (const implied of IMPLIES[code] || []) stack.push(implied);
  }
  return out;
}

const EMPTY: ReadonlySet<string> = new Set();
const cache = new WeakMap<object, ReadonlySet<string>>();

/**
 * What the user may do. From the server's `permissions` list when present,
 * otherwise from the role defaults (old server). Fails closed: no user, an
 * inactive user, GUEST or an unknown role have no permissions.
 */
export function effectivePermissions(user: PermUser | null | undefined): ReadonlySet<string> {
  if (!user) return EMPTY;
  const hit = cache.get(user);
  if (hit) return hit;
  let result: ReadonlySet<string>;
  if (user.is_active === false) {
    result = EMPTY;
  } else if (Array.isArray(user.permissions)) {
    result = expandPermissions(user.permissions);
  } else if (user.is_superuser || user.is_system_admin) {
    result = new Set(ALL_PERMISSIONS);
  } else {
    const base = user.role === 'ADMIN' ? ALL_PERMISSIONS : ROLE_DEFAULTS[user.role || ''] || [];
    result = withoutDisabledModules(expandPermissions(base), user.modules);
  }
  cache.set(user, result);
  return result;
}

/** The module of a code ('billing.view' -> 'billing'). */
export const moduleOf = (code: string): string => code.split('.')[0];

/** Drop the codes of modules not in `modules` (the property's switched-on modules), if given. */
function withoutDisabledModules(codes: Set<string>, modules: string[] | null | undefined): Set<string> {
  if (!Array.isArray(modules)) return codes;
  const on = new Set(modules);
  return new Set(Array.from(codes).filter((c) => on.has(moduleOf(c))));
}

/** Whether the user has the permission `code`. */
export function can(user: PermUser | null | undefined, code: string): boolean {
  return effectivePermissions(user).has(code);
}

/** Whether the user has at least one of the codes. */
export function canAny(user: PermUser | null | undefined, codes: readonly string[]): boolean {
  const perms = effectivePermissions(user);
  return codes.some((c) => perms.has(c));
}

/** Whether the user has all of the codes. */
export function canAll(user: PermUser | null | undefined, codes: readonly string[]): boolean {
  const perms = effectivePermissions(user);
  return codes.every((c) => perms.has(c));
}

/** Platform admin (superuser): may pick the property he works on. */
export function isSystemAdmin(user: PermUser | null | undefined): boolean {
  return !!user && (user.is_system_admin === true || user.is_superuser === true);
}

// ── screens ─────────────────────────────────────────────────────────────────

/** Any signed-in user. */
export const AUTH = 'AUTH';

/** A screen rule needing every one of the codes (a form that needs several lookups). */
export interface AllOf {
  all: readonly string[];
}

/**
 * Screen (route name) -> what it needs: AUTH, one code, a list (any of them) or
 * {all: [...]} (every one of them). A screen that is not listed here is denied
 * (default deny).
 */
export const SCREEN_PERMS: Record<string, PermRule> = {
  // tabs
  Dashboard: AUTH,
  Properties: 'property.view',
  Reservations: 'reservations.view',
  Guests: 'guests.view',
  FrontDesk: 'frontdesk.view',
  Rooms: 'rooms.view',
  Housekeeping: 'housekeeping.view',
  Maintenance: ['maintenance.view', 'maintenance.report'],
  Billing: 'billing.view',
  POS: 'pos.view',
  Reports: 'reports.view',
  Payslips: 'payroll.own',
  Notifications: AUTH,
  Profile: AUTH,
  // properties
  PropertyList: 'property.view',
  PropertyDetail: 'property.view',
  // reservations
  ReservationList: 'reservations.view',
  ReservationDetail: 'reservations.view',
  ReservationEdit: 'reservations.edit',
  // picks a guest and a room type: needs those lists too (web: /reservations/new)
  CreateReservation: { all: ['reservations.create', 'guests.view', 'rooms.view'] },
  // guests
  GuestList: 'guests.view',
  GuestDetail: 'guests.view',
  GuestEdit: 'guests.edit',
  CreateGuest: 'guests.edit',
  // front desk
  Arrivals: 'frontdesk.view',
  Departures: 'frontdesk.view',
  InHouse: 'frontdesk.view',
  // loads the booking and the free rooms (/rooms/available/: rooms.view), like the web app
  CheckIn: { all: ['frontdesk.checkin', 'reservations.view', 'rooms.view'] },
  // loads the booking first
  CheckOut: { all: ['frontdesk.checkout', 'reservations.view'] },
  // rooms
  RoomList: 'rooms.view',
  RoomDetail: 'rooms.view',
  // housekeeping
  HousekeepingList: 'housekeeping.view',
  HousekeepingTask: 'housekeeping.view',
  RoomStatus: 'housekeeping.view',
  MyTasks: 'housekeeping.work',
  // maintenance
  MaintenanceList: 'maintenance.view',
  MaintenanceRequest: 'maintenance.view',
  CreateMaintenance: 'maintenance.report',
  // billing
  InvoiceList: 'billing.view',
  InvoiceDetail: 'billing.view',
  FolioDetail: 'billing.view',
  PaymentScreen: 'billing.payment',
  // POS
  OrderHistory: 'pos.view',
  OrderDetailScreen: 'pos.view',
  POSScreen: 'pos.order',
  // own payslips
  PayslipList: 'payroll.own',
  PayslipDetail: 'payroll.own',
  // notifications
  NotificationList: AUTH,
  NotificationDetail: AUTH,
  NotificationPreferences: AUTH,
};

/** A screen / action rule: AUTH, one code, any of a list, or {all: [...]}. */
export type PermRule = string | readonly string[] | AllOf;

/** Whether the user meets a rule (see SCREEN_PERMS). */
export function meetsRule(user: PermUser | null | undefined, rule: PermRule | undefined): boolean {
  if (!user || rule === undefined) return false;
  if (rule === AUTH) return true;
  if (typeof rule === 'string') return can(user, rule);
  if (isAllOf(rule)) return canAll(user, rule.all);
  return canAny(user, rule);
}

/** Whether the user may open the screen. Unknown screens are denied. */
export function canAccessScreen(user: PermUser | null | undefined, screenName: string): boolean {
  return meetsRule(user, SCREEN_PERMS[screenName]);
}

/**
 * Buttons that call the server on a screen (not the ones that open another screen:
 * those ask canAccessScreen(target)). Each rule is the permission of the endpoint the
 * button calls (backend api/endpoint_perms.py / required_perms); record-level rules
 * (own housekeeping task / maintenance request) are the functions further down.
 * src/utils/appCalls.json lists every call with its screen and action; the backend
 * replays it per role (backend/tests/test_mobile_app_calls.py).
 */
export const ACTION_PERMS: Record<string, PermRule> = {
  // Dashboard figures / lists (each only with its endpoint's permission)
  'dashboard.reportFigures': 'reports.view',
  'dashboard.frontDeskFigures': 'frontdesk.view',
  'dashboard.myTasks': 'housekeeping.work',
  'dashboard.myRequests': 'maintenance.work',
  // ReservationDetail
  'reservation.confirm': 'reservations.edit',
  'reservation.cancel': 'reservations.cancel',
  'reservation.bills': 'billing.view',
  // GuestDetail
  'guest.delete': 'guests.delete',
  // RoomDetail: clean / dirty / out of order
  'room.setStatus': 'rooms.status',
  // MaintenanceRequest
  'maintenance.claim': 'maintenance.work',
  'maintenance.assign': 'maintenance.assign',
  // InvoiceDetail
  'folio.close': 'billing.close',
  // OrderDetail
  'posOrder.close': 'pos.order',
  // Reports: the revenue report (and the revenue figures of the daily report)
  'reports.revenue': 'reports.financial',
};

/** Whether the user may use the action (ACTION_PERMS). Unknown actions are denied. */
export function canDo(user: PermUser | null | undefined, action: string): boolean {
  return meetsRule(user, ACTION_PERMS[action]);
}

export function isAllOf(rule: unknown): rule is AllOf {
  return !!rule && typeof rule === 'object' && !Array.isArray(rule) && Array.isArray((rule as AllOf).all);
}

/** The permission codes a screen rule names (for checks / docs). */
export function ruleCodes(rule: PermRule): readonly string[] {
  if (typeof rule === 'string') return rule === AUTH ? [] : [rule];
  return isAllOf(rule) ? rule.all : rule;
}

/**
 * Screens a system admin may open without choosing a property first. Every
 * other screen shows hotel data, which the server answers only for the property
 * sent in X-Property-Id (like the web app's route rule `property: false`).
 */
export const NO_PROPERTY_SCREENS: ReadonlySet<string> = new Set([
  'Dashboard', 'Properties', 'PropertyList', 'PropertyDetail',
  'Notifications', 'NotificationList', 'NotificationDetail', 'NotificationPreferences', 'Profile',
]);

/** A system admin without a chosen property must pick one before this screen. */
export function needsPropertyChoice(user: PermUser | null | undefined, screenName: string): boolean {
  return isSystemAdmin(user) && !user?.acting_property && !NO_PROPERTY_SCREENS.has(screenName);
}

/** Bottom tabs in display order. */
export const TAB_ORDER = [
  'Dashboard', 'Properties', 'Reservations', 'Guests', 'FrontDesk', 'Rooms', 'Housekeeping',
  'Maintenance', 'Billing', 'POS', 'Reports', 'Payslips', 'Notifications', 'Profile',
] as const;

export type TabName = (typeof TAB_ORDER)[number];

/** The tabs the user may see. */
export function visibleTabs(user: PermUser | null | undefined): TabName[] {
  return TAB_ORDER.filter((tab) => canAccessScreen(user, tab));
}

/** First screen of the Maintenance tab: the list, or the report form for report-only users. */
export function maintenanceStartScreen(user: PermUser | null | undefined): 'MaintenanceList' | 'CreateMaintenance' {
  return can(user, 'maintenance.view') ? 'MaintenanceList' : 'CreateMaintenance';
}

// ── record-level rules (backend/api/object_perms.py) ────────────────────────

const userId = (value: any): number | null => {
  if (value === null || value === undefined || value === '') return null;
  if (typeof value === 'object') return value.id ?? null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
};

const isMe = (user: { id?: number }, value: any): boolean => {
  const id = userId(value);
  return id !== null && user.id !== undefined && id === user.id;
};

/** A task is "own" when it is assigned to the user or the user created it. */
const isOwnHousekeepingTask = (user: { id?: number }, task: any): boolean =>
  isMe(user, task?.assigned_to) || isMe(user, task?.created_by);

/**
 * Housekeeping start / complete (housekeeping.work): with housekeeping.supervise on
 * any task; without it only on own tasks (assigned to or created by the user).
 * An unassigned task may be started (the server then assigns it to the user).
 */
export function canWorkOnHousekeepingTask(
  user: (PermUser & { id?: number }) | null | undefined,
  task: any,
  action: 'start' | 'complete',
): boolean {
  if (!user || !task) return false;
  if (!can(user, 'housekeeping.work')) return false;
  if (can(user, 'housekeeping.supervise')) return true;
  if (isOwnHousekeepingTask(user, task)) return true;
  return action === 'start' && userId(task.assigned_to) === null;
}

/** Change / delete a housekeeping task: housekeeping.tasks, and supervise for other people's tasks. */
export function canEditHousekeepingTask(
  user: (PermUser & { id?: number }) | null | undefined,
  task: any,
): boolean {
  if (!user || !task) return false;
  if (!can(user, 'housekeeping.tasks')) return false;
  return can(user, 'housekeeping.supervise') || isOwnHousekeepingTask(user, task);
}

/**
 * Maintenance work (maintenance.work): with maintenance.supervise on any request;
 * without it only on requests the user reported or is assigned to. Starting also
 * works on an unassigned request (the server then assigns it to the user).
 * 'work' covers complete, on hold, resume, work logs and editing the request.
 */
export function canWorkOnMaintenanceRequest(
  user: (PermUser & { id?: number }) | null | undefined,
  request: any,
  action: 'start' | 'work' = 'work',
): boolean {
  if (!user || !request) return false;
  if (!can(user, 'maintenance.work')) return false;
  if (can(user, 'maintenance.supervise')) return true;
  if (isMe(user, request.assigned_to) || isMe(user, request.reported_by)) return true;
  return action === 'start' && userId(request.assigned_to) === null;
}
