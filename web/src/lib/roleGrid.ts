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
import { t } from './i18n';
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
    return t('This module is switched off for the property by the system administrator.');
  }
  if (ctx.fullEditor) return null;
  if (MANAGER_PERMS.includes(code)) return t('Only the hotel owner can give or take the power to manage staff or roles.');
  if (!ctx.editorPermissions.has(code)) return t('You can only give or take away permissions you have yourself.');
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
      if (r) return { ok: false, reason: t('It also needs "{code}": {reason}', { code: c, reason: r }) };
      next.add(c);
    }
  } else {
    const universe = catalogue.permissions.map((p) => p.code);
    const going = [code, ...Array.from(dependentsOf(code, catalogue.implies, universe))].filter((c) => next.has(c));
    for (const c of going) {
      const r = lockReason(c, ctx);
      if (r) return { ok: false, reason: t('"{code}" depends on it and cannot be removed: {reason}', { code: c, reason: r }) };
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

export interface ManagedUser {
  id: number;
  role: string;
  is_superuser?: boolean;
  custom_role?: number | null;
}

export interface ManagerContext {
  /** The signed-in user's id (nobody manages himself). */
  selfId?: number | null;
  systemAdmin: boolean;
  /** The hotel owner (ADMIN of his property). */
  propertyAdmin: boolean;
  /** The signed-in user's effective permissions. */
  permissions: Set<string>;
}

/**
 * The target's permissions as far as the client can tell: his custom role's set,
 * else his role's set at this property (server's saved sets when readable,
 * otherwise the built-in defaults). null = unknown.
 */
export function targetPermissions(
  target: ManagedUser,
  roleSets: { code: string; permissions: string[] }[],
  customRoles: { id: number; effective_permissions: string[] }[],
): string[] | null {
  if (target.custom_role != null) {
    const cr = customRoles.find((c) => c.id === target.custom_role);
    return cr ? cr.effective_permissions : null;
  }
  const rs = roleSets.find((r) => r.code === target.role);
  return rs ? rs.permissions : null;
}

/**
 * May the editor change / block / delete this account? Mirror of the server's
 * may_manage_user (backend/api/perms.py): never oneself; a system admin anybody
 * else; nobody else an owner (ADMIN) or system admin account; the owner everybody
 * else of his property; a delegate with users.manage / roles.manage only people
 * who do not manage people themselves and whose permissions are all within his.
 * targetPerms null (unknown): refused for a delegate (the server would decide).
 */
export function mayManageUser(target: ManagedUser, targetPerms: string[] | null, ctx: ManagerContext): boolean {
  if (ctx.selfId != null && target.id === ctx.selfId) return false;
  if (ctx.systemAdmin) return true;
  if (target.is_superuser || target.role === 'ADMIN') return false;
  if (!MANAGER_PERMS.some((c) => ctx.permissions.has(c))) return false;
  if (ctx.propertyAdmin) return true;
  if (!targetPerms) return false;
  return withinDelegate(targetPerms, ctx.permissions);
}
