'use client';

/**
 * Modules (system admin only): switch whole modules on or off for the chosen
 * property. A switched-off module is taken away from everybody there, the
 * hotel owner included. Core modules cannot be switched off.
 */
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import clsx from 'clsx';
import { Squares2X2Icon } from '@heroicons/react/24/outline';
import Layout from '@/components/Layout';
import { PageHeader, PageBody, LoadingState, Toast, btnPrimary, btnSecondary } from '@/components/ui';
import { apiErrorMessage } from '@/lib/apiErrors';
import { ModuleInfo, permissionsApi, useCatalogue } from '@/lib/permissionsApi';
import { useUnsaved } from '@/lib/unsaved';
import { sameSet } from '@/lib/roleGrid';
import { useAuth } from '@/contexts/AuthContext';
import { t } from '@/lib/i18n';
import { tNodes } from '@/lib/i18nNodes';

export default function ModulesPage() {
  const { refreshUser } = useAuth();
  const { catalogue } = useCatalogue();
  const [info, setInfo] = useState<ModuleInfo | null>(null);
  const [off, setOff] = useState<Set<string>>(new Set());
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);

  const load = useCallback(async () => {
    setError('');
    try {
      const data = await permissionsApi.modules();
      setInfo(data);
      setOff(new Set(data.disabled_modules));
    } catch (err) {
      setError(apiErrorMessage(err, t('Could not load the modules.')));
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const dirty = !!info && !sameSet(info.disabled_modules, off);
  useUnsaved(dirty);
  const describe = (code: string) => catalogue?.modules.find((m) => m.code === code)?.description ?? '';

  const save = async () => {
    setSaving(true);
    try {
      const data = await permissionsApi.saveModules(Array.from(off).sort());
      setInfo(data);
      setOff(new Set(data.disabled_modules));
      setToast({ msg: t('Modules saved'), ok: true });
      refreshUser();
    } catch (err) {
      setToast({ msg: apiErrorMessage(err, t('Could not save the modules.')), ok: false });
    } finally {
      setSaving(false);
      setTimeout(() => setToast(null), 3500);
    }
  };

  return (
    <Layout title={t('Modules')}>
      <PageBody>
        <Toast toast={toast} />
        <PageHeader
          icon={Squares2X2Icon}
          title={t('Modules')}
          subtitle={info ? tNodes('Parts of the system switched on for {name}', { name: <strong>{info.property.name}</strong> }) : t('Parts of the system per property')}
          actions={info ? (
            <>
              <button type="button" className={btnSecondary} disabled={!dirty || saving}
                onClick={() => setOff(new Set(info.disabled_modules))}>{t('Discard')}</button>
              <button type="button" className={btnPrimary} disabled={!dirty || saving} onClick={save}>
                {saving ? t('Saving...') : t('Save')}
              </button>
            </>
          ) : undefined}
        />
        <p className="text-sm text-slate-500">
          {t('A module that is off disappears for everybody at this property, the hotel owner included, and its permissions cannot be given to any role. Data is kept; switching the module on again brings it back.')}
        </p>
        {error && <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
        {!info && !error && <LoadingState />}
        {info && (
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
            {info.modules.map((m) => {
              const enabled = !off.has(m.code);
              return (
                <label
                  key={m.code}
                  className={clsx(
                    'flex items-start gap-3 rounded-2xl border bg-white p-4',
                    m.switchable ? 'cursor-pointer hover:border-brand-200' : 'cursor-not-allowed opacity-75',
                    enabled ? 'border-slate-100' : 'border-red-100 bg-red-50/40',
                  )}
                  title={m.switchable || m.off_by_plan ? undefined : t('This module is needed to run the property and cannot be switched off.')}
                >
                  <input
                    type="checkbox"
                    className="mt-1 h-4 w-4 rounded border-slate-300 text-brand-600 focus:ring-brand-400"
                    checked={enabled}
                    disabled={!m.switchable}
                    onChange={(e) => {
                      const next = new Set(off);
                      if (e.target.checked) next.delete(m.code);
                      else next.add(m.code);
                      setOff(next);
                    }}
                  />
                  <span className="min-w-0">
                    <span className="flex items-center gap-2">
                      <span className="text-sm font-semibold text-slate-800">{t(m.label)}</span>
                      <span className={clsx('rounded-full px-2 py-0.5 text-[10px] font-bold',
                        enabled ? 'bg-emerald-100 text-emerald-700' : 'bg-red-100 text-red-700')}>
                        {enabled ? t('On') : t('Off')}
                      </span>
                      {!m.switchable && !m.off_by_plan && <span className="text-[10px] font-semibold text-slate-400">{t('always on')}</span>}
                    </span>
                    <span className="mt-0.5 block text-xs text-slate-500">{t(describe(m.code))}</span>
                    {m.off_by_plan && (
                      <span className="mt-0.5 block text-xs text-slate-500">
                        {t('The plan of this hotel does not use it.')}{' '}
                        <Link href="/plan" className="font-semibold text-brand-600 hover:underline">{t('Open plan')}</Link>
                      </span>
                    )}
                  </span>
                </label>
              );
            })}
          </div>
        )}
      </PageBody>
    </Layout>
  );
}
