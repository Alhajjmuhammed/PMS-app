import fs from 'fs';
import path from 'path';
import { ROUTE_PERMISSIONS, decideRoute, isRouteAllowed, matchRoute, ruleFor } from '../routes';
import { ALL_CODES } from '../permissions';

const APP_DIR = path.resolve(__dirname, '../../app');

/** Every page.tsx under src/app as a route pattern (/rooms/types/[id]). */
function pageRoutes(dir = APP_DIR, prefix = ''): string[] {
  const out: string[] = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (entry.isDirectory()) {
      // (group) folders do not add a URL segment
      const seg = /^\(.*\)$/.test(entry.name) ? '' : `/${entry.name}`;
      out.push(...pageRoutes(path.join(dir, entry.name), prefix + seg));
    } else if (/^page\.(tsx|ts|jsx|js)$/.test(entry.name)) {
      out.push(prefix || '/');
    }
  }
  return out;
}

const user = { is_superuser: false };
const superuser = { is_superuser: true };

describe('route map', () => {
  const pages = pageRoutes();

  it('finds the pages', () => {
    expect(pages).toContain('/rooms/types/[id]');
    expect(pages).toContain('/billing/payments');
    expect(pages).toContain('/roles');
    expect(pages.length).toBeGreaterThan(40);
  });

  it('has an entry for every page', () => {
    expect(pages.filter((p) => !(p in ROUTE_PERMISSIONS))).toEqual([]);
  });

  it('has no entry without a page', () => {
    expect(Object.keys(ROUTE_PERMISSIONS).filter((p) => !pages.includes(p))).toEqual([]);
  });

  it('only uses known permission codes', () => {
    for (const rule of Object.values(ROUTE_PERMISSIONS)) {
      if (rule.kind === 'any' || rule.kind === 'all') {
        expect(rule.perms.length).toBeGreaterThan(0);
        for (const p of rule.perms) expect(ALL_CODES).toContain(p);
      }
    }
  });

  it('matches dynamic and static segments', () => {
    expect(matchRoute('/rooms/12')).toBe('/rooms/[id]');
    expect(matchRoute('/rooms/types')).toBe('/rooms/types');
    expect(matchRoute('/rooms/new')).toBe('/rooms/new');
    expect(matchRoute('/rooms/types/3')).toBe('/rooms/types/[id]');
    expect(matchRoute('/reservations/5/edit')).toBe('/reservations/[id]/edit');
    expect(matchRoute('/billing/payments?folio_id=3')).toBe('/billing/payments');
    expect(matchRoute('/rooms/')).toBe('/rooms');
    expect(matchRoute('/')).toBe('/');
  });

  it('sub-routes have their own permission (not the parent one)', () => {
    const viewer = new Set(['rooms.view', 'billing.view']);
    expect(isRouteAllowed('/rooms', user, viewer)).toBe(true);
    expect(isRouteAllowed('/rooms/new', user, viewer)).toBe(false);
    expect(isRouteAllowed('/rooms/types/new', user, viewer)).toBe(false);
    expect(isRouteAllowed('/billing/new', user, viewer)).toBe(false);
    expect(isRouteAllowed('/billing/payments', user, viewer)).toBe(false);
    expect(isRouteAllowed('/billing/reports', user, viewer)).toBe(false);
  });
});

describe('decideRoute', () => {
  it('denies unknown routes', () => {
    expect(ruleFor('/no-such-page')).toBeNull();
    expect(decideRoute('/no-such-page', user, new Set(ALL_CODES))).toBe('deny');
    expect(decideRoute('/rooms/1/2/3', user, new Set(ALL_CODES))).toBe('deny');
  });

  it('sends signed-out people to login, except on public pages', () => {
    expect(decideRoute('/rooms', null, new Set())).toBe('login');
    expect(decideRoute('/login', null, new Set())).toBe('allow');
    expect(decideRoute('/forgot-password', null, new Set())).toBe('allow');
  });

  it('decides from permissions', () => {
    expect(decideRoute('/maintenance', user, new Set(['maintenance.report']))).toBe('allow');
    expect(decideRoute('/maintenance/new', user, new Set(['maintenance.report']))).toBe('allow');
    expect(decideRoute('/maintenance', user, new Set(['rooms.view']))).toBe('deny');
    expect(decideRoute('/dashboard', user, new Set())).toBe('allow');
    expect(decideRoute('/roles', user, new Set(['users.manage']))).toBe('deny');
    expect(decideRoute('/roles', user, new Set(['roles.manage']))).toBe('allow');
    expect(decideRoute('/night-audit', user, new Set(['night_audit.view']))).toBe('allow');
  });

  it('system admin pages are for the system admin only', () => {
    expect(decideRoute('/modules', user, new Set(ALL_CODES))).toBe('deny');
    expect(decideRoute('/modules', superuser, new Set(ALL_CODES), true)).toBe('allow');
  });

  it('asks a system admin to choose a property on hotel pages', () => {
    const all = new Set(ALL_CODES);
    expect(decideRoute('/rooms', superuser, all, false)).toBe('pick-property');
    expect(decideRoute('/modules', superuser, all, false)).toBe('pick-property');
    expect(decideRoute('/rooms', superuser, all, true)).toBe('allow');
    expect(decideRoute('/property', superuser, all, false)).toBe('allow');
    expect(decideRoute('/users', superuser, all, false)).toBe('allow');
    expect(decideRoute('/dashboard', superuser, all, false)).toBe('allow');
    expect(decideRoute('/rooms', user, all, false)).toBe('allow');
  });
});
