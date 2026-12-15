'use client';

/**
 * System admin: choose the property to work on. The choice is kept in this
 * browser and sent as X-Property-Id on every request.
 */
import { useEffect, useState } from 'react';
import clsx from 'clsx';
import { BuildingOffice2Icon } from '@heroicons/react/24/outline';
import api from '@/lib/api';
import { useAuth } from '@/contexts/AuthContext';
import { t } from '@/lib/i18n';

interface PropertyOption {
  id: number;
  name: string;
  code?: string;
  is_active?: boolean;
}

export function usePropertyOptions(enabled: boolean) {
  const [options, setOptions] = useState<PropertyOption[] | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    // Without X-Property-Id the system admin sees every property.
    api.get<any>('/api/v1/properties/', { headers: { 'X-Property-Id': '' } })
      .then((res) => {
        if (cancelled) return;
        const list = Array.isArray(res.data) ? res.data : (res.data?.results ?? []);
        setOptions(list.map((p: any) => ({ id: p.id, name: p.name, code: p.code, is_active: p.is_active })));
      })
      .catch(() => { if (!cancelled) setError(t('Could not load the properties.')); });
    return () => { cancelled = true; };
  }, [enabled]);
  return { options, error };
}

/** Compact select for the top bar. */
export function PropertySwitcher({ className }: { className?: string }) {
  const { isSystemAdmin, actingProperty, setActingProperty } = useAuth();
  const { options } = usePropertyOptions(isSystemAdmin);
  if (!isSystemAdmin) return null;
  return (
    <label className={clsx('flex items-center gap-2 text-sm', className)} title={t('Property you are working on')}>
      <BuildingOffice2Icon className="h-5 w-5 flex-shrink-0 text-brand-600" />
      <select
        aria-label={t('Active property')}
        className="max-w-[16rem] rounded-lg border border-slate-200 bg-white py-1.5 pl-2 pr-7 text-sm text-slate-700 focus:border-brand-500 focus:outline-none"
        value={actingProperty?.id ?? ''}
        onChange={(e) => {
          const id = Number(e.target.value);
          const p = options?.find((o) => o.id === id);
          setActingProperty(p ? { id: p.id, name: p.name } : null);
        }}
      >
        <option value="">{t('All properties (none chosen)')}</option>
        {actingProperty && !options?.some((o) => o.id === actingProperty.id) && (
          <option value={actingProperty.id}>{actingProperty.name}</option>
        )}
        {(options ?? []).map((p) => (
          <option key={p.id} value={p.id}>
            {p.name}{p.is_active === false ? ` (${t('inactive')})` : ''}
          </option>
        ))}
      </select>
    </label>
  );
}

/** Full-page prompt shown on hotel pages while no property is chosen. */
export function PickPropertyPrompt() {
  const { setActingProperty } = useAuth();
  const { options, error } = usePropertyOptions(true);
  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center gap-5 p-8 text-center">
      <div className="flex h-20 w-20 items-center justify-center rounded-3xl bg-brand-50">
        <BuildingOffice2Icon className="h-10 w-10 text-brand-500" />
      </div>
      <div className="max-w-md">
        <h2 className="text-xl font-bold text-slate-800">{t('Choose a property')}</h2>
        <p className="mt-1 text-sm text-slate-500">
          {t('This page shows the data of one hotel. Choose the property you want to work on; you can change it any time at the top of the page.')}
        </p>
      </div>
      {error && <p className="text-sm text-red-600">{error}</p>}
      {options === null && !error && <p className="text-sm text-slate-400">{t('Loading properties…')}</p>}
      {options && options.length === 0 && <p className="text-sm text-slate-500">{t('There are no properties yet.')}</p>}
      {options && options.length > 0 && (
        <div className="grid w-full max-w-xl grid-cols-1 gap-2 sm:grid-cols-2">
          {options.map((p) => (
            <button
              key={p.id}
              type="button"
              onClick={() => setActingProperty({ id: p.id, name: p.name })}
              className="rounded-xl border border-slate-200 bg-white px-4 py-3 text-left text-sm hover:border-brand-400 hover:bg-brand-50"
            >
              <span className="block font-semibold text-slate-800">{p.name}</span>
              <span className="block text-xs text-slate-500">
                {p.code ?? ''}{p.is_active === false ? ` · ${t('inactive')}` : ''}
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
