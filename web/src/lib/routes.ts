/**
 * Route -> permission map (Dec 2026). EVERY page under src/app has an entry
 * (checked by src/lib/__tests__/routes.test.ts); a path that matches no entry is
 * denied. The guard (components/RouteGuard.tsx) renders a page only when the
 * signed-in user is loaded and allowed, so a page never calls the API first.
 *
 * Rules:
 *   public      - no sign-in needed (login, password reset)
 *   auth        - any signed-in user
 *   any: [...]  - signed in and at least one of these permissions
 *   all: [...]  - signed in and every one of these permissions (pages that need
 *                 several lookups, e.g. a new reservation: guests + rooms)
 *   superuser   - system admin only
 * restaurant: true - only for hotels connected with a restaurant (restaurant_link of
 *   /auth/me); nobody else has the page. 'setup': the system admin has it before that too.
 * property: false - a system admin may open the page without choosing a
 *   property first (every other page needs one: the server answers hotel
 *   data only for the property sent in X-Property-Id).
 */
import { PermissionCode } from './permissions';

export type RouteRule =
  | { kind: 'public' }
  | { kind: 'auth'; property?: boolean }
  | { kind: 'any'; perms: PermissionCode[]; property?: boolean; restaurant?: boolean | 'setup' }
  | { kind: 'all'; perms: PermissionCode[]; property?: boolean }
  | { kind: 'superuser'; property?: boolean };

const PUBLIC: RouteRule = { kind: 'public' };
const auth = (): RouteRule => ({ kind: 'auth', property: false });
const any = (...perms: PermissionCode[]): RouteRule => ({ kind: 'any', perms });
const all = (...perms: PermissionCode[]): RouteRule => ({ kind: 'all', perms });
const anyNoProperty = (...perms: PermissionCode[]): RouteRule => ({ kind: 'any', perms, property: false });

/** Route pattern (Next.js app router style, `[id]` = one segment) -> rule. */
export const ROUTE_PERMISSIONS: Record<string, RouteRule> = {
  '/': PUBLIC,
  '/login': PUBLIC,
  '/login/mfa': PUBLIC,
  '/forgot-password': PUBLIC,

  '/dashboard': auth(),
  '/profile': auth(),
  '/settings': auth(),
  '/settings/password': auth(),
  '/settings/notifications': auth(),
  '/settings/email-templates': any('notifications.templates'),
  '/settings/guest-emails': any('property.settings', 'notifications.logs', 'notifications.templates'),

  '/quick-actions': any('frontdesk.view'),
  // Redirects to /reservations?status=CONFIRMED: needs that page too.
  '/checkin': all('frontdesk.checkin', 'reservations.view'),
  // Redirects to /reservations?status=CHECKED_IN: needs that page too.
  '/checkout': all('frontdesk.checkout', 'reservations.view'),

  // A booking, the room and the bill in one go: needs both.
  '/walk-in': all('frontdesk.checkin', 'reservations.create'),
  '/reservations': any('reservations.view'),
  // The form picks a guest and a room type: needs those lists as well.
  '/reservations/new': all('reservations.create', 'guests.view', 'rooms.view'),
  '/reservations/calendar': any('reservations.view'),
  '/reservations/bookings/[id]': any('reservations.view'),
  '/reservations/groups': any('reservations.view'),
  '/reservations/groups/[id]': any('reservations.view'),
  '/reservations/[id]': any('reservations.view'),
  '/reservations/[id]/edit': any('reservations.edit'),

  '/rooms': any('rooms.view'),
  '/rooms/new': any('rooms.edit'),
  '/rooms/[id]': any('rooms.view'),
  '/rooms/moves': any('frontdesk.view'),
  '/rooms/types': any('rooms.view'),
  '/rooms/types/new': any('rooms.edit'),
  '/rooms/types/[id]': any('rooms.view'),

  '/guests': any('guests.view'),
  '/guests/new': any('guests.edit'),
  '/guests/loyalty': any('loyalty.view'),
  '/guests/[id]': any('guests.view'),

  '/housekeeping': any('housekeeping.view'),
  '/housekeeping/new': any('housekeeping.tasks'),
  '/housekeeping/[id]': any('housekeeping.view'),

  // Reporters (e.g. front desk) open the page to file a request only.
  '/maintenance': any('maintenance.view', 'maintenance.report'),
  '/maintenance/new': any('maintenance.report'),
  // Redirects to /maintenance: same rule as that page.
  '/maintenance/[id]': any('maintenance.view', 'maintenance.report'),

  '/pos': any('pos.view'),

  '/billing': any('billing.view'),
  // A folio is opened for a guest picked from the guest list.
  '/billing/new': all('billing.edit', 'guests.view'),
  '/billing/[id]': any('billing.view'),
  '/billing/[id]/invoice': any('billing.view'),
  '/billing/fiscal-receipts': any('billing.view'),
  '/billing/payments': any('billing.payment'),
  '/billing/companies': any('billing.view'),
  '/cashier': any('cashier.shift'),
  '/billing/reports': any('reports.financial'),

  '/payroll': any('payroll.view'),
  '/payroll/runs/[id]': any('payroll.view'),
  '/payroll/employees': any('payroll.view'),
  '/payroll/rates': any('payroll.view'),
  '/payroll/reports': any('payroll.view'),
  '/payroll/payslips/[id]': any('payroll.view'),
  '/my-payslips': any('payroll.own'),
  '/my-payslips/[id]': any('payroll.own'),

  '/reports': any('reports.view'),
  '/reports/revenue': any('reports.financial'),
  '/reports/occupancy': any('reports.view'),
  '/reports/guests': any('reports.view'),
  '/reports/export': any('reports.export'),
  '/night-audit': any('night_audit.view'),

  '/channels': any('channels.view'),
  '/rates': any('rates.view'),

  '/users': anyNoProperty('users.view'),
  '/roles': any('roles.manage'),
  '/modules': { kind: 'superuser' },
  '/plan': { kind: 'superuser' },
  '/restaurant': { kind: 'any', perms: ['property.settings'], restaurant: 'setup' },
  '/restaurant-charges/[id]/copy': any('billing.view'),   // of a line on a bill: also after the restaurant was disconnected
  '/restaurant-charges': { kind: 'any', perms: ['billing.view'], restaurant: true },
  '/property': anyNoProperty('property.view'),
  '/audit-logs': anyNoProperty('audit.view'),
};

function splitPath(path: string): string[] {
  return path.split('?')[0].split('#')[0].split('/').filter(Boolean);
}

/** The pattern of ROUTE_PERMISSIONS matching a pathname, or null (unknown route). */
export function matchRoute(pathname: string): string | null {
  const parts = splitPath(pathname);
  let best: string | null = null;
  let bestDynamic = Infinity;
  for (const pattern of Object.keys(ROUTE_PERMISSIONS)) {
    const pp = splitPath(pattern);
    if (pp.length !== parts.length) continue;
    let dynamic = 0;
    let ok = true;
    for (let i = 0; i < pp.length; i++) {
      if (/^\[.+\]$/.test(pp[i])) dynamic += 1;
      else if (pp[i] !== parts[i]) { ok = false; break; }
    }
    // A static segment wins over [id] (e.g. /rooms/types vs /rooms/[id]).
    if (ok && dynamic < bestDynamic) {
      best = pattern;
      bestDynamic = dynamic;
    }
  }
  return best;
}

export function ruleFor(pathname: string): RouteRule | null {
  const pattern = matchRoute(pathname);
  return pattern ? ROUTE_PERMISSIONS[pattern] : null;
}

export interface RouteUser {
  is_superuser?: boolean;
  is_system_admin?: boolean;
  restaurant_link?: boolean;
}

export type RouteDecision = 'allow' | 'login' | 'deny' | 'pick-property';

/**
 * What to do with a pathname for this user (null = not signed in).
 * hasProperty: a system admin has chosen a property (others: ignored).
 */
export function decideRoute(
  pathname: string,
  user: RouteUser | null,
  perms: Set<PermissionCode>,
  hasProperty = true,
): RouteDecision {
  const rule = ruleFor(pathname);
  if (rule && rule.kind === 'public') return 'allow';
  if (!user) return 'login';
  if (!rule) return 'deny';
  const superuser = !!(user.is_superuser || user.is_system_admin);
  let allowed: boolean;
  if (rule.kind === 'auth') allowed = true;
  else if (rule.kind === 'superuser') allowed = superuser;
  else if (rule.kind === 'all') allowed = rule.perms.every((p) => perms.has(p));
  else allowed = rule.perms.some((p) => perms.has(p));
  if (rule.kind === 'any' && rule.restaurant && !user.restaurant_link && !(rule.restaurant === 'setup' && superuser)) allowed = false;
  if (!allowed) return 'deny';
  const needsProperty = rule.property !== false;
  if (superuser && needsProperty && !hasProperty) return 'pick-property';
  return 'allow';
}

export function isRouteAllowed(pathname: string, user: RouteUser | null, perms: Set<PermissionCode>): boolean {
  return decideRoute(pathname, user, perms, true) === 'allow';
}
