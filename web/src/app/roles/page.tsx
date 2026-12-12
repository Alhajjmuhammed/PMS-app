'use client';

/**
 * Roles & Permissions (permission roles.manage): what each built-in role may do
 * at this property, and custom roles. API: lib/permissionsApi.ts. The server
 * re-checks every change (nobody gives more than he has).
 */
import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import clsx from 'clsx';
import {
  ShieldCheckIcon, PlusIcon, TrashIcon, ArrowPathIcon, UserGroupIcon, SparklesIcon,
} from '@heroicons/react/24/outline';
import Layout from '@/components/Layout';
import { PermissionGrid, PermissionSummary } from '@/components/PermissionGrid';
import {
  PageHeader, PageBody, Tabs, LoadingState, EmptyState, ConfirmDialog, Toast,
  btnPrimary, btnSecondary, labelClass, inputClass,
} from '@/components/ui';
import { useAuth } from '@/contexts/AuthContext';
import { apiErrorMessage } from '@/lib/apiErrors';
import { MANAGER_PERMS, moduleOf } from '@/lib/permissions';
import { CustomRole, RoleSet, RoleSetList, permissionsApi, useCatalogue } from '@/lib/permissionsApi';
import { EditorContext, diff, sameSet, withImplied } from '@/lib/roleGrid';

type TabKey = 'builtin' | 'custom';

interface Draft {
  id: number | null;
  name: string;
  description: string;
  base_role: string;
  permissions: Set<string>;
  editable: boolean;
}

export default function RolesPage() {
  const { user, permissions, isSystemAdmin, refreshUser } = useAuth();
  const { catalogue, error: catalogueError } = useCatalogue();
  const [tab, setTab] = useState<TabKey>('builtin');
  const [roleList, setRoleList] = useState<RoleSetList | null>(null);
  const [customRoles, setCustomRoles] = useState<CustomRole[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [selectedRole, setSelectedRole] = useState<string>('');
  const [roleDraft, setRoleDraft] = useState<Set<string>>(new Set());
  const [draft, setDraft] = useState<Draft | null>(null);
  const [saving, setSaving] = useState(false);
  const [confirm, setConfirm] = useState<null | { kind: 'reset' | 'delete'; label: string }>(null);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);

  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  };

  const load = useCallback(async () => {
    setLoadError('');
    try {
      const [rl, cr] = await Promise.all([permissionsApi.roles(), permissionsApi.customRoles()]);
      setRoleList(rl);
      setCustomRoles(cr);
      setSelectedRole((prev) => prev || rl.roles[0]?.role || '');
    } catch (err) {
      setLoadError(apiErrorMessage(err, 'Could not load the roles.'));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const ctx: EditorContext = useMemo(() => ({
    fullEditor: isSystemAdmin || !!user?.is_property_admin,
    editorPermissions: permissions,
    disabledModules: new Set(roleList?.disabled_modules ?? []),
  }), [isSystemAdmin, user?.is_property_admin, permissions, roleList?.disabled_modules]);

  const current: RoleSet | undefined = roleList?.roles.find((r) => r.role === selectedRole);

  // A role chosen (or reloaded): start the draft from its saved permissions.
  useEffect(() => {
    if (current) setRoleDraft(new Set(current.permissions));
  }, [current]);

  const roleChanges = current ? diff(current.permissions, roleDraft) : { added: [], removed: [] };
  const roleDirty = roleChanges.added.length + roleChanges.removed.length > 0;

  const saveRole = async () => {
    if (!current) return;
    setSaving(true);
    try {
      await permissionsApi.saveRole(current.role, Array.from(roleDraft).sort());
      showToast(`${current.label}: permissions saved`);
      await load();
      refreshUser();
    } catch (err) {
      showToast(apiErrorMessage(err, 'Could not save the permissions.'), false);
    } finally {
      setSaving(false);
    }
  };

  const resetRole = async () => {
    if (!current) return;
    setConfirm(null);
    setSaving(true);
    try {
      await permissionsApi.resetRole(current.role);
      showToast(`${current.label}: back to the default permissions`);
      await load();
      refreshUser();
    } catch (err) {
      showToast(apiErrorMessage(err, 'Could not reset the role.'), false);
    } finally {
      setSaving(false);
    }
  };

  /* ── custom roles ── */
  const baseRoles = catalogue?.roles ?? roleList?.roles.map((r) => ({ code: r.role, label: r.label })) ?? [];
  const roleLabel = (code: string) => baseRoles.find((r) => r.code === code)?.label ?? code;

  const newCustom = () => {
    setDraft({
      id: null, name: '', description: '', base_role: roleList?.roles[0]?.role ?? 'FRONT_DESK',
      permissions: new Set(), editable: true,
    });
  };

  const editCustom = (cr: CustomRole) => {
    setDraft({
      id: cr.id, name: cr.name, description: cr.description ?? '', base_role: cr.base_role,
      permissions: new Set(cr.permissions), editable: cr.editable !== false,
    });
  };

  const copyFromBase = () => {
    if (!draft) return;
    const base = roleList?.roles.find((r) => r.role === draft.base_role);
    if (!base) return;
    // Only what the property has and (for delegates) what the editor may give.
    const allowed = base.permissions.filter((c) => {
      if (ctx.disabledModules.has(moduleOf(c))) return false;
      return ctx.fullEditor || (permissions.has(c) && !MANAGER_PERMS.includes(c));
    });
    setDraft({ ...draft, permissions: withImplied(allowed, catalogue?.implies ?? {}) });
  };

  const saveCustom = async () => {
    if (!draft) return;
    if (!draft.name.trim()) {
      showToast('Give the role a name.', false);
      return;
    }
    setSaving(true);
    const payload = {
      name: draft.name.trim(), description: draft.description, base_role: draft.base_role,
      permissions: Array.from(draft.permissions).sort(),
    };
    try {
      if (draft.id === null) await permissionsApi.createCustomRole(payload);
      else await permissionsApi.updateCustomRole(draft.id, payload);
      showToast(`Role "${payload.name}" saved`);
      setDraft(null);
      await load();
      refreshUser();
    } catch (err) {
      showToast(apiErrorMessage(err, 'Could not save the role.'), false);
    } finally {
      setSaving(false);
    }
  };

  const deleteCustom = async () => {
    if (!draft?.id) return;
    setConfirm(null);
    setSaving(true);
    try {
      await permissionsApi.deleteCustomRole(draft.id);
      showToast(`Role "${draft.name}" deleted`);
      setDraft(null);
      await load();
    } catch (err) {
      showToast(apiErrorMessage(err, 'Could not delete the role.'), false);
    } finally {
      setSaving(false);
    }
  };

  const draftOriginal = draft?.id ? customRoles.find((c) => c.id === draft.id) : undefined;
  const draftDirty = !!draft && (!draftOriginal
    || draft.name !== draftOriginal.name
    || (draft.description ?? '') !== (draftOriginal.description ?? '')
    || draft.base_role !== draftOriginal.base_role
    || !sameSet(draft.permissions, draftOriginal.permissions));

  const errorText = loadError || (catalogueError ? apiErrorMessage(catalogueError, 'Could not load the permission list.') : '');

  return (
    <Layout title="Roles & Permissions">
      <PageBody>
        <Toast toast={toast} />
        <PageHeader
          icon={ShieldCheckIcon}
          title="Roles & Permissions"
          subtitle={roleList ? <>What each role may do at <strong>{roleList.property.name}</strong></> : 'What each role may do'}
          actions={tab === 'custom' && !draft ? (
            <button type="button" className={btnPrimary} onClick={newCustom}>
              <PlusIcon className="h-4 w-4" /> New custom role
            </button>
          ) : undefined}
        />

        <Tabs<TabKey>
          active={tab}
          onChange={(k) => { setTab(k); setDraft(null); }}
          tabs={[
            { key: 'builtin', label: 'Built-in roles', icon: ShieldCheckIcon, count: roleList?.roles.length },
            { key: 'custom', label: 'Custom roles', icon: SparklesIcon, count: customRoles.length },
          ]}
        />

        {errorText && <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{errorText}</p>}
        {!ctx.fullEditor && (
          <p className="rounded-lg bg-sky-50 px-3 py-2 text-sm text-sky-800">
            You can give or take away only the permissions you have yourself, and only the hotel owner can change
            roles that manage staff. Locked boxes show why when you point at them.
          </p>
        )}
        {roleList && roleList.disabled_modules.length > 0 && (
          <p className="text-xs text-slate-500">
            Switched off for this property by the system administrator: {roleList.disabled_modules.join(', ')}.
          </p>
        )}

        {(loading || !catalogue) && !errorText ? <LoadingState /> : null}

        {catalogue && roleList && tab === 'builtin' && (
          <div className="grid grid-cols-1 gap-5 xl:grid-cols-[16rem_1fr]">
            <div className="space-y-2">
              <div className="rounded-2xl border border-slate-100 bg-white p-4">
                <p className="text-sm font-semibold text-slate-800">Owner (Admin)</p>
                <p className="mt-0.5 text-xs text-slate-500">
                  Always has every permission of the property (except switched-off modules). Cannot be changed.
                </p>
              </div>
              {roleList.roles.map((r) => (
                <button
                  key={r.role}
                  type="button"
                  onClick={() => setSelectedRole(r.role)}
                  className={clsx(
                    'w-full rounded-2xl border p-4 text-left transition-colors',
                    r.role === selectedRole ? 'border-brand-300 bg-brand-50' : 'border-slate-100 bg-white hover:border-brand-200',
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-semibold text-slate-800">{r.label}</span>
                    <span className={clsx('rounded-full px-2 py-0.5 text-[10px] font-bold',
                      r.is_default ? 'bg-slate-100 text-slate-500' : 'bg-amber-100 text-amber-700')}>
                      {r.is_default ? 'Default' : 'Changed'}
                    </span>
                  </div>
                  <p className="mt-0.5 text-xs text-slate-500">
                    {r.users} user{r.users === 1 ? '' : 's'} · {r.effective_permissions.length} permissions
                  </p>
                </button>
              ))}
            </div>

            {current && (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="text-lg font-bold text-slate-900">{current.label}</h2>
                    <p className="text-xs text-slate-500">
                      {current.editable === false
                        ? 'You cannot change this role (it is your own, or it manages staff).'
                        : 'Tick what this role may do. Read only = only the "View" box of a module.'}
                    </p>
                  </div>
                  {current.editable !== false && (
                    <div className="flex flex-wrap gap-2">
                      {!current.is_default && (
                        <button type="button" className={btnSecondary} disabled={saving}
                          onClick={() => setConfirm({ kind: 'reset', label: current.label })}>
                          <ArrowPathIcon className="h-4 w-4" /> Reset to defaults
                        </button>
                      )}
                      <button type="button" className={btnSecondary} disabled={!roleDirty || saving}
                        onClick={() => setRoleDraft(new Set(current.permissions))}>
                        Discard
                      </button>
                      <button type="button" className={btnPrimary} disabled={!roleDirty || saving} onClick={saveRole}>
                        {saving ? 'Saving…' : `Save${roleDirty ? ` (+${roleChanges.added.length} / -${roleChanges.removed.length})` : ''}`}
                      </button>
                    </div>
                  )}
                </div>
                <PermissionGrid
                  catalogue={catalogue}
                  selected={roleDraft}
                  onChange={setRoleDraft}
                  ctx={ctx}
                  readOnly={current.editable === false}
                />
              </div>
            )}
          </div>
        )}

        {catalogue && roleList && tab === 'custom' && !draft && (
          customRoles.length === 0 ? (
            <EmptyState
              icon={SparklesIcon}
              title="No custom roles yet"
              text="A custom role is a named set of permissions you give to some staff instead of their role's permissions."
              action={<button type="button" className={btnPrimary} onClick={newCustom}><PlusIcon className="h-4 w-4" /> New custom role</button>}
            />
          ) : (
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
              {customRoles.map((cr) => (
                <button key={cr.id} type="button" onClick={() => editCustom(cr)}
                  className="rounded-2xl border border-slate-100 bg-white p-4 text-left hover:border-brand-200">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-800">{cr.name}</span>
                    <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-bold text-slate-600">
                      based on {roleLabel(cr.base_role)}
                    </span>
                  </div>
                  {cr.description && <p className="mt-1 text-xs text-slate-500">{cr.description}</p>}
                  <p className="mt-2 flex items-center gap-1.5 text-xs text-slate-500">
                    <UserGroupIcon className="h-4 w-4" />
                    {cr.users.length} user{cr.users.length === 1 ? '' : 's'} · {cr.effective_permissions.length} permissions
                  </p>
                </button>
              ))}
            </div>
          )
        )}

        {catalogue && roleList && tab === 'custom' && draft && (
          <div className="space-y-4">
            <div className="grid grid-cols-1 gap-3 rounded-2xl border border-slate-100 bg-white p-4 md:grid-cols-3">
              <div>
                <label className={labelClass} htmlFor="cr_name">Name *</label>
                <input id="cr_name" className={inputClass} value={draft.name} maxLength={100} disabled={!draft.editable}
                  onChange={(e) => setDraft({ ...draft, name: e.target.value })} placeholder="e.g. Night receptionist" />
              </div>
              <div>
                <label className={labelClass} htmlFor="cr_base">Based on role</label>
                <select id="cr_base" className={inputClass} value={draft.base_role} disabled={!draft.editable}
                  onChange={(e) => setDraft({ ...draft, base_role: e.target.value })}>
                  {baseRoles.map((r) => <option key={r.code} value={r.code}>{r.label}</option>)}
                </select>
                <p className="mt-1 text-[11px] text-slate-400">Decides the dashboard and labels; the permissions are the ones ticked below.</p>
              </div>
              <div>
                <label className={labelClass} htmlFor="cr_desc">Description</label>
                <input id="cr_desc" className={inputClass} value={draft.description} maxLength={255} disabled={!draft.editable}
                  onChange={(e) => setDraft({ ...draft, description: e.target.value })} />
              </div>
            </div>

            {draftOriginal && draftOriginal.users.length > 0 && (
              <p className="text-xs text-slate-500">
                Given to: {draftOriginal.users.map((u) => u.name || u.email).join(', ')} ·{' '}
                <Link href="/users" className="text-brand-600 hover:underline">change on the Users page</Link>
              </p>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs text-slate-500">
                {draft.editable ? 'Tick what people with this role may do.' : 'You cannot change this role.'}
              </p>
              <div className="flex flex-wrap gap-2">
                {draft.editable && (
                  <button type="button" className={btnSecondary} onClick={copyFromBase}>
                    Copy from {roleLabel(draft.base_role)}
                  </button>
                )}
                {draft.editable && draft.id !== null && (
                  <button type="button" className={clsx(btnSecondary, 'text-red-600')} disabled={saving}
                    onClick={() => setConfirm({ kind: 'delete', label: draft.name })}>
                    <TrashIcon className="h-4 w-4" /> Delete
                  </button>
                )}
                <button type="button" className={btnSecondary} onClick={() => setDraft(null)}>
                  {draft.editable ? 'Cancel' : 'Back'}
                </button>
                {draft.editable && (
                  <button type="button" className={btnPrimary} disabled={saving || !draftDirty} onClick={saveCustom}>
                    {saving ? 'Saving…' : draft.id === null ? 'Create role' : 'Save'}
                  </button>
                )}
              </div>
            </div>

            <PermissionGrid
              catalogue={catalogue}
              selected={draft.permissions}
              onChange={(next) => setDraft({ ...draft, permissions: next })}
              ctx={ctx}
              readOnly={!draft.editable}
            />

            <div className="rounded-2xl border border-slate-100 bg-white p-4">
              <p className="mb-2 text-sm font-semibold text-slate-700">Summary</p>
              <PermissionSummary catalogue={catalogue} codes={draft.permissions} emptyText="Nothing ticked yet." />
            </div>
          </div>
        )}
      </PageBody>

      <ConfirmDialog
        open={!!confirm}
        title={confirm?.kind === 'reset' ? 'Reset to defaults' : 'Delete custom role'}
        confirmLabel={confirm?.kind === 'reset' ? 'Reset' : 'Delete'}
        danger={confirm?.kind === 'delete'}
        busy={saving}
        message={confirm?.kind === 'reset'
          ? <>Give <strong>{confirm.label}</strong> the standard permissions again? Your changes to this role are lost.</>
          : <>Delete <strong>{confirm?.label}</strong>? People who have it go back to the permissions of their role.</>}
        onConfirm={confirm?.kind === 'reset' ? resetRole : deleteCustom}
        onCancel={() => setConfirm(null)}
      />
    </Layout>
  );
}
