/**
 * Roles & Permissions management API (/api/v1/permissions/, see the server's
 * api/v1/permissions/views.py). The property is the caller's own; a system
 * admin's choice goes in the X-Property-Id header (lib/api.ts).
 */
import { useEffect, useState } from 'react';
import api from './api';
import { Catalogue } from './roleGrid';

const BASE = '/api/v1/permissions';

export interface RoleSet {
  role: string;
  label: string;
  permissions: string[];
  effective_permissions: string[];
  defaults: string[];
  is_default: boolean;
  users: number;
  editable?: boolean;
}

export interface RoleSetList {
  property: { id: number; name: string };
  disabled_modules: string[];
  roles: RoleSet[];
}

export interface CustomRole {
  id: number;
  name: string;
  description: string;
  base_role: string;
  permissions: string[];
  effective_permissions: string[];
  users: { id: number; email: string; name: string }[];
  created_at: string;
  updated_at: string;
  updated_by: string | null;
  editable?: boolean;
}

export interface PermissionPreview {
  user: number;
  role: string;
  custom_role?: { id: number; name: string } | null;
  permissions: string[];
  by_module: Record<string, string[]>;
  modules?: string[];
  is_property_admin?: boolean;
  preview?: boolean;
}

export interface ModuleInfo {
  property: { id: number; name: string };
  disabled_modules: string[];
  modules: { code: string; label: string; enabled: boolean; switchable: boolean; off_by_plan?: boolean }[];
}

type CustomRoleInput = { name: string; description: string; base_role: string; permissions: string[] };

export const permissionsApi = {
  catalogue: () => api.get<Catalogue>(`${BASE}/catalogue/`).then((r) => r.data),
  /** quiet: a 403 is expected (e.g. a users.manage delegate without roles.manage) - no toast. */
  roles: (opts: { quiet?: boolean } = {}) =>
    api.get<RoleSetList>(`${BASE}/roles/`, { quiet: opts.quiet }).then((r) => r.data),
  saveRole: (role: string, permissions: string[]) =>
    api.put<RoleSet>(`${BASE}/roles/${role}/`, { permissions }).then((r) => r.data),
  resetRole: (role: string) => api.delete<RoleSet>(`${BASE}/roles/${role}/`).then((r) => r.data),
  customRoles: () =>
    api.get<CustomRole[] | { results: CustomRole[] }>(`${BASE}/custom-roles/`)
      .then((r) => (Array.isArray(r.data) ? r.data : r.data.results ?? [])),
  createCustomRole: (data: CustomRoleInput) =>
    api.post<CustomRole>(`${BASE}/custom-roles/`, data).then((r) => r.data),
  updateCustomRole: (id: number, data: Partial<CustomRoleInput>) =>
    api.put<CustomRole>(`${BASE}/custom-roles/${id}/`, data).then((r) => r.data),
  deleteCustomRole: (id: number) => api.delete(`${BASE}/custom-roles/${id}/`),
  assignCustomRole: (userId: number, customRole: number | null) =>
    api.post<PermissionPreview>(`${BASE}/users/${userId}/custom-role/`, { custom_role: customRole }).then((r) => r.data),
  preview: (userId: number, params?: { role?: string; custom_role?: number | 'none' }) =>
    api.get<PermissionPreview>(`${BASE}/users/${userId}/preview/`, { params }).then((r) => r.data),
  modules: () => api.get<ModuleInfo>(`${BASE}/modules/`).then((r) => r.data),
  saveModules: (disabled_modules: string[]) =>
    api.put<ModuleInfo>(`${BASE}/modules/`, { disabled_modules }).then((r) => r.data),
};

let catalogueCache: Promise<Catalogue> | null = null;

/** The permission catalogue (labels, modules, implications); loaded once. */
export function useCatalogue(enabled = true) {
  const [catalogue, setCatalogue] = useState<Catalogue | null>(null);
  const [error, setError] = useState<any>(null);
  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    if (!catalogueCache) {
      catalogueCache = permissionsApi.catalogue();
      catalogueCache.catch(() => { catalogueCache = null; });
    }
    catalogueCache
      .then((c) => { if (!cancelled) setCatalogue(c); })
      .catch((e) => { if (!cancelled) setError(e); });
    return () => { cancelled = true; };
  }, [enabled]);
  return { catalogue, error };
}
