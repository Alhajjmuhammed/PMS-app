/**
 * Page x role access (Dec 2026 web audit).
 *
 * 1. Which pages each built-in role opens with the built-in defaults (pinned).
 * 2. A page that opens always has the permissions of the API calls it needs to
 *    load (PAGE_NEEDS - the backend rule of each page's main calls, see
 *    backend/api/endpoint_perms.py), for every built-in role and for every
 *    single-permission custom role.
 * 3. Redirect pages need what their target page needs.
 * 4. Button rules (lib/objectRules.ts) mirror the server's checks.
 */
import { ROUTE_PERMISSIONS, isRouteAllowed } from '../routes';
import { ALL_CODES, PermissionCode, ROLE_DEFAULTS, expand, moduleOn, permissionsOf } from '../permissions';
import {
  canCheckInReservation, canCheckOutReservation, canConfirmReservation, canCreateReservation,
  canMarkNoShow, canReinstateReservation, canWorkOnMtRequest,
} from '../objectRules';

const staff = { is_superuser: false };

const ROLES = ['ADMIN', 'MANAGER', 'FRONT_DESK', 'HOUSEKEEPING', 'MAINTENANCE', 'ACCOUNTANT', 'POS_STAFF', 'GUEST'];

function rolePerms(role: string): Set<PermissionCode> {
  return permissionsOf({ role, assigned_property: 1 });
}

function openPages(perms: Set<PermissionCode>): string[] {
  return Object.keys(ROUTE_PERMISSIONS)
    .filter((r) => ROUTE_PERMISSIONS[r].kind !== 'public' && isRouteAllowed(r, staff, perms))
    .sort();
}

const EVERYBODY = ['/dashboard', '/profile', '/settings', '/settings/notifications', '/settings/password'];

// Pages beyond EVERYBODY's, per built-in role with the built-in defaults.
const EXPECTED_EXTRA: Record<string, string[]> = {
  FRONT_DESK: ['/quick-actions', '/checkin', '/checkout', '/reservations', '/reservations/new',
    '/reservations/bookings/[id]', '/reservations/groups', '/reservations/groups/[id]',
    '/reservations/calendar', '/reservations/[id]', '/reservations/[id]/edit', '/rooms', '/rooms/[id]',
    '/rooms/types', '/rooms/types/[id]', '/walk-in', '/rooms/moves', '/guests/loyalty', '/guests', '/guests/new', '/guests/[id]', '/maintenance',
    '/maintenance/new', '/maintenance/[id]', '/pos', '/billing', '/billing/companies', '/billing/[id]', '/billing/[id]/invoice', '/restaurant-charges/[id]/copy', '/billing/fiscal-receipts', '/rates'],
  HOUSEKEEPING: ['/rooms', '/rooms/[id]', '/rooms/types', '/rooms/types/[id]', '/housekeeping',
    '/housekeeping/new', '/housekeeping/[id]'],
  MAINTENANCE: ['/rooms', '/rooms/[id]', '/rooms/types', '/rooms/types/[id]', '/maintenance',
    '/maintenance/new', '/maintenance/[id]'],
  ACCOUNTANT: ['/reservations', '/reservations/calendar', '/reservations/[id]',
    '/reservations/bookings/[id]', '/reservations/groups', '/reservations/groups/[id]', '/guests', '/guests/[id]',
    '/billing', '/billing/new', '/billing/[id]', '/billing/[id]/invoice', '/restaurant-charges/[id]/copy', '/billing/fiscal-receipts', '/billing/payments', '/billing/companies', '/billing/reports', '/cashier', '/reports',
    '/reports/revenue', '/reports/occupancy', '/reports/guests', '/reports/export', '/night-audit',
    '/payroll', '/payroll/runs/[id]', '/payroll/employees', '/payroll/rates', '/payroll/reports', '/payroll/payslips/[id]',
    '/my-payslips', '/my-payslips/[id]'],
  POS_STAFF: ['/pos', '/cashier'],
  GUEST: [],
};

/**
 * Permissions a page's own API calls need to load (all of them). Pages whose calls
 * depend on what the user has (they check before calling) list only the common part.
 */
const PAGE_NEEDS: Record<string, PermissionCode[]> = {
  '/settings/email-templates': ['notifications.templates'],
  // Each part of the page asks only for what the person may see.
  '/settings/guest-emails': [],
  '/restaurant': ['property.settings'],
  '/restaurant-charges': ['billing.view'],
  '/restaurant-charges/[id]/copy': ['billing.view'],
  '/quick-actions': ['frontdesk.view'],                       // frontdesk/dashboard-stats/
  '/checkin': ['reservations.view', 'frontdesk.checkin'],     // -> /reservations?status=CONFIRMED
  '/checkout': ['reservations.view', 'frontdesk.checkout'],   // -> /reservations?status=CHECKED_IN
  '/reservations': ['reservations.view'],
  '/reservations/new': ['reservations.view', 'reservations.create', 'guests.view', 'rooms.view'],
  '/reservations/calendar': ['reservations.view'],
  '/reservations/bookings/[id]': ['reservations.view'],
  '/reservations/groups': ['reservations.view'],
  '/reservations/groups/[id]': ['reservations.view'],
  '/reservations/[id]': ['reservations.view'],
  '/reservations/[id]/edit': ['reservations.view', 'reservations.edit'],
  '/rooms': ['rooms.view'],
  '/rooms/new': ['rooms.view', 'rooms.edit'],                 // floors + room types lists, rooms/create/
  '/rooms/[id]': ['rooms.view'],
  '/walk-in': ['frontdesk.checkin', 'reservations.create'],   // the guest lookup only with guests.view
  '/rooms/moves': ['frontdesk.view'],
  '/guests/loyalty': ['loyalty.view'],
  '/rooms/types': ['rooms.view'],
  '/rooms/types/new': ['rooms.edit'],
  '/rooms/types/[id]': ['rooms.view'],
  '/guests': ['guests.view'],
  '/guests/new': ['guests.view', 'guests.edit'],
  '/guests/[id]': ['guests.view'],
  '/housekeeping': ['housekeeping.view'],
  '/housekeeping/new': ['housekeeping.view', 'housekeeping.tasks'],
  '/housekeeping/[id]': ['housekeeping.view'],
  '/maintenance/new': ['maintenance.report'],
  '/pos': ['pos.view'],
  '/billing': ['billing.view'],
  '/billing/new': ['billing.edit', 'guests.view'],
  '/billing/[id]': ['billing.view'],
  '/billing/[id]/invoice': ['billing.view'],
  '/billing/fiscal-receipts': ['billing.view'],
  '/billing/payments': ['billing.view', 'billing.payment'],
  '/billing/companies': ['billing.view'],                     // billing/company-accounts/
  '/billing/reports': ['reports.financial'],
  '/cashier': ['cashier.shift'],                              // billing/cashier-shifts/
  '/payroll': ['payroll.view'],
  '/payroll/runs/[id]': ['payroll.view'],
  '/payroll/employees': ['payroll.view'],
  '/payroll/rates': ['payroll.view'],
  '/payroll/reports': ['payroll.view'],
  '/payroll/payslips/[id]': ['payroll.view'],
  '/my-payslips': ['payroll.own'],
  '/my-payslips/[id]': ['payroll.own'],
  '/reports': ['reports.view'],
  '/reports/revenue': ['reports.financial'],
  '/reports/occupancy': ['reports.view'],
  '/reports/guests': ['reports.view'],
  '/reports/export': ['reports.view'],
  '/night-audit': ['night_audit.view'],
  '/channels': ['channels.view'],
  '/rates': ['rates.view'],
  '/users': ['users.view'],
  '/roles': ['roles.manage'],
  '/property': ['property.view'],
  '/audit-logs': ['audit.view'],
};

/** Pages that only redirect: source -> target route pattern. */
const REDIRECTS: Record<string, string> = {
  '/checkin': '/reservations',
  '/checkout': '/reservations',
  '/reservations/new': '/reservations',
  '/reservations/[id]': '/reservations',
  '/guests/new': '/guests',
  '/guests/[id]': '/guests',
  '/housekeeping/new': '/housekeeping',
  '/maintenance/new': '/maintenance',
  '/maintenance/[id]': '/maintenance',
};

/** Every built-in role, every single permission (with what it implies) as a custom role. */
function permissionSets(): [string, Set<PermissionCode>][] {
  const out: [string, Set<PermissionCode>][] = ROLES.map((r) => [r, rolePerms(r)]);
  for (const code of ALL_CODES) out.push([`custom(${code})`, expand([code])]);
  out.push(['custom(create reservations only)', expand(['reservations.create'])]);
  out.push(['custom(checkout only)', expand(['frontdesk.checkout'])]);
  out.push(['custom(billing.edit only)', expand(['billing.edit'])]);
  return out;
}

describe('pages per built-in role', () => {
  it('everybody signed in (even without permissions) opens only his own pages', () => {
    expect(openPages(rolePerms('GUEST'))).toEqual([...EVERYBODY].sort());
  });

  for (const role of Object.keys(EXPECTED_EXTRA)) {
    it(`${role} opens exactly the expected pages`, () => {
      expect(openPages(rolePerms(role))).toEqual([...EVERYBODY, ...EXPECTED_EXTRA[role]].sort());
    });
  }

  it('the owner opens every property page; a manager all but Roles & Permissions and the salaries', () => {
    const all = Object.keys(ROUTE_PERMISSIONS)
      .filter((r) => !['public', 'superuser'].includes(ROUTE_PERMISSIONS[r].kind)).sort();
    // A hotel without a restaurant connection has no trace of its pages
    const usual = all.filter((r) => !['/restaurant', '/restaurant-charges'].includes(r));
    expect(openPages(rolePerms('ADMIN'))).toEqual(usual);
    expect(openPages(rolePerms('MANAGER'))).toEqual(usual.filter((r) => r !== '/roles' && !/^\/(payroll|my-payslips)/.test(r)));
    const linked = { ...staff, restaurant_link: true };
    expect(all.filter((r) => isRouteAllowed(r, linked, rolePerms('ADMIN')))).toEqual(all);
  });

  it('restaurant pages: only with a connected restaurant, and the set-up for the system admin', () => {
    const every = new Set(ALL_CODES);
    const linked = { restaurant_link: true };
    expect(isRouteAllowed('/restaurant', staff, every)).toBe(false);
    expect(isRouteAllowed('/restaurant', linked, new Set<PermissionCode>(['property.settings']))).toBe(true);
    expect(isRouteAllowed('/restaurant', linked, new Set<PermissionCode>(['billing.view']))).toBe(false);
    expect(isRouteAllowed('/restaurant-charges', linked, new Set<PermissionCode>(['billing.view']))).toBe(true);
    expect(isRouteAllowed('/restaurant', { is_superuser: true }, every)).toBe(true);
    expect(isRouteAllowed('/restaurant-charges', { is_superuser: true }, every)).toBe(false);
    expect(isRouteAllowed('/plan', linked, every)).toBe(false);
    expect(isRouteAllowed('/plan', { is_superuser: true }, every)).toBe(true);
  });

  it('the Modules page is for the system admin only', () => {
    expect(isRouteAllowed('/modules', staff, new Set(ALL_CODES))).toBe(false);
    expect(isRouteAllowed('/modules', { is_superuser: true }, new Set(ALL_CODES))).toBe(true);
  });

  it('a switched-off module hides its pages (permissions come without it)', () => {
    const owner = permissionsOf({
      role: 'ADMIN', assigned_property: 1,
      modules: ['property', 'users', 'roles', 'audit', 'rooms', 'reservations', 'guests', 'frontdesk'],
    });
    expect(isRouteAllowed('/housekeeping', staff, owner)).toBe(false);
    expect(isRouteAllowed('/billing', staff, owner)).toBe(false);
    expect(isRouteAllowed('/pos', staff, owner)).toBe(false);
    expect(isRouteAllowed('/reservations', staff, owner)).toBe(true);
  });
});

describe('an open page can load its data', () => {
  it('has a PAGE_NEEDS entry for every guarded page except the self-service ones', () => {
    const guarded = Object.keys(ROUTE_PERMISSIONS).filter((r) => ['any', 'all'].includes(ROUTE_PERMISSIONS[r].kind));
    // /maintenance (and its [id] redirect): reporters open it to file a request only
    // (no list call without maintenance.view)
    const reporterPages = ['/maintenance', '/maintenance/[id]'];
    expect(guarded.filter((r) => !(r in PAGE_NEEDS) && !reporterPages.includes(r))).toEqual([]);
  });

  for (const [who, perms] of permissionSets()) {
    it(`${who}: every page that opens has what its calls need`, () => {
      const broken = Object.entries(PAGE_NEEDS)
        .filter(([page]) => isRouteAllowed(page, { ...staff, restaurant_link: true }, perms))
        .filter(([, needs]) => !needs.every((p) => perms.has(p)))
        .map(([page, needs]) => `${page} needs ${needs.filter((p) => !perms.has(p)).join(', ')}`);
      expect(broken).toEqual([]);
    });
  }

  for (const [who, perms] of permissionSets()) {
    it(`${who}: a redirect page opens only when its target opens`, () => {
      const broken = Object.entries(REDIRECTS)
        .filter(([src, dst]) => isRouteAllowed(src, staff, perms) && !isRouteAllowed(dst, staff, perms))
        .map(([src, dst]) => `${src} -> ${dst}`);
      expect(broken).toEqual([]);
    });
  }
});

describe('button rules (server mirrors)', () => {
  const fd = rolePerms('FRONT_DESK');
  const mgr = rolePerms('MANAGER');
  const acc = rolePerms('ACCOUNTANT');

  it('New Reservation: same rule as the /reservations/new page', () => {
    for (const [, perms] of permissionSets()) {
      expect(canCreateReservation(perms)).toBe(isRouteAllowed('/reservations/new', staff, perms));
    }
  });

  it('Confirm: reservations.edit on PENDING / WAITLIST (ConfirmReservationView)', () => {
    expect(canConfirmReservation(fd, 'PENDING')).toBe(true);
    expect(canConfirmReservation(fd, 'WAITLIST')).toBe(true);
    expect(canConfirmReservation(fd, 'CONFIRMED')).toBe(false);
    expect(canConfirmReservation(acc, 'PENDING')).toBe(false);
  });

  it('No-show: reservations.cancel on PENDING / CONFIRMED (NoShowView)', () => {
    expect(canMarkNoShow(fd, 'CONFIRMED')).toBe(true);
    expect(canMarkNoShow(fd, 'CHECKED_IN')).toBe(false);
    expect(canMarkNoShow(acc, 'CONFIRMED')).toBe(false);
  });

  it('Reinstate: reservations.reinstate on NO_SHOW (managers by default, not front desk)', () => {
    expect(canReinstateReservation(mgr, 'NO_SHOW')).toBe(true);
    expect(canReinstateReservation(mgr, 'CANCELLED')).toBe(false);
    expect(canReinstateReservation(fd, 'NO_SHOW')).toBe(false);
  });

  it('Check in: frontdesk.checkin + rooms.view on PENDING / CONFIRMED (CheckInView); check out on CHECKED_IN', () => {
    expect(canCheckInReservation(fd, 'CONFIRMED')).toBe(true);
    expect(canCheckInReservation(fd, 'PENDING')).toBe(true);
    expect(canCheckInReservation(fd, 'CHECKED_IN')).toBe(false);
    expect(canCheckInReservation(expand(['frontdesk.checkin']), 'CONFIRMED')).toBe(false);
    expect(canCheckOutReservation(fd, 'CHECKED_IN')).toBe(true);
    expect(canCheckOutReservation(fd, 'CONFIRMED')).toBe(false);
    expect(canCheckOutReservation(acc, 'CHECKED_IN')).toBe(false);
  });

  it('maintenance work: own / assigned, the pool only to take it, everything with supervise (check_mt_request)', () => {
    const tech = rolePerms('MAINTENANCE');
    const me = 7;
    expect(canWorkOnMtRequest(tech, me, { assigned_to: me, reported_by: 1 })).toBe(true);
    expect(canWorkOnMtRequest(tech, me, { assigned_to: 2, reported_by: me })).toBe(true);
    expect(canWorkOnMtRequest(tech, me, { assigned_to: 2, reported_by: 1 })).toBe(false);
    expect(canWorkOnMtRequest(tech, me, { assigned_to: null, reported_by: 1 }, 'take')).toBe(true);
    expect(canWorkOnMtRequest(tech, me, { assigned_to: null, reported_by: 1 })).toBe(false);
    expect(canWorkOnMtRequest(mgr, me, { assigned_to: 2, reported_by: 1 })).toBe(true);
    expect(canWorkOnMtRequest(fd, me, { assigned_to: me, reported_by: me })).toBe(false);
  });

  it('module switches: POS post-to-room needs billing on', () => {
    expect(moduleOn({ modules: ['pos', 'billing'] }, 'billing')).toBe(true);
    expect(moduleOn({ modules: ['pos'] }, 'billing')).toBe(false);
    expect(moduleOn({}, 'billing')).toBe(true);   // old server: no list
  });

  it('the role defaults copy names only known codes', () => {
    for (const codes of Object.values(ROLE_DEFAULTS)) for (const c of codes) expect(ALL_CODES).toContain(c);
  });
});
