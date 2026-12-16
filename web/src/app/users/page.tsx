'use client';

import { useEffect, useState } from 'react';
import Layout from '@/components/Layout';
import { useAuth } from '@/contexts/AuthContext';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { ROLE_DEFAULTS, expand, moduleOf } from '@/lib/permissions';
import { userEditPlan } from '@/lib/userForm';
import { CustomRole, PermissionPreview, RoleSetList, permissionsApi, useCatalogue } from '@/lib/permissionsApi';
import {
  assignableRoles as rolesEditorMayGive, mayManageUser, targetPermissions, withinDelegate,
} from '@/lib/roleGrid';
import { PermissionSummary } from '@/components/PermissionGrid';
import clsx from 'clsx';
import {
  UserGroupIcon,
  PencilSquareIcon,
  TrashIcon,
  EyeIcon,
  NoSymbolIcon,
  PlusIcon,
  PhoneIcon,
  BuildingOfficeIcon,
  Squares2X2Icon,
  TableCellsIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  ShieldCheckIcon,
  BriefcaseIcon,
  IdentificationIcon,
  SparklesIcon,
  WrenchScrewdriverIcon,
  CalculatorIcon,
  ShoppingCartIcon,
  UsersIcon,
} from '@heroicons/react/24/outline';
import {
  PageHeader, StatGrid, StatCard, Tabs, TableCard, LoadingState, EmptyState,
  SlideOver, SlideOverActions, FormSection, DetailSection, ConfirmDialog, Toast,
  btnPrimary, labelClass, inputClass,
  thClass, theadRowClass, tbodyClass, trClass, tdClass,
} from '@/components/ui';
import { dateLocale, t, tCode } from '@/lib/i18n';
import { tNodes } from '@/lib/i18nNodes';
import { hotelTime } from '@/lib/dates';

const ROLE_ICONS: Record<string, React.ComponentType<React.SVGProps<SVGSVGElement>>> = {
  ADMIN: ShieldCheckIcon,
  MANAGER: BriefcaseIcon,
  FRONT_DESK: IdentificationIcon,
  HOUSEKEEPING: SparklesIcon,
  MAINTENANCE: WrenchScrewdriverIcon,
  ACCOUNTANT: CalculatorIcon,
  POS_STAFF: ShoppingCartIcon,
};

interface User {
  id: number;
  email: string;
  first_name: string;
  last_name: string;
  role: string;
  phone: string;
  is_active: boolean;
  is_superuser?: boolean;
  /** The id (user management API) - older servers sent {id, name}. */
  assigned_property: number | { id: number; name: string } | null;
  property_name: string | null;
  custom_role?: number | null;
  custom_role_name?: string | null;
  last_login: string | null;
  date_joined: string;
}

interface Property { id: number; name: string; }

const ROLES = ['ADMIN', 'MANAGER', 'FRONT_DESK', 'HOUSEKEEPING', 'MAINTENANCE', 'ACCOUNTANT', 'POS_STAFF'];

/**
 * The property id of a user row, whatever shape the server sent. (The page used
 * to read assigned_property?.id from a bare id - undefined - and saved null,
 * wiping the user's property.)
 */
function propertyIdOf(u: Pick<User, 'assigned_property'>): number | '' {
  const p = u.assigned_property;
  if (p === null || p === undefined) return '';
  return typeof p === 'number' ? p : (p.id ?? '');
}

const ROLE_COLORS: Record<string, string> = {
  ADMIN:        'bg-purple-100 text-purple-700',
  MANAGER:      'bg-blue-100 text-blue-700',
  FRONT_DESK:   'bg-emerald-100 text-emerald-700',
  HOUSEKEEPING: 'bg-amber-100 text-amber-700',
  MAINTENANCE:  'bg-orange-100 text-orange-700',
  ACCOUNTANT:   'bg-teal-100 text-teal-700',
  POS_STAFF:    'bg-pink-100 text-pink-700',
};

const EMPTY_FORM = {
  email: '', first_name: '', last_name: '',
  role: 'FRONT_DESK', phone: '',
  assigned_property: '' as string | number,
  custom_role: '' as string | number,
  password: '', is_active: true,
};

const AVATAR_COLORS = [
  'from-blue-500 to-blue-600', 'from-violet-500 to-violet-600', 'from-emerald-500 to-emerald-600',
  'from-amber-500 to-amber-600', 'from-pink-500 to-pink-600', 'from-teal-500 to-teal-600',
];
function avatarColor(id: number) { return AVATAR_COLORS[id % AVATAR_COLORS.length]; }
function getInitials(u: User) {
  return ((u.first_name?.[0] ?? '') + (u.last_name?.[0] ?? '')).toUpperCase() || u.email[0].toUpperCase();
}
function formatDate(str: string | null) {
  if (!str) return '—';
  return hotelTime(str).toLocaleDateString(dateLocale(), { year: 'numeric', month: 'short', day: 'numeric' });
}

function roleName(role: string) {
  return role === 'ADMIN' ? t('Owner (Admin)') : tCode(role);
}

/* ── Stable module-level components ── */
function RoleBadge({ role, custom }: { role: string; custom?: string | null }) {
  return (
    <span className="inline-flex flex-wrap items-center gap-1">
      <span className={clsx('text-[10px] font-bold px-2 py-0.5 rounded-full', ROLE_COLORS[role] ?? 'bg-slate-100 text-slate-600')}>
        {roleName(role)}
      </span>
      {custom && (
        <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-violet-100 text-violet-700" title={t('Custom role')}>
          {custom}
        </span>
      )}
    </span>
  );
}
function StatusBadge({ u }: { u: User }) {
  return (
    <span className={clsx('text-xs font-semibold px-2.5 py-0.5 rounded-full', u.is_active ? 'bg-emerald-100 text-emerald-700' : 'bg-red-100 text-red-600')}>
      {u.is_active ? t('Active') : t('Inactive')}
    </span>
  );
}
function ViewBtn({ u, onView }: { u: User; onView: (u: User) => void }) {
  return (
    <button onClick={() => onView(u)} title={t('View details')}
      className="p-1.5 rounded-lg text-blue-500 hover:text-blue-700 hover:bg-blue-50 transition-colors">
      <EyeIcon className="w-4 h-4" />
    </button>
  );
}
function EditBtn({ u, onEdit }: { u: User; onEdit: (u: User) => void }) {
  return (
    <button onClick={() => onEdit(u)} title={t('Edit user')}
      className="p-1.5 rounded-lg text-emerald-500 hover:text-emerald-700 hover:bg-emerald-50 transition-colors">
      <PencilSquareIcon className="w-4 h-4" />
    </button>
  );
}
function BlockBtn({ u, onToggle }: { u: User; onToggle: (u: User) => void }) {
  return (
    <button onClick={() => onToggle(u)} title={u.is_active ? t('Block user') : t('Unblock user')}
      className={clsx('p-1.5 rounded-lg transition-colors',
        u.is_active ? 'text-amber-500 hover:text-amber-700 hover:bg-amber-50' : 'text-amber-400 hover:text-amber-600 hover:bg-amber-50')}>
      <NoSymbolIcon className="w-4 h-4" />
    </button>
  );
}
function DeleteBtn({ u, onDelete }: { u: User; onDelete: (u: User) => void }) {
  return (
    <button onClick={() => onDelete(u)} title={t('Delete user')}
      className="p-1.5 rounded-lg text-red-500 hover:text-red-700 hover:bg-red-50 transition-colors">
      <TrashIcon className="w-4 h-4" />
    </button>
  );
}

interface PaginationProps {
  total: number; safePage: number; perPage: number; totalPages: number;
  onPageChange: (pg: number) => void; onPerPageChange: (n: number) => void;
}
function Pagination({ total, safePage, perPage, totalPages, onPageChange, onPerPageChange }: PaginationProps) {
  if (total === 0) return null;
  const start = (safePage - 1) * perPage + 1;
  const end = Math.min(safePage * perPage, total);
  return (
    <div className="flex items-center justify-between flex-wrap gap-3 pt-2">
      <div className="flex items-center gap-2 text-sm text-slate-500">
        <span>{t('Rows per page:')}</span>
        <select value={perPage} onChange={(e) => onPerPageChange(Number(e.target.value))}
          className="border border-slate-200 rounded-lg px-2 py-1 text-sm text-slate-700 bg-white focus:outline-none focus:ring-2 focus:ring-blue-300">
          {[5, 6, 10, 15, 20, 50].map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
      </div>
      <div className="flex items-center gap-3">
        <span className="text-sm text-slate-500">{t('{start}–{end} of {total}', { start, end, total })}</span>
        <div className="flex items-center gap-1">
          <button aria-label={t('Previous page')} onClick={() => onPageChange(Math.max(1, safePage - 1))} disabled={safePage === 1}
            className="p-1.5 rounded-lg border border-slate-200 text-slate-500 hover:bg-slate-100 disabled:opacity-40 disabled:cursor-not-allowed transition-colors">
            <ChevronLeftIcon className="w-4 h-4" />
          </button>
          {Array.from({ length: totalPages }).map((_, i) => {
            const pg = i + 1;
            const near = pg === 1 || pg === totalPages || Math.abs(pg - safePage) <= 1;
            const gap = !near && (pg === 2 || pg === totalPages - 1);
            if (!near && !gap) return null;
            if (gap) return <span key={pg} className="px-1 text-slate-400 text-sm">…</span>;
            return (
              <button key={pg} onClick={() => onPageChange(pg)}
                className={clsx('w-8 h-8 rounded-lg text-sm font-semibold transition-colors',
                  pg === safePage ? 'bg-blue-600 text-white shadow-sm' : 'border border-slate-200 text-slate-600 hover:bg-slate-100')}>
                {pg}
              </button>
            );
          })}
          <button aria-label={t('Next page')} onClick={() => onPageChange(Math.min(totalPages, safePage + 1))} disabled={safePage === totalPages}
            className="p-1.5 rounded-lg border border-slate-200 text-slate-500 hover:bg-slate-100 disabled:opacity-40 disabled:cursor-not-allowed transition-colors">
            <ChevronRightIcon className="w-4 h-4" />
          </button>
        </div>
      </div>
    </div>
  );
}

/* ── Page ── */
export default function UsersPage() {
  const {
    user: currentUser, loading: authLoading, can, permissions, isSystemAdmin, actingProperty,
  } = useAuth();
  const [users, setUsers] = useState<User[]>([]);
  const [properties, setProperties] = useState<Property[]>([]);
  const [customRoles, setCustomRoles] = useState<CustomRole[]>([]);
  const [roleSets, setRoleSets] = useState<RoleSetList | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [saving, setSaving] = useState(false);
  const [editingId, setEditingId] = useState<number | 'new' | null>(null);
  const [editingUser, setEditingUser] = useState<User | null>(null);
  const [form, setForm] = useState<typeof EMPTY_FORM>(EMPTY_FORM);
  const [formError, setFormError] = useState('');
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);
  const [deleteConfirm, setDeleteConfirm] = useState<User | null>(null);
  const [viewingUser, setViewingUser] = useState<User | null>(null);
  const [preview, setPreview] = useState<{ userId: number | 'new'; data: PermissionPreview | null; error: string } | null>(null);
  const [viewMode, setViewMode] = useState<'card' | 'table'>('table');
  const [perPage, setPerPage] = useState(10);
  const [page, setPage] = useState(1);
  const [roleFilter, setRoleFilter] = useState('');

  const isSuperAdmin = isSystemAdmin;
  const canManage = can('users.manage');
  const fullEditor = isSuperAdmin || !!currentUser?.is_property_admin;
  // The permissions API works on one property (a system admin must have chosen one).
  const hasProperty = !isSuperAdmin || !!actingProperty;
  const canUseCustomRoles = hasProperty && (canManage || can('roles.manage'));
  const { catalogue } = useCatalogue(canManage);

  /** Built-in roles with their permissions at this property (server sets when readable, else the defaults). */
  const roleSources = roleSets
    ? roleSets.roles.map((r) => ({ code: r.role, permissions: r.effective_permissions }))
    : Object.entries(ROLE_DEFAULTS).map(([code, codes]) => ({
      code,
      permissions: Array.from(expand(codes)).filter(
        (c) => !Array.isArray(currentUser?.modules) || currentUser!.modules!.includes(moduleOf(c)),
      ),
    }));
  const assignableRoles = rolesEditorMayGive(roleSources, { systemAdmin: isSuperAdmin, fullEditor, permissions });
  const assignableCustomRoles = customRoles.filter(
    (cr) => fullEditor || withinDelegate(cr.effective_permissions, permissions),
  );

  /**
   * Rows the editor may change: same rule as the server (may_manage_user). The
   * list does not carry the target's permissions, so they come from his custom
   * role or his role's set at this property (saved sets when readable, else the
   * built-in defaults).
   */
  const mayManageRow = (u: User) => canManage && mayManageUser(
    u,
    targetPermissions(u, roleSources, customRoles),
    {
      selfId: currentUser?.id, systemAdmin: isSuperAdmin,
      propertyAdmin: !!currentUser?.is_property_admin, permissions,
    },
  );

  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 4000);
  };

  const load = async () => {
    setLoading(true);
    setLoadError('');
    try {
      const [usersRes, propsRes, crs, rs] = await Promise.all([
        api.get<any>('/api/v1/auth/users/'),
        // A system admin may move accounts between properties: list them all.
        isSuperAdmin && canManage
          ? api.get<any>('/api/v1/properties/', { headers: { 'X-Property-Id': '' } }) : Promise.resolve(null),
        canUseCustomRoles ? permissionsApi.customRoles().catch(() => []) : Promise.resolve([] as CustomRole[]),
        // The property's saved role sets: also for users.manage (to tell whom he may manage);
        // a server that keeps them for roles.manage answers 403 -> built-in defaults.
        hasProperty && (can('roles.manage') || canManage)
          ? permissionsApi.roles({ quiet: !can('roles.manage') }).catch(() => null) : Promise.resolve(null),
      ]);
      const list = Array.isArray(usersRes.data) ? usersRes.data : (usersRes.data.results ?? []);
      setUsers(list);
      if (propsRes) {
        const plist = Array.isArray(propsRes.data) ? propsRes.data : (propsRes.data.results ?? []);
        setProperties(plist);
      }
      setCustomRoles(crs);
      setRoleSets(rs);
    } catch (err) {
      setLoadError(apiErrorMessage(err, t('Failed to load users')));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!authLoading && currentUser) load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [authLoading, currentUser?.id]);
  useEffect(() => { setPage(1); }, [perPage, viewMode, roleFilter]);

  // Exclude the logged-in user from the list — they manage their own profile via /profile
  const otherUsers = users.filter((u) => u.id !== currentUser?.id);
  const filtered = roleFilter ? otherUsers.filter((u) => u.role === roleFilter) : otherUsers;
  const totalPages = Math.max(1, Math.ceil(filtered.length / perPage));
  const safePage = Math.min(page, totalPages);
  const paginated = filtered.slice((safePage - 1) * perPage, safePage * perPage);
  const tabRoles = ROLES.filter((r) => assignableRoles.includes(r) || otherUsers.some((u) => u.role === r));

  const openNew = () => {
    setForm({
      ...EMPTY_FORM,
      role: assignableRoles.includes('FRONT_DESK') ? 'FRONT_DESK' : (assignableRoles[0] ?? ''),
      assigned_property: actingProperty?.id ?? '',
    });
    setFormError('');
    setPreview(null);
    setEditingUser(null);
    setEditingId('new');
  };
  const openEdit = (u: User) => {
    setForm({
      email: u.email, first_name: u.first_name, last_name: u.last_name,
      role: u.role, phone: u.phone ?? '',
      assigned_property: propertyIdOf(u),
      custom_role: u.custom_role ?? '',
      password: '', is_active: u.is_active,
    });
    setFormError('');
    setPreview(null);
    setEditingUser(u);
    setEditingId(u.id);
  };
  const closePanel = () => { setEditingId(null); setEditingUser(null); setPreview(null); };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setFormError('');
    try {
      const customRole = form.custom_role === '' ? null : Number(form.custom_role);
      if (editingId === 'new') {
        const payload: any = {
          email: form.email, first_name: form.first_name, last_name: form.last_name,
          role: form.role, phone: form.phone, is_active: form.is_active, password: form.password,
        };
        // Custom roles are those of the property worked on: not for an account of another one.
        const otherProperty = isSuperAdmin && form.assigned_property !== ''
          && Number(form.assigned_property) !== actingProperty?.id;
        if (customRole !== null && !otherProperty) payload.custom_role = customRole;
        // Only a system admin chooses the property; everybody else creates staff of his own.
        if (isSuperAdmin && form.assigned_property !== '') payload.assigned_property = Number(form.assigned_property);
        await api.post('/api/v1/auth/users/', payload);
        showToast(t('User created successfully'));
      } else if (editingUser) {
        // Send only what changed (an unchanged property / role is never re-sent);
        // a move to another property also drops the custom role (lib/userForm.ts).
        const plan = userEditPlan(editingUser, form, { systemAdmin: isSuperAdmin, canUseCustomRoles });
        if (Object.keys(plan.patch).length) await api.patch(`/api/v1/auth/users/${editingUser.id}/`, plan.patch);
        if (plan.assignCustomRole !== undefined) {
          await permissionsApi.assignCustomRole(editingUser.id, plan.assignCustomRole);
        }
        showToast(t('User updated successfully'));
      }
      await load();
      closePanel();
    } catch (err: any) {
      setFormError(apiErrorMessage(err, t('Failed to save user')));
    } finally {
      setSaving(false);
    }
  };

  const handleToggleActive = async (u: User) => {
    try {
      await api.patch(`/api/v1/auth/users/${u.id}/`, { is_active: !u.is_active });
      showToast(u.is_active ? t('{email} blocked', { email: u.email }) : t('{email} activated', { email: u.email }));
      await load();
    } catch (err) {
      showToast(apiErrorMessage(err, t('Failed to update user')), false);
    }
  };

  const handleDelete = async () => {
    if (!deleteConfirm) return;
    try {
      await api.delete(`/api/v1/auth/users/${deleteConfirm.id}/`);
      showToast(t('{email} deleted', { email: deleteConfirm.email }));
      setDeleteConfirm(null);
      await load();
    } catch (err) {
      setDeleteConfirm(null);
      showToast(apiErrorMessage(err, t('Failed to delete user')), false);
    }
  };

  /** What the person can do: saved (view panel) or with the role / custom role chosen in the form. */
  const loadPreview = async (u: User | null, withForm: boolean) => {
    if (!u) {
      // New account: the chosen role's (or custom role's) permissions at this property.
      const cr = form.custom_role === '' ? null : customRoles.find((c) => c.id === Number(form.custom_role));
      const perms = cr ? cr.effective_permissions : (roleSources.find((r) => r.code === form.role)?.permissions ?? []);
      setPreview({ userId: 'new', data: { user: 0, role: form.role, permissions: perms, by_module: {} }, error: '' });
      return;
    }
    setPreview({ userId: u.id, data: null, error: '' });
    try {
      const params = withForm
        ? { role: form.role, custom_role: form.custom_role === '' ? 'none' as const : Number(form.custom_role) }
        : undefined;
      const data = await permissionsApi.preview(u.id, params);
      setPreview({ userId: u.id, data, error: '' });
    } catch (err) {
      setPreview({ userId: u.id, data: null, error: apiErrorMessage(err, t('Could not load the permissions.')) });
    }
  };

  const f = (key: keyof typeof EMPTY_FORM) => ({
    value: String(form[key] ?? ''),
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
      setForm((prev) => ({ ...prev, [key]: e.target.value })),
  });

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">

        {/* Toast */}
        <Toast toast={toast} />

        <PageHeader
          icon={UserGroupIcon}
          title={isSuperAdmin && !actingProperty ? t('System Users') : t('Users')}
          subtitle={[
            filtered.length === 1 ? t('1 user besides you') : t('{count} users besides you', { count: filtered.length }),
            roleFilter && roleName(roleFilter), actingProperty?.name, !canManage && t('view only'),
          ].filter(Boolean).join(' · ')}
          actions={<>
            <div className="flex items-center bg-slate-100 rounded-xl p-1 gap-0.5">
              <button onClick={() => setViewMode('card')} title={t('Card view')}
                className={clsx('p-2 rounded-lg transition-colors',
                  viewMode === 'card' ? 'bg-white shadow-sm text-brand-600' : 'text-slate-400 hover:text-slate-600')}>
                <Squares2X2Icon className="w-4 h-4" />
              </button>
              <button onClick={() => setViewMode('table')} title={t('Table view')}
                className={clsx('p-2 rounded-lg transition-colors',
                  viewMode === 'table' ? 'bg-white shadow-sm text-brand-600' : 'text-slate-400 hover:text-slate-600')}>
                <TableCellsIcon className="w-4 h-4" />
              </button>
            </div>
            {canManage && assignableRoles.length > 0 && (
              <button onClick={openNew} className={btnPrimary}>
                <PlusIcon className="w-4 h-4" />
                {t('Add User')}
              </button>
            )}
          </>}
        />

        <StatGrid cols={3}>
          <StatCard label={t('Total Users')} value={users.length} />
          <StatCard label={t('Owners (Admin)')} value={users.filter(u => u.role === 'ADMIN').length} tone="brand" />
          <StatCard label={t('Active')} value={users.filter(u => u.is_active).length} tone="green" />
        </StatGrid>

        {loadError && <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{loadError}</p>}

        {/* Role filter */}
        <Tabs
          active={roleFilter}
          onChange={setRoleFilter}
          tabs={[
            { key: '', label: t('All Roles'), icon: UsersIcon, count: otherUsers.length },
            ...tabRoles.map((r) => ({
              key: r,
              label: r === 'ADMIN' ? t('Owner') : roleName(r),
              icon: ROLE_ICONS[r],
              count: otherUsers.filter((u) => u.role === r).length,
            })),
          ]}
        />

        {/* Content */}
        {loading ? (
          <LoadingState />
        ) : filtered.length === 0 ? (
          <EmptyState icon={UserGroupIcon} title={t('No users found')} />
        ) : viewMode === 'card' ? (
          <>
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
              {paginated.map((u) => (
                <div key={u.id} className="bg-white rounded-2xl border border-slate-100 shadow-sm hover:shadow-md transition-shadow overflow-hidden">
                  <div className="flex items-start gap-3 p-4 pb-3">
                    <div className={clsx('w-11 h-11 rounded-xl bg-gradient-to-br flex items-center justify-center flex-shrink-0 shadow-sm text-white font-bold text-sm', avatarColor(u.id))}>
                      {getInitials(u)}
                    </div>
                    <div className="flex-1 min-w-0">
                      <div className="flex items-start justify-between gap-2">
                        <p className="font-bold text-slate-800 text-sm leading-tight truncate">{u.first_name} {u.last_name}</p>
                        <RoleBadge role={u.role} custom={u.custom_role_name} />
                      </div>
                      <p className="text-xs text-slate-400 mt-0.5 truncate">{u.email}</p>
                    </div>
                  </div>
                  <div className="px-4 pb-3 space-y-1.5">
                    {u.phone && (
                      <div className="flex items-center gap-2 text-xs text-slate-500">
                        <PhoneIcon className="w-3.5 h-3.5 flex-shrink-0" />
                        <span>{u.phone}</span>
                      </div>
                    )}
                    {u.property_name && (
                      <div className="flex items-center gap-2 text-xs text-slate-500">
                        <BuildingOfficeIcon className="w-3.5 h-3.5 flex-shrink-0" />
                        <span className="truncate">{u.property_name}</span>
                      </div>
                    )}
                    <div className="text-xs text-slate-400">{t('Joined {date}', { date: formatDate(u.date_joined) })}</div>
                  </div>
                  <div className="flex items-center justify-between px-4 py-3 border-t border-slate-50 bg-slate-50/50">
                    <StatusBadge u={u} />
                    <div className="flex items-center gap-0.5">
                      <ViewBtn u={u} onView={(x) => { setPreview(null); setViewingUser(x); }} />
                      {mayManageRow(u) && <>
                        <EditBtn u={u} onEdit={openEdit} />
                        <BlockBtn u={u} onToggle={handleToggleActive} />
                        <DeleteBtn u={u} onDelete={setDeleteConfirm} />
                      </>}
                    </div>
                  </div>
                </div>
              ))}
            </div>
            <Pagination total={filtered.length} safePage={safePage} perPage={perPage} totalPages={totalPages} onPageChange={setPage} onPerPageChange={setPerPage} />
          </>
        ) : (
          <>
            <TableCard>
              <table className="table-actions w-full text-sm">
                <thead>
                  <tr className={theadRowClass}>
                    <th className={thClass}>{t('User')}</th>
                    <th className={clsx(thClass, 'hidden sm:table-cell')}>{t('Email')}</th>
                    <th className={thClass}>{t('Role')}</th>
                    {isSuperAdmin && <th className={clsx(thClass, 'hidden md:table-cell')}>{t('Property')}</th>}
                    <th className={clsx(thClass, 'hidden lg:table-cell')}>{t('Joined')}</th>
                    <th className={thClass}>{t('Status')}</th>
                    <th className={clsx(thClass, 'text-right')}>{t('Action')}</th>
                  </tr>
                </thead>
                <tbody className={tbodyClass}>
                  {paginated.map((u) => (
                    <tr key={u.id} className={trClass}>
                      <td className={tdClass}>
                        <div className="flex items-center gap-2.5">
                          <div className={clsx('w-8 h-8 rounded-lg bg-gradient-to-br flex items-center justify-center flex-shrink-0 text-white font-bold text-xs', avatarColor(u.id))}>
                            {getInitials(u)}
                          </div>
                          <span className="font-semibold text-slate-800 whitespace-nowrap">{u.first_name} {u.last_name}</span>
                        </div>
                      </td>
                      <td className={clsx(tdClass, 'text-slate-500 text-xs hidden sm:table-cell')}>{u.email}</td>
                      <td className={tdClass}><RoleBadge role={u.role} custom={u.custom_role_name} /></td>
                      {isSuperAdmin && <td className={clsx(tdClass, 'text-xs text-slate-500 hidden md:table-cell')}>{u.property_name ?? '—'}</td>}
                      <td className={clsx(tdClass, 'text-xs text-slate-400 hidden lg:table-cell')}>{formatDate(u.date_joined)}</td>
                      <td className={tdClass}><StatusBadge u={u} /></td>
                      <td className={clsx(tdClass, 'text-right')}>
                        <div className="flex items-center justify-end gap-0.5">
                          <ViewBtn u={u} onView={(x) => { setPreview(null); setViewingUser(x); }} />
                          {mayManageRow(u) && <>
                            <EditBtn u={u} onEdit={openEdit} />
                            <BlockBtn u={u} onToggle={handleToggleActive} />
                            <DeleteBtn u={u} onDelete={setDeleteConfirm} />
                          </>}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableCard>
            <Pagination total={filtered.length} safePage={safePage} perPage={perPage} totalPages={totalPages} onPageChange={setPage} onPerPageChange={setPerPage} />
          </>
        )}

      </div>

      {/* Create / Edit slide-over */}
      <SlideOver
        open={editingId !== null}
        onClose={closePanel}
        icon={UserGroupIcon}
        title={editingId === 'new' ? t('Add New User') : t('Edit User')}
        subtitle={editingId === 'new' ? t('Fill in the details below') : t('Update user details')}
        onSubmit={handleSave}
        footer={<SlideOverActions onCancel={closePanel} saving={saving} saveLabel={editingId === 'new' ? t('Create User') : t('Save Changes')} />}
      >
        {formError && (
          <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700" role="alert">{formError}</p>
        )}
        <FormSection title={t('Personal Information')}>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={labelClass}>{t('First Name')}</label>
              <input {...f('first_name')} placeholder="Juma" className={inputClass} />
            </div>
            <div>
              <label className={labelClass}>{t('Last Name')}</label>
              <input {...f('last_name')} placeholder="Mushi" className={inputClass} />
            </div>
          </div>
          <div>
            <label className={labelClass}>{t('Email *')}</label>
            <input {...f('email')} required type="email" placeholder="john@hotel.com" className={inputClass} />
          </div>
          <div>
            <label className={labelClass}>{t('Phone')}</label>
            <input {...f('phone')} type="tel" placeholder="+255 712 345 678" className={inputClass} />
          </div>
        </FormSection>
        <FormSection title={t('Role & Access')}>
          <div>
            <label className={labelClass}>{t('Role *')}</label>
            <select {...f('role')} className={inputClass}>
              {editingUser && !assignableRoles.includes(editingUser.role) && (
                <option value={editingUser.role} disabled>{t('{role} (you cannot give this role)', { role: roleName(editingUser.role) })}</option>
              )}
              {assignableRoles.map((r) => (
                <option key={r} value={r}>{r === 'ADMIN' ? t('Owner (Admin) - whole property') : roleName(r)}</option>
              ))}
            </select>
            <p className="mt-1 text-[11px] text-slate-400">
              {isSuperAdmin ? t('Only roles you may give are listed.')
                : t('Only roles you may give are listed; owner (ADMIN) accounts are created by the system administrator.')}
            </p>
          </div>
          {canUseCustomRoles && form.role !== 'ADMIN' && (
            <div>
              <label className={labelClass}>{t('Custom role')}</label>
              <select value={String(form.custom_role)}
                onChange={(e) => setForm((prev) => ({ ...prev, custom_role: e.target.value ? Number(e.target.value) : '' }))}
                className={inputClass}>
                <option value="">{t('— None: the permissions of the role above —')}</option>
                {editingUser?.custom_role && !assignableCustomRoles.some((c) => c.id === editingUser.custom_role) && (
                  <option value={editingUser.custom_role} disabled>{editingUser.custom_role_name ?? t('Current custom role')}</option>
                )}
                {assignableCustomRoles.map((cr) => <option key={cr.id} value={cr.id}>{cr.name}</option>)}
              </select>
              <p className="mt-1 text-[11px] text-slate-400">{t('A custom role replaces the permissions of the role.')}</p>
            </div>
          )}
          {isSuperAdmin && (
            <div>
              <label className={labelClass}>{t('Property *')}</label>
              <select value={String(form.assigned_property)} required
                onChange={(e) => setForm((prev) => ({ ...prev, assigned_property: e.target.value ? Number(e.target.value) : '' }))}
                className={inputClass}>
                <option value="" disabled>{t('— Choose a property —')}</option>
                {form.assigned_property !== '' && !properties.some((p) => p.id === Number(form.assigned_property)) && (
                  <option value={form.assigned_property}>{editingUser?.property_name ?? actingProperty?.name ?? t('Property {id}', { id: form.assigned_property })}</option>
                )}
                {properties.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
              {editingUser && (editingUser.custom_role != null || form.custom_role !== '')
                && String(form.assigned_property) !== String(propertyIdOf(editingUser)) && (
                <p className="mt-1 text-[11px] text-amber-700">
                  {t('Custom roles belong to one property: moving this account removes its custom role.')}
                </p>
              )}
            </div>
          )}
          {(editingId === 'new' || hasProperty) && canManage && (
            <div className="rounded-xl border border-slate-100 bg-slate-50/60 p-3">
              <div className="flex items-center justify-between gap-2">
                <p className="text-sm font-medium text-slate-700">{t('What this person will be able to do')}</p>
                <button type="button" className="text-xs font-semibold text-brand-600 hover:text-brand-800"
                  onClick={() => loadPreview(editingUser, true)}>
                  {preview ? t('Refresh') : t('Show')}
                </button>
              </div>
              {preview && (
                <div className="mt-2 max-h-72 overflow-y-auto">
                  {preview.error && <p className="text-sm text-red-600">{preview.error}</p>}
                  {!preview.error && !preview.data && <p className="text-xs text-slate-400">{t('Loading…')}</p>}
                  {preview.data && (
                    form.role === 'ADMIN'
                      ? <p className="text-sm text-slate-600">{t('Everything of the property (owner).')}</p>
                      : <PermissionSummary catalogue={catalogue} codes={preview.data.permissions} />
                  )}
                </div>
              )}
            </div>
          )}
          <div className="flex items-center gap-2 pt-1">
            <input id="ua_active" type="checkbox" checked={!!form.is_active}
              onChange={(e) => setForm((prev) => ({ ...prev, is_active: e.target.checked }))}
              className="w-4 h-4 rounded border-gray-300 text-brand-600 focus:ring-brand-400" />
            <label htmlFor="ua_active" className="text-sm text-gray-700 font-medium select-none cursor-pointer">{t('Account is active')}</label>
          </div>
        </FormSection>
        <FormSection title={t('Password')}>
          <div>
            <label className={labelClass}>
              {editingId === 'new' ? t('Password *') : t('New Password (leave blank to keep current)')}
            </label>
            <input {...f('password')} type="password" required={editingId === 'new'} placeholder="••••••••" className={inputClass} />
          </div>
        </FormSection>
      </SlideOver>

      {/* View slide-over */}
      <SlideOver
        open={!!viewingUser}
        onClose={() => setViewingUser(null)}
        iconContent={viewingUser ? getInitials(viewingUser) : undefined}
        title={viewingUser ? `${viewingUser.first_name} ${viewingUser.last_name}` : ''}
        subtitle={viewingUser?.email}
        footer={viewingUser && <>
          {mayManageRow(viewingUser) && (
            <button onClick={() => { setViewingUser(null); openEdit(viewingUser); }}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-semibold text-brand-600 border border-brand-200 hover:bg-brand-50 transition-colors">
              <PencilSquareIcon className="w-4 h-4" /> {t('Edit')}
            </button>
          )}
          <button onClick={() => setViewingUser(null)} className="px-4 py-2 rounded-lg text-sm font-semibold text-gray-600 hover:bg-gray-100 transition-colors">
            {t('Close')}
          </button>
        </>}
      >
        {viewingUser && <>
          <div className="flex items-center gap-2 flex-wrap">
            <RoleBadge role={viewingUser.role} custom={viewingUser.custom_role_name} />
            <StatusBadge u={viewingUser} />
          </div>
          <DetailSection title={t('Account')} rows={[
            [t('Email'), viewingUser.email],
            [t('Phone'), viewingUser.phone],
            [t('Property'), viewingUser.property_name ?? '—'],
          ]} />
          <DetailSection title={t('Activity')} rows={[
            [t('Joined'), formatDate(viewingUser.date_joined)],
            [t('Last Login'), formatDate(viewingUser.last_login)],
          ]} />
          {canUseCustomRoles && canManage && (
            <section className="space-y-2">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">{t('Effective permissions')}</h3>
                <button type="button" className="text-xs font-semibold text-brand-600 hover:text-brand-800"
                  onClick={() => loadPreview(viewingUser, false)}>
                  {preview?.userId === viewingUser.id ? t('Refresh') : t('Show')}
                </button>
              </div>
              {preview?.userId === viewingUser.id && (
                <>
                  {preview.error && <p className="text-sm text-red-600">{preview.error}</p>}
                  {!preview.error && !preview.data && <p className="text-xs text-slate-400">{t('Loading…')}</p>}
                  {preview.data && <PermissionSummary catalogue={catalogue} codes={preview.data.permissions} />}
                </>
              )}
            </section>
          )}
        </>}
      </SlideOver>

      {/* Delete confirmation */}
      <ConfirmDialog
        open={!!deleteConfirm}
        title={t('Delete User')}
        message={tNodes('Delete {name}? This cannot be undone.', { name: <span className="font-semibold text-slate-700">{deleteConfirm?.email}</span> })}
        onConfirm={handleDelete}
        onCancel={() => setDeleteConfirm(null)}
      />
    </Layout>
  );
}
