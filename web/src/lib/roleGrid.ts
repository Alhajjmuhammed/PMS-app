/**
 * Logic of the Roles & Permissions grid (app/roles/page.tsx): what a checkbox
 * does, which checkboxes are locked and why. Pure functions (tested in
 * __tests__/roleGrid.test.ts); the server re-checks everything.
 *
 * Rules mirrored from backend/api/perm_admin.py:
 *  - the system admin and the hotel owner may give anything the property has
 *    (not the switched-off modules)
 *  - anybody else ("delegate") neither gives nor takes away what he does not
 *    have himself, and never gives users.manage / roles.manage
 *  - implied permissions come along (edit => view); removing a permission also
 *    removes what depends on it (no view => no edit)
 */
import { MANAGER_PERMS, moduleOf } from './permissions';

export interface CatalogueModule {
  code: string;
  label: string;
  description: string;
  switchable: boolean;
  permissions: string[];
}

export interface CataloguePermission {
  code: string;
  label: string;
  description: string;
  module: string;
}

export interface Catalogue {
  modules: CatalogueModule[];
  permissions: CataloguePermission[];
  implies: Record<string, string[]>;
  roles: { code: string; label: string }[];
  owner_role: string;
}

export interface EditorContext {
  /** Owner of this property or system admin: may give anything the property has. */
  fullEditor: boolean;
  /** The editor's own effective permissions (used for delegates). */
  editorPermissions: Set<string>;
  /** Modules switched off for the property. */
  disabledModules: Set<string>;
}

/** codes plus everything they imply. */
export function withImplied(codes: Iterable<string>, implies: Record<string, string[]>): Set<string> {
  const out = new Set<string>();
  const stack = Array.from(codes);
  while (stack.length) {
    const c = stack.pop() as string;
    if (out.has(c)) continue;
    out.add(c);
    for (const sub of implies[c] || []) stack.push(sub);
  }
  return out;
}

/** Codes that (transitively) imply `code` - they cannot stay when `code` goes. */
export function dependentsOf(code: string, implies: Record<string, string[]>, universe: Iterable<string>): Set<string> {
  const out = new Set<string>();
  for (const c of Array.from(universe)) {
    if (c !== code && withImplied([c], implies).has(code)) out.add(c);
  }
  return out;
}

/** Why the editor may not change this checkbox, or null when he may. */
export function lockReason(code: string, ctx: EditorContext): string | null {
  if (ctx.disabledModules.has(moduleOf(code))) {
    return 'This module is switched off for the property by the system administrator.';
  }
  if (ctx.fullEditor) return null;
  if (MANAGER_PERMS.includes(code)) return 'Only the hotel owner can give or take the power to manage staff or roles.';
  if (!ctx.editorPermissions.has(code)) return 'You can only give or take away permissions you have yourself.';
  return null;
}

export type ToggleResult =
  | { ok: true; selected: Set<string> }
  | { ok: false; reason: string };

/**
 * Tick (on=true) or untick a permission. Ticking adds what it implies;
 * unticking removes what depends on it. Refused when that would touch a
 * locked permission.
 */
export function togglePermission(
  selected: Set<string>,
  code: string,
  on: boolean,
  catalogue: Pick<Catalogue, 'implies' | 'permissions'>,
  ctx: EditorContext,
): ToggleResult {
  const reason = lockReason(code, ctx);
  if (reason) return { ok: false, reason };
  const next = new Set(selected);
  if (on) {
    for (const c of Array.from(withImplied([code], catalogue.implies))) {
      if (next.has(c)) continue;
      const r = lockReason(c, ctx);
      if (r) return { ok: false, reason: `It also needs "${c}": ${r}` };
      next.add(c);
    }
  } else {
    const universe = catalogue.permissions.map((p) => p.code);
    const going = [code, ...Array.from(dependentsOf(code, catalogue.implies, universe))].filter((c) => next.has(c));
    for (const c of going) {
      const r = lockReason(c, ctx);
      if (r) return { ok: false, reason: `"${c}" depends on it and cannot be removed: ${r}` };
    }
    for (const c of going) next.delete(c);
  }
  return { ok: true, selected: next };
}

/** Tick or untick every changeable permission of a module ("all" / "none"). */
export function setModule(
  selected: Set<string>,
  module: CatalogueModule,
  on: boolean,
  catalogue: Pick<Catalogue, 'implies' | 'permissions'>,
  ctx: EditorContext,
): Set<string> {
  let next = new Set(selected);
  const codes = on ? module.permissions : [...module.permissions].reverse();
  for (const code of codes) {
    if (next.has(code) === on) continue;
    const r = togglePermission(next, code, on, catalogue, ctx);
    if (r.ok) next = r.selected;
  }
  return next;
}

/** "Read-only" preset of a module: only its *.view permission(s). */
export function viewCodes(module: CatalogueModule): string[] {
  return module.permissions.filter((c) => c.endsWith('.view'));
}

export function diff(before: Iterable<string>, after: Iterable<string>): { added: string[]; removed: string[] } {
  const b = new Set(before);
  const a = new Set(after);
  return {
    added: Array.from(a).filter((c) => !b.has(c)).sort(),
    removed: Array.from(b).filter((c) => !a.has(c)).sort(),
  };
}

export function sameSet(a: Iterable<string>, b: Iterable<string>): boolean {
  const d = diff(a, b);
  return d.added.length === 0 && d.removed.length === 0;
}

/** Summary of a module row: 'none' | 'view' (read only) | 'some' | 'all'. */
export function moduleLevel(selected: Set<string>, module: CatalogueModule): 'none' | 'view' | 'some' | 'all' {
  const have = module.permissions.filter((c) => selected.has(c));
  if (have.length === 0) return 'none';
  if (have.length === module.permissions.length) return 'all';
  if (have.every((c) => c.endsWith('.view') || c.endsWith('.updates'))) return 'view';
  return 'some';
}

/**
 * Roles a staff editor may give on the Users page. ADMIN (owner) accounts are
 * only for the system admin; a delegate may only give a role whose permissions
 * are all his own and do not include managing people.
 */
export function assignableRoles(
  roles: { code: string; permissions: string[] }[],
  editor: { systemAdmin: boolean; fullEditor: boolean; permissions: Set<string> },
  ownerRole = 'ADMIN',
): string[] {
  const out: string[] = [];
  if (editor.systemAdmin) out.push(ownerRole);
  for (const r of roles) {
    if (r.code === ownerRole) continue;
    if (editor.fullEditor || withinDelegate(r.permissions, editor.permissions)) out.push(r.code);
  }
  return out;
}

/** A delegate may give this set: all his own, no staff/role management. */
export function withinDelegate(codes: Iterable<string>, mine: Set<string>): boolean {
  return Array.from(codes).every((c) => mine.has(c) && !MANAGER_PERMS.includes(c));
}
