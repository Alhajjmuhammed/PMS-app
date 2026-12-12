import fs from 'fs';
import path from 'path';
import {
  ALL_CODES, IMPLIES, OWNER_ONLY_BY_DEFAULT, ROLE_DEFAULTS, can, canAll, canAny, expand, moduleOf, permissionsOf,
} from '../permissions';

describe('expand', () => {
  it('adds implied permissions transitively', () => {
    expect(Array.from(expand(['rooms.delete'])).sort()).toEqual(['rooms.delete', 'rooms.edit', 'rooms.view']);
    expect(expand(['housekeeping.manage']).has('housekeeping.supervise')).toBe(true);
    expect(expand(['maintenance.assign']).has('maintenance.supervise')).toBe(true);
    expect(expand(['night_audit.rollback']).has('night_audit.view')).toBe(true);
  });

  it('every implied code is a known code', () => {
    for (const [k, subs] of Object.entries(IMPLIES)) {
      expect(ALL_CODES).toContain(k);
      for (const s of subs) expect(ALL_CODES).toContain(s);
    }
  });
});

describe('permissionsOf', () => {
  const prop = { id: 1, name: 'H' };

  it('uses the server list when present (no role-name logic)', () => {
    const p = permissionsOf({ role: 'ADMIN', assigned_property: prop, permissions: ['rooms.view'] });
    expect(Array.from(p)).toEqual(['rooms.view']);
  });

  it('falls back to the role defaults (expanded) on an old server', () => {
    const fd = permissionsOf({ role: 'FRONT_DESK', assigned_property: prop });
    expect(fd.has('frontdesk.checkin')).toBe(true);
    expect(fd.has('frontdesk.view')).toBe(true);
    expect(fd.has('rooms.delete')).toBe(false);
    expect(fd.has('maintenance.report')).toBe(true);
    const hk = permissionsOf({ role: 'HOUSEKEEPING', assigned_property: prop });
    expect(hk.has('rooms.status')).toBe(true);
    expect(hk.has('housekeeping.supervise')).toBe(false);
    expect(hk.has('billing.view')).toBe(false);
    const mgr = permissionsOf({ role: 'MANAGER', assigned_property: prop });
    expect(mgr.has('users.manage')).toBe(true);
    for (const c of OWNER_ONLY_BY_DEFAULT) expect(mgr.has(c)).toBe(false);
  });

  it('owner has everything minus switched-off modules', () => {
    expect(permissionsOf({ role: 'ADMIN', assigned_property: prop }).size).toBe(ALL_CODES.length);
    const some = permissionsOf({ role: 'ADMIN', assigned_property: prop, modules: ['rooms', 'users'] });
    expect(Array.from(some).every((c) => ['rooms', 'users'].includes(moduleOf(c)))).toBe(true);
    expect(some.has('rooms.delete')).toBe(true);
  });

  it('fails closed', () => {
    expect(permissionsOf(null).size).toBe(0);
    expect(permissionsOf({ role: 'GUEST', assigned_property: prop }).size).toBe(0);
    expect(permissionsOf({ role: 'MANAGER', assigned_property: null }).size).toBe(0);
    expect(permissionsOf({ role: 'SOMETHING_NEW', assigned_property: prop }).size).toBe(0);
    expect(permissionsOf({ role: 'MANAGER', assigned_property: prop, is_active: false }).size).toBe(0);
  });

  it('system admin has everything', () => {
    expect(permissionsOf({ role: 'ADMIN', is_superuser: true }).size).toBe(ALL_CODES.length);
  });
});

describe('can / canAny / canAll', () => {
  const p = new Set(['a.view', 'b.edit']);
  it('checks codes', () => {
    expect(can(p, 'a.view')).toBe(true);
    expect(can(p, 'a.edit')).toBe(false);
    expect(can(null, 'a.view')).toBe(false);
    expect(canAny(p, 'x.y', 'b.edit')).toBe(true);
    expect(canAny(p)).toBe(false);
    expect(canAll(p, 'a.view', 'b.edit')).toBe(true);
    expect(canAll(p, 'a.view', 'c.view')).toBe(false);
  });
});

/**
 * The web copy of the catalogue must match the server's
 * backend/api/permission_registry.py (skipped when the backend is not next to web/).
 */
describe('copy of the server catalogue', () => {
  const registry = path.resolve(__dirname, '../../../../backend/api/permission_registry.py');
  const src = fs.existsSync(registry) ? fs.readFileSync(registry, 'utf8') : null;
  const maybe = src ? it : it.skip;

  const block = (name: string, open: string, close: string) => {
    const start = src!.indexOf(`\n${name} = ${open}`) + 1;
    let depth = 0;
    for (let i = start + name.length + 3; i < src!.length; i++) {
      if (src![i] === open) depth++;
      if (src![i] === close) {
        depth--;
        if (depth === 0) return src!.slice(start, i + 1);
      }
    }
    return '';
  };

  maybe('has the same permission codes in the same order', () => {
    const codes = Array.from(block('PERMISSIONS', '[', ']').matchAll(/^\s*\('([a-z_]+\.[a-z_]+)',/gm)).map((m) => m[1]);
    expect(codes.length).toBeGreaterThan(50);
    expect(ALL_CODES).toEqual(codes);
  });

  maybe('has the same implications', () => {
    const out: Record<string, string[]> = {};
    for (const m of Array.from(block('IMPLIES', '{', '}').matchAll(/'([a-z_.]+)':\s*\(([^)]*)\)/g))) {
      out[m[1]] = Array.from(m[2].matchAll(/'([a-z_.]+)'/g)).map((x) => x[1]);
    }
    expect(IMPLIES).toEqual(out);
  });

  maybe('has the same role defaults', () => {
    const body = block('ROLE_DEFAULTS', '{', '}');
    for (const role of Object.keys(ROLE_DEFAULTS)) {
      if (role === 'MANAGER') continue; // computed below
      const m = body.match(new RegExp(`'${role}':\\s*\\[([^\\]]*)\\]`));
      expect(m).not.toBeNull();
      const codes = Array.from(m![1].matchAll(/'([a-z_.]+)'/g)).map((x) => x[1]);
      expect([...ROLE_DEFAULTS[role]].sort()).toEqual(codes.sort());
    }
    expect(body).toContain("'MANAGER': sorted(ALL_CODES - OWNER_ONLY_BY_DEFAULT)");
    const owner = src!.match(/OWNER_ONLY_BY_DEFAULT = frozenset\(\{([^}]*)\}\)/);
    expect(owner).not.toBeNull();
    const ownerCodes = Array.from(owner![1].matchAll(/'([a-z_.]+)'/g)).map((x) => x[1]);
    expect([...OWNER_ONLY_BY_DEFAULT].sort()).toEqual(ownerCodes.sort());
  });
});
