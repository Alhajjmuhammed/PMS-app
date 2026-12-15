'use client';

/**
 * Permission grid: one row per module, one checkbox per action of the module.
 * Locked checkboxes (module switched off, or not the editor's to give) are
 * disabled with the reason as tooltip. Logic: lib/roleGrid.ts.
 */
import { useState } from 'react';
import clsx from 'clsx';
import { LockClosedIcon } from '@heroicons/react/24/outline';
import {
  Catalogue, EditorContext, lockReason, moduleLevel, setModule, togglePermission, viewCodes,
} from '@/lib/roleGrid';
import { msg, t } from '@/lib/i18n';

const LEVEL_LABEL = { none: msg('No access'), view: msg('Read only'), some: msg('Partial'), all: msg('Full') };
const LEVEL_CLASS = {
  none: 'bg-slate-100 text-slate-500',
  view: 'bg-sky-100 text-sky-700',
  some: 'bg-amber-100 text-amber-700',
  all: 'bg-emerald-100 text-emerald-700',
} as const;

export function PermissionGrid({
  catalogue, selected, onChange, ctx, readOnly = false,
}: {
  catalogue: Catalogue;
  selected: Set<string>;
  onChange: (next: Set<string>) => void;
  ctx: EditorContext;
  readOnly?: boolean;
}) {
  const [message, setMessage] = useState('');
  const labels = new Map(catalogue.permissions.map((p) => [p.code, p]));

  const toggle = (code: string, on: boolean) => {
    const r = togglePermission(selected, code, on, catalogue, ctx);
    if (r.ok) {
      setMessage('');
      onChange(r.selected);
    } else {
      setMessage(r.reason);
    }
  };

  const readOnlyModule = (mod: Catalogue['modules'][number]) => {
    // Remove everything of the module, then add its view permission(s).
    let next = setModule(selected, mod, false, catalogue, ctx);
    for (const c of viewCodes(mod)) {
      const r = togglePermission(next, c, true, catalogue, ctx);
      if (r.ok) next = r.selected;
    }
    onChange(next);
  };

  return (
    <div className="space-y-2">
      {message && (
        <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800" role="alert">{message}</p>
      )}
      <div className="divide-y divide-slate-100 overflow-hidden rounded-2xl border border-slate-100 bg-white">
        {catalogue.modules.map((mod) => {
          const off = ctx.disabledModules.has(mod.code);
          const level = moduleLevel(selected, mod);
          return (
            <div key={mod.code} className={clsx('grid grid-cols-1 gap-3 px-4 py-3 lg:grid-cols-[14rem_1fr]', off && 'bg-slate-50 opacity-70')}>
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="text-sm font-semibold text-slate-800">{t(mod.label)}</p>
                  {off
                    ? <span className="rounded-full bg-slate-200 px-2 py-0.5 text-[10px] font-bold text-slate-600">{t('Module off')}</span>
                    : <span className={clsx('rounded-full px-2 py-0.5 text-[10px] font-bold', LEVEL_CLASS[level])}>{t(LEVEL_LABEL[level])}</span>}
                </div>
                <p className="mt-0.5 text-xs text-slate-400">{t(mod.description)}</p>
                {!readOnly && !off && (
                  <div className="mt-1.5 flex gap-2 text-[11px] font-semibold">
                    <button type="button" className="text-slate-500 hover:text-slate-800"
                      onClick={() => onChange(setModule(selected, mod, false, catalogue, ctx))}>{t('None')}</button>
                    {viewCodes(mod).length > 0 && (
                      <button type="button" className="text-sky-600 hover:text-sky-800" onClick={() => readOnlyModule(mod)}>{t('Read only')}</button>
                    )}
                    <button type="button" className="text-emerald-600 hover:text-emerald-800"
                      onClick={() => onChange(setModule(selected, mod, true, catalogue, ctx))}>{t('All')}</button>
                  </div>
                )}
              </div>
              <div className="flex flex-wrap gap-x-4 gap-y-2">
                {mod.permissions.map((code) => {
                  const p = labels.get(code);
                  const reason = lockReason(code, ctx);
                  const disabled = readOnly || !!reason;
                  return (
                    <label
                      key={code}
                      title={reason ?? t(p?.description ?? code)}
                      className={clsx(
                        'flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs',
                        selected.has(code) ? 'border-brand-200 bg-brand-50 text-brand-800' : 'border-slate-200 text-slate-600',
                        disabled ? 'cursor-not-allowed opacity-70' : 'cursor-pointer hover:border-brand-300',
                      )}
                    >
                      <input
                        type="checkbox"
                        className="h-3.5 w-3.5 rounded border-slate-300 text-brand-600 focus:ring-brand-400"
                        checked={selected.has(code)}
                        disabled={disabled}
                        onChange={(e) => toggle(code, e.target.checked)}
                        data-code={code}
                      />
                      <span>{t(p?.label ?? code)}</span>
                      {reason && !readOnly && <LockClosedIcon className="h-3 w-3 text-slate-400" aria-label={t('locked')} />}
                    </label>
                  );
                })}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

/** Read-only list of permissions grouped by module, with labels. */
export function PermissionSummary({
  catalogue, codes, emptyText = t('No permissions.'),
}: {
  catalogue: Catalogue | null;
  codes: Iterable<string>;
  emptyText?: string;
}) {
  const have = new Set(codes);
  if (have.size === 0) return <p className="text-sm text-slate-500">{emptyText}</p>;
  if (!catalogue) {
    return <p className="text-xs text-slate-500">{Array.from(have).sort().join(', ')}</p>;
  }
  const labels = new Map(catalogue.permissions.map((p) => [p.code, p.label]));
  return (
    <div className="space-y-2">
      {catalogue.modules.map((mod) => {
        const mine = mod.permissions.filter((c) => have.has(c));
        if (mine.length === 0) return null;
        return (
          <div key={mod.code}>
            <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">{t(mod.label)}</p>
            <div className="mt-1 flex flex-wrap gap-1.5">
              {mine.map((c) => (
                <span key={c} className="rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-700" title={c}>
                  {t(labels.get(c) ?? c)}
                </span>
              ))}
            </div>
          </div>
        );
      })}
    </div>
  );
}
