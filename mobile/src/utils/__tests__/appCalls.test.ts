/**
 * The app's call inventory (src/utils/appCalls.json) against the app's own rules.
 *
 * For every server call the app makes, the file says from which screen / button it
 * comes, what the app requires first (gate) and what the server requires (server).
 * The backend replays the file per role (backend/tests/test_mobile_app_calls.py);
 * this test makes sure the file tells the truth about the app:
 *   - each gate is exactly what the screen guard + button rule + record rule do;
 *   - the app never makes a call the server refuses (gate => server);
 *   - the app does not hide what the server allows, unless written down (gate_extra);
 *   - every API call in the source is in the file, every ACTION_PERMS rule is used,
 *     and buttons that open another screen ask for that screen's permission.
 * All checked for every built-in role, custom combinations, module switches and
 * hundreds of random permission sets.
 */
import * as fs from 'fs';
import * as path from 'path';
import {
  ACTION_PERMS,
  ALL_PERMISSIONS,
  ROLE_DEFAULTS,
  SCREEN_PERMS,
  TAB_ORDER,
  canAccessScreen,
  canDo,
  canEditHousekeepingTask,
  canWorkOnHousekeepingTask,
  canWorkOnMaintenanceRequest,
  expandPermissions,
  meetsRule,
  ruleCodes,
  visibleTabs,
  type PermRule,
} from '../permissions';

type Rule = string | { any: Rule[] } | { all: Rule[] };
interface Call {
  id: string;
  screen: string;
  action?: string;
  method: string;
  path: string;
  gate: Rule;
  server: Rule;
  ok: number[];
  primary?: boolean;
  gate_extra?: string;
  record?: { kind: 'hk' | 'mt'; action: string; assigned: 'me' | 'other' | 'none'; created?: string; reported?: string };
}

const SRC = path.join(__dirname, '..', '..');
const CALLS: Call[] = JSON.parse(fs.readFileSync(path.join(SRC, 'utils', 'appCalls.json'), 'utf8')).calls;

const holds = (rule: Rule, perms: Set<string>): boolean => {
  if (rule === 'AUTH') return true;
  if (typeof rule === 'string') return perms.has(rule);
  if ('any' in rule) return rule.any.some((r) => holds(r, perms));
  return rule.all.every((r) => holds(r, perms));
};

// ── permission sets to try ───────────────────────────────────────────────────
const ME = 1;
const OTHER = 2;
const SWITCHABLE = Array.from(new Set(ALL_PERMISSIONS.map((c) => c.split('.')[0])))
  .filter((m) => !['property', 'users', 'roles', 'audit'].includes(m));

function seeded(seed: number) {
  let s = seed;
  return () => {
    s = (s * 1103515245 + 12345) % 2147483648;
    return s / 2147483648;
  };
}

const PERM_SETS: { name: string; codes: string[] }[] = (() => {
  const out: { name: string; codes: string[] }[] = [
    { name: 'nothing', codes: [] },
    { name: 'ADMIN', codes: [...ALL_PERMISSIONS] },
    ...Object.entries(ROLE_DEFAULTS).map(([name, codes]) => ({ name, codes: [...codes] })),
    { name: 'custom check-in only', codes: ['frontdesk.checkin'] },
    { name: 'custom desk light', codes: ['frontdesk.view', 'maintenance.report'] },
    { name: 'custom hk supervisor', codes: ['housekeeping.supervise', 'housekeeping.work', 'rooms.view'] },
    { name: 'custom hk planner', codes: ['housekeeping.tasks'] },
    { name: 'custom auditor', codes: ['reports.view', 'billing.view', 'reservations.view'] },
    { name: 'custom tech lead', codes: ['maintenance.assign'] },
    { name: 'custom cashier', codes: ['billing.payment', 'cashier.shift', 'pos.order'] },
    { name: 'custom booker', codes: ['reservations.create'] },
  ];
  // the owner / manager of a property with each module switched off
  for (const m of SWITCHABLE) {
    out.push({ name: `ADMIN without ${m}`, codes: ALL_PERMISSIONS.filter((c) => !c.startsWith(`${m}.`)) });
    out.push({ name: `MANAGER without ${m}`, codes: ROLE_DEFAULTS.MANAGER.filter((c) => !c.startsWith(`${m}.`)) });
  }
  for (const code of ALL_PERMISSIONS) out.push({ name: `only ${code}`, codes: [code] });
  const rnd = seeded(42);
  for (let i = 0; i < 400; i++) {
    const size = 1 + Math.floor(rnd() * 12);
    const codes = Array.from({ length: size }, () => ALL_PERMISSIONS[Math.floor(rnd() * ALL_PERMISSIONS.length)]);
    out.push({ name: `random #${i} ${codes.join(',')}`, codes });
  }
  return out;
})();

/** The user as the app gets it from the server (/auth/me: implied codes included). */
const userWith = (codes: string[]) => ({
  id: ME, role: 'FRONT_DESK', is_active: true, permissions: Array.from(expandPermissions(codes)),
});

const who = (w: string | undefined) => (w === 'me' ? ME : w === 'other' ? OTHER : null);

/** What the app itself decides before making the call (guard + button + record rule). */
function appMakesCall(call: Call, user: ReturnType<typeof userWith>): boolean {
  if (!canAccessScreen(user, call.screen)) return false;
  if (call.action && !canDo(user, call.action)) return false;
  const r = call.record;
  if (r?.kind === 'hk') {
    const task = { assigned_to: who(r.assigned), created_by: who(r.created) };
    if (r.action === 'start') return canWorkOnHousekeepingTask(user, task, 'start');
    if (r.action === 'complete') return canWorkOnHousekeepingTask(user, task, 'complete');
    // completion notes: shown with "complete" and only when the task may be edited
    return canWorkOnHousekeepingTask(user, task, 'complete') && canEditHousekeepingTask(user, task);
  }
  if (r?.kind === 'mt') {
    const req = { assigned_to: who(r.assigned), reported_by: who(r.reported) };
    return canWorkOnMaintenanceRequest(user, req, r.action === 'start' ? 'start' : 'work');
  }
  return true;
}

describe('appCalls.json gates are the app\'s rules', () => {
  it('lists the calls', () => {
    expect(CALLS.length).toBeGreaterThan(60);
    expect(new Set(CALLS.map((c) => c.id)).size).toBe(CALLS.length);
  });

  it('names real screens and actions', () => {
    for (const c of CALLS) {
      expect([c.id, SCREEN_PERMS[c.screen] !== undefined]).toEqual([c.id, true]);
      if (c.action) expect([c.id, ACTION_PERMS[c.action] !== undefined]).toEqual([c.id, true]);
    }
  });

  it('each gate = screen guard + button rule + record rule, for every permission set', () => {
    const wrong: string[] = [];
    for (const set of PERM_SETS) {
      const user = userWith(set.codes);
      const perms = new Set(user.permissions);
      for (const c of CALLS) {
        if (holds(c.gate, perms) !== appMakesCall(c, user)) wrong.push(`${c.id} / ${set.name}`);
      }
    }
    expect(wrong.slice(0, 20)).toEqual([]);
  });

  it('the app never makes a call the server refuses (gate => server)', () => {
    const wrong: string[] = [];
    for (const set of PERM_SETS) {
      const perms = new Set(userWith(set.codes).permissions);
      for (const c of CALLS) {
        if (holds(c.gate, perms) && !holds(c.server, perms)) wrong.push(`${c.id} / ${set.name}`);
      }
    }
    expect(wrong.slice(0, 20)).toEqual([]);
  });

  it('the app hides no screen / button the server allows, unless the reason is written down', () => {
    const wrong: string[] = [];
    for (const set of PERM_SETS) {
      const perms = new Set(userWith(set.codes).permissions);
      for (const c of CALLS.filter((x) => x.primary && !x.gate_extra)) {
        if (holds(c.server, perms) && !holds(c.gate, perms)) wrong.push(`${c.id} / ${set.name}`);
      }
    }
    expect(wrong.slice(0, 20)).toEqual([]);
  });

  it('every screen has a primary call (its load or its send)', () => {
    // tabs that hold a stack are covered by their first screen
    const stackTabs = TAB_ORDER.filter((t) => !['Dashboard', 'Reports', 'Profile'].includes(t)) as string[];
    const screens = new Set(CALLS.filter((c) => c.primary).map((c) => c.screen));
    const without = Object.keys(SCREEN_PERMS).filter((s) => !stackTabs.includes(s) && !screens.has(s));
    expect(without.sort()).toEqual([]);
  });
});

// ── the file lists every call in the source ──────────────────────────────────

/** "<export>.<path.to.fn>" -> "<METHOD> <path>" from services/api.ts and services/apiServices.ts */
function apiDefinitions(file: string): Map<string, string> {
  const text = fs.readFileSync(path.join(SRC, 'services', file), 'utf8');
  const defs = new Map<string, string>();
  const stack: { name: string; indent: number }[] = [];
  const lines = text.split('\n');
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const indent = line.length - line.trimStart().length;
    while (stack.length && indent <= stack[stack.length - 1].indent && /^\s*}/.test(line)) stack.pop();
    const top = line.match(/^export const (\w+) = \{/);
    if (top) { stack.length = 0; stack.push({ name: top[1], indent: 0 }); continue; }
    const nested = line.match(/^(\s+)(\w+): \{\s*$/);
    if (nested && stack.length) { stack.push({ name: nested[2], indent: nested[1].length }); continue; }
    const fn = line.match(/^\s+(\w+): \(/);
    if (fn && stack.length) {
      const body = lines.slice(i, i + 5).join(' ').replace(/\s+/g, ' ');
      const m = body.match(/api\.(get|post|patch|put|delete)(?:<[^>]*>)?\(\s*[`'"]([^`'"]+)[`'"]/);
      if (m) defs.set([...stack.map((s) => s.name), fn[1]].join('.'), `${m[1].toUpperCase()} ${m[2]}`);
    }
  }
  return defs;
}

const normalise = (p: string) => p.split('?')[0].replace(/\$\{[^}]+\}|\{[a-z_0-9]+\}/g, ':id');

function sourceFiles(dir: string): string[] {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) return e.name === '__tests__' ? [] : sourceFiles(p);
    return /\.tsx?$/.test(p) ? [p] : [];
  });
}

describe('every server call of the source is in appCalls.json', () => {
  const listed = new Set(CALLS.map((c) => `${c.method} ${normalise(c.path)}`));
  const defs = { api: apiDefinitions('api.ts'), apiServices: apiDefinitions('apiServices.ts') };

  it('parses the api modules', () => {
    expect(defs.api.get('maintenanceApi.completeRequest')).toBe('POST /maintenance/requests/${id}/complete/');
    expect(defs.apiServices.get('billingApi.folios.close')).toBe('POST /billing/folios/${id}/close/');
  });

  it('each api function used by a screen, context or service', () => {
    const missing: string[] = [];
    const files = [...sourceFiles(path.join(SRC, 'screens')), ...sourceFiles(path.join(SRC, 'contexts')),
      ...sourceFiles(path.join(SRC, 'components'))];
    for (const file of files) {
      const text = fs.readFileSync(file, 'utf8');
      for (const imp of text.matchAll(/import \{([^}]+)\} from '[./]+\/services\/(api|apiServices)'/g)) {
        const names = imp[1].split(',').map((n) => n.trim()).filter((n) => /Api$/.test(n));
        const table = defs[imp[2] as 'api' | 'apiServices'];
        for (const name of names) {
          for (const use of text.matchAll(new RegExp(`\\b${name}((?:\\.\\w+)+)\\(`, 'g'))) {
            const key = name + use[1];
            const def = table.get(key);
            if (!def) { missing.push(`${path.basename(file)}: ${key} (no such api function)`); continue; }
            const [method, p] = def.split(' ');
            // login / MFA happen before there is a user: not part of the role checks
            if (/^\/auth\/(login|mfa)\//.test(p)) continue;
            if (!listed.has(`${method} ${normalise(p)}`)) missing.push(`${path.basename(file)}: ${key} -> ${def}`);
          }
        }
      }
    }
    expect(missing).toEqual([]);
  });

  it('direct api.get / api.post calls in services', () => {
    const missing: string[] = [];
    for (const file of ['roomChoices.ts', 'notifications.ts']) {
      const text = fs.readFileSync(path.join(SRC, 'services', file), 'utf8');
      for (const m of text.matchAll(/api\.(get|post|patch|put|delete)\(\s*'([^']+)'/g)) {
        const key = `${m[1].toUpperCase()} ${normalise(m[2])}`;
        // /rooms/ is the fallback of /rooms/choices/ for an old server (rooms.view only)
        if (key === 'GET /rooms/') continue;
        if (!listed.has(key)) missing.push(`${file}: ${key}`);
      }
    }
    expect(missing).toEqual([]);
  });
});

// ── buttons ──────────────────────────────────────────────────────────────────

const screenSources = sourceFiles(path.join(SRC, 'screens')).map((f) => fs.readFileSync(f, 'utf8')).join('\n');

describe('buttons use the shared rules', () => {
  it('every ACTION_PERMS rule is used by a screen, and only known actions are used', () => {
    const used = new Set(Array.from(screenSources.matchAll(/canDo\('([\w.]+)'\)/g)).map((m) => m[1]));
    const dashboard = fs.readFileSync(path.join(SRC, 'utils', 'dashboard.ts'), 'utf8');
    for (const m of dashboard.matchAll(/canDo\(user, '([\w.]+)'\)/g)) used.add(m[1]);
    expect(Object.keys(ACTION_PERMS).filter((a) => !used.has(a))).toEqual([]);
    expect(Array.from(used).filter((a) => ACTION_PERMS[a] === undefined)).toEqual([]);
  });

  it('every action rule names real permission codes', () => {
    for (const rule of Object.values(ACTION_PERMS)) {
      for (const code of ruleCodes(rule)) expect(ALL_PERMISSIONS).toContain(code);
    }
  });
});

// ── navigation ───────────────────────────────────────────────────────────────

const navigatorSrc = fs.readFileSync(path.join(SRC, 'navigation', 'MainNavigator.tsx'), 'utf8');
/** screen component import name -> file */
const imports = new Map(Array.from(navigatorSrc.matchAll(/import (\w+) from '\.\.\/screens\/([\w/]+)'/g))
  .map((m) => [m[1], path.join(SRC, 'screens', `${m[2]}.tsx`)]));
/** route name -> component import name */
const routeComponent = new Map<string, string>(Array.from(navigatorSrc.matchAll(/(\w+): guarded\('(\w+)', (\w+)\)/g))
  .map((m) => [m[2], m[3]]));
routeComponent.set('Dashboard', 'DashboardScreen');
routeComponent.set('Reports', 'ReportsScreen');
routeComponent.set('Profile', 'ProfileScreen');
/** stack -> route names */
const stacks = new Map<string, string[]>();
for (const m of navigatorSrc.matchAll(/function (\w+)Navigator\(\) \{([\s\S]*?)\n\}/g)) {
  stacks.set(m[1], Array.from(m[2].matchAll(/Stack\.Screen\s+name="(\w+)"/g)).map((x) => x[1]));
}

/** rule a implies rule b for every permission set (checked on all subsets of their codes) */
function implies(a: PermRule, b: PermRule): boolean {
  const codes = Array.from(new Set([...ruleCodes(a), ...ruleCodes(b)]));
  for (let mask = 0; mask < 1 << codes.length; mask++) {
    const user = userWith(codes.filter((_, i) => mask & (1 << i)));
    if (meetsRule(user, a) && !meetsRule(user, b)) return false;
  }
  return true;
}

describe('buttons that open another screen', () => {
  const routesOfFile = (file: string) =>
    Array.from(routeComponent.entries()).filter(([, comp]) => imports.get(comp) === file).map(([route]) => route);

  it('finds the screens and stacks', () => {
    expect(routeComponent.size).toBeGreaterThan(30);
    expect(stacks.get('FrontDesk')).toContain('CheckIn');
  });

  it('are shown only when the target opens (or the current screen already implies it)', () => {
    const wrong: string[] = [];
    for (const file of new Set(imports.values())) {
      const text = fs.readFileSync(file, 'utf8');
      const routes = routesOfFile(file);
      for (const m of text.matchAll(/navigate\(\s*'(\w+)'(?:\s+as never)?(?:\s*,\s*\{\s*screen:\s*'(\w+)')?/g)) {
        const target = m[2] || m[1];
        if (SCREEN_PERMS[target] === undefined) { wrong.push(`${path.basename(file)} -> ${target}: unknown`); continue; }
        if (m[2] && !implies(SCREEN_PERMS[m[2]], SCREEN_PERMS[m[1]])) {
          wrong.push(`${path.basename(file)} -> ${m[1]}/${m[2]}: the screen opens without its tab`);
        }
        const impliedByEveryRoute = routes.length > 0 && routes.every((r) => implies(SCREEN_PERMS[r], SCREEN_PERMS[target]));
        if (!impliedByEveryRoute && !text.includes(`canAccessScreen('${target}')`)) {
          wrong.push(`${path.basename(file)} -> ${target}: not gated by canAccessScreen('${target}')`);
        }
      }
    }
    expect(wrong).toEqual([]);
  });

  it('plain navigate() targets are in every stack the screen is in (or are tabs)', () => {
    const wrong: string[] = [];
    for (const file of new Set(imports.values())) {
      const text = fs.readFileSync(file, 'utf8');
      const routes = routesOfFile(file);
      const inStacks = Array.from(stacks.entries()).filter(([, names]) => routes.some((r) => names.includes(r)));
      for (const m of text.matchAll(/navigate\(\s*'(\w+)'(?:\s+as never)?(\s*,\s*\{\s*screen:)?/g)) {
        if (m[2] || (TAB_ORDER as readonly string[]).includes(m[1])) continue;
        for (const [stack, names] of inStacks) {
          if (!names.includes(m[1])) wrong.push(`${path.basename(file)} in ${stack} -> ${m[1]}`);
        }
      }
    }
    expect(wrong).toEqual([]);
  });

  it('every stack screen is reachable from its tab with the tab\'s permission or its own', () => {
    // a stack screen needs at least what its tab needs (else it would open under a hidden tab)
    const tabOfStack: Record<string, string> = { Reservations: 'Reservations', Guests: 'Guests', FrontDesk: 'FrontDesk',
      Rooms: 'Rooms', Housekeeping: 'Housekeeping', Maintenance: 'Maintenance', Billing: 'Billing', POS: 'POS',
      Notifications: 'Notifications', Properties: 'Properties' };
    const wrong: string[] = [];
    for (const [stack, names] of stacks) {
      const tab = tabOfStack[stack];
      if (!tab) continue;
      for (const name of names) {
        // FrontDesk shows bookings: reservations screens there need frontdesk.view as well
        // (the tab) - opening them is gated per row (canAccessScreen) - so only check
        // that nothing opens with less than the tab inside the tab's own module.
        // PaymentScreen and FolioDetail (the guest's bill) are opened from there, gated by canAccessScreen too.
        if (!implies(SCREEN_PERMS[name], SCREEN_PERMS[tab]) && !['ReservationDetail', 'ReservationEdit', 'CheckIn', 'CheckOut', 'PaymentScreen', 'FolioDetail'].includes(name)) {
          wrong.push(`${stack}/${name}`);
        }
      }
    }
    expect(wrong).toEqual([]);
  });
});

// ── roles: tabs follow the server's permissions ──────────────────────────────

describe('tabs per role', () => {
  it('a tab shows exactly when its first screen\'s primary call is allowed by the server', () => {
    const first: Record<string, string> = {
      Properties: 'properties.list', Reservations: 'reservations.list', Guests: 'guests.list',
      FrontDesk: 'frontdesk.arrivals', Rooms: 'rooms.list', Housekeeping: 'housekeeping.list',
      Billing: 'billing.invoices', POS: 'pos.orders', Reports: 'reports.daily', Notifications: 'notifications.list',
      Payslips: 'payslips.list',
    };
    const byId = new Map(CALLS.map((c) => [c.id, c]));
    const wrong: string[] = [];
    for (const set of PERM_SETS) {
      const user = userWith(set.codes);
      const perms = new Set(user.permissions);
      const tabs = new Set<string>(visibleTabs(user));
      for (const [tab, callId] of Object.entries(first)) {
        if (tabs.has(tab) !== holds(byId.get(callId)!.server, perms)) wrong.push(`${tab} / ${set.name}`);
      }
      // Maintenance: the list (maintenance.view) or the report form (maintenance.report)
      const mt = holds(byId.get('maintenance.list')!.server, perms) || holds(byId.get('maintenance.create.save')!.server, perms);
      if (tabs.has('Maintenance') !== mt) wrong.push(`Maintenance / ${set.name}`);
      for (const always of ['Dashboard', 'Notifications', 'Profile']) {
        if (!tabs.has(always)) wrong.push(`${always} missing / ${set.name}`);
      }
    }
    expect(wrong.slice(0, 20)).toEqual([]);
  });

  it('built-in roles see these tabs', () => {
    const tabs = (r: string) => visibleTabs(userWith(r === 'ADMIN' ? [...ALL_PERMISSIONS] : [...ROLE_DEFAULTS[r]]));
    expect(tabs('ADMIN')).toEqual([...TAB_ORDER]);
    expect(tabs('MANAGER')).toEqual(TAB_ORDER.filter((x) => x !== 'Payslips'));   // payroll only when the owner says so
    expect(tabs('FRONT_DESK')).toEqual(['Dashboard', 'Reservations', 'Guests', 'FrontDesk', 'Rooms', 'Maintenance',
      'Billing', 'POS', 'Notifications', 'Profile']);
    expect(tabs('HOUSEKEEPING')).toEqual(['Dashboard', 'Rooms', 'Housekeeping', 'Notifications', 'Profile']);
    expect(tabs('MAINTENANCE')).toEqual(['Dashboard', 'Rooms', 'Maintenance', 'Notifications', 'Profile']);
    expect(tabs('ACCOUNTANT')).toEqual(['Dashboard', 'Reservations', 'Guests', 'Billing', 'Reports', 'Payslips',
      'Notifications', 'Profile']);
    expect(tabs('POS_STAFF')).toEqual(['Dashboard', 'POS', 'Notifications', 'Profile']);
    expect(visibleTabs(userWith([]))).toEqual(['Dashboard', 'Notifications', 'Profile']);
  });
});
