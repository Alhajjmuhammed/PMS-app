/**
 * The app's fallback permission catalogue (utils/permissions.ts) must be an exact
 * copy of the server's backend/api/permission_registry.py: codes (in order),
 * IMPLIES, OWNER_ONLY_BY_DEFAULT and ROLE_DEFAULTS. The Python file is read as
 * text, so a change on the server that is not copied here fails this test.
 */
import * as fs from 'fs';
import * as path from 'path';
import { ALL_PERMISSIONS, IMPLIES, OWNER_ONLY_BY_DEFAULT, ROLE_DEFAULTS } from '../permissions';

const REGISTRY = path.join(__dirname, '..', '..', '..', '..', 'backend', 'api', 'permission_registry.py');

// Whole-line comments out; strings in these blocks hold no '#'.
const source = fs
  .readFileSync(REGISTRY, 'utf8')
  .split('\n')
  .filter((line) => !line.trim().startsWith('#'))
  .join('\n');

/** The text of `NAME = <open> ... <close>` where the closing bracket starts a line. */
function block(name: string, open: string, close: string): string {
  const start = source.indexOf(`\n${name} = ${open}`);
  if (start < 0) throw new Error(`${name} not found in permission_registry.py`);
  const end = source.indexOf(`\n${close}`, start + 1);
  if (end < 0) throw new Error(`end of ${name} not found in permission_registry.py`);
  return source.slice(start, end);
}

const quoted = (text: string): string[] => Array.from(text.matchAll(/'([^']*)'/g), (m) => m[1]);

const serverCodes = Array.from(
  block('PERMISSIONS', '[', ']').matchAll(/\(\s*'([a-z_]+\.[a-z_]+)'\s*,/g),
  (m) => m[1],
);

const serverImplies: Record<string, string[]> = {};
for (const m of block('IMPLIES', '{', '}').matchAll(/'([a-z_]+\.[a-z_]+)'\s*:\s*\(([^)]*)\)/g)) {
  serverImplies[m[1]] = quoted(m[2]);
}

const ownerOnlyMatch = source.match(/\nOWNER_ONLY_BY_DEFAULT = frozenset\(\{([^}]*)\}\)/);
const serverOwnerOnly = ownerOnlyMatch ? quoted(ownerOnlyMatch[1]) : [];

const roleDefaultsText = block('ROLE_DEFAULTS', '{', '}');
const serverRoleDefaults: Record<string, string[]> = {};
for (const m of roleDefaultsText.matchAll(/'([A-Z_]+)'\s*:\s*\[([^\]]*)\]/g)) {
  serverRoleDefaults[m[1]] = quoted(m[2]);
}

const sorted = (codes: Iterable<string>) => Array.from(codes).sort();

describe('fallback catalogue = backend/api/permission_registry.py', () => {
  it('parsed the registry', () => {
    expect(serverCodes.length).toBeGreaterThan(50);
    expect(Object.keys(serverImplies).length).toBeGreaterThan(30);
    expect(serverOwnerOnly.length).toBeGreaterThan(0);
  });

  it('same permission codes in the same order', () => {
    expect([...ALL_PERMISSIONS]).toEqual(serverCodes);
  });

  it('same implications', () => {
    const app: Record<string, string[]> = {};
    for (const [code, implied] of Object.entries(IMPLIES)) app[code] = [...implied];
    expect(app).toEqual(serverImplies);
  });

  it('same owner-only codes', () => {
    expect(sorted(OWNER_ONLY_BY_DEFAULT)).toEqual(sorted(serverOwnerOnly));
  });

  it('MANAGER default is everything except the owner-only codes', () => {
    // The server computes it; make sure it still does it the same way
    expect(roleDefaultsText).toMatch(/'MANAGER'\s*:\s*sorted\(ALL_CODES - OWNER_ONLY_BY_DEFAULT\)/);
    const expected = serverCodes.filter((c) => !serverOwnerOnly.includes(c));
    expect(sorted(ROLE_DEFAULTS.MANAGER)).toEqual(sorted(expected));
  });

  it('same defaults for the other built-in roles', () => {
    const app: Record<string, string[]> = {};
    for (const [roleName, codes] of Object.entries(ROLE_DEFAULTS)) {
      if (roleName !== 'MANAGER') app[roleName] = sorted(codes);
    }
    const server: Record<string, string[]> = {};
    for (const [roleName, codes] of Object.entries(serverRoleDefaults)) server[roleName] = sorted(codes);
    expect(app).toEqual(server);
  });
});
