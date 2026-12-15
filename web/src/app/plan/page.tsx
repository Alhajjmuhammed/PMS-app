'use client';

/** Plan of the chosen property (system admin only): hotel only, or hotel and restaurant. */
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import clsx from 'clsx';
import { RectangleStackIcon } from '@heroicons/react/24/outline';
import Layout from '@/components/Layout';
import { ConfirmDialog, LoadingState, PageBody, PageHeader, Toast } from '@/components/ui';
import { apiErrorMessage } from '@/lib/apiErrors';
import { formatMoney } from '@/lib/format';
import { msg, t, tServer } from '@/lib/i18n';
import { PlanInfo, restaurantLink } from '@/lib/restaurantLink';
import { useAuth } from '@/contexts/AuthContext';

const ABOUT: Record<string, string> = {
  hotel_only: msg('Rooms, guests, bills and reports. No restaurant.'),
  all_in_one: msg('The hotel and a restaurant on the Easyfix restaurant system. Guests can charge meals to their room.'),
};

export default function PlanPage() {
  const { refreshUser } = useAuth();
  const [info, setInfo] = useState<PlanInfo | null>(null);
  const [error, setError] = useState('');
  const [asking, setAsking] = useState<{ plan: string; message: string } | null>(null);
  const [saving, setSaving] = useState(false);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);

  const load = useCallback(async () => {
    try {
      setInfo(await restaurantLink.plan());
    } catch (err) {
      setError(apiErrorMessage(err, t('Could not load the plan.')));
    }
  }, []);
  useEffect(() => { load(); }, [load]);

  const choose = async (plan: string, confirm = false) => {
    setSaving(true);
    setError('');
    try {
      setInfo(await restaurantLink.savePlan(plan, confirm));
      setAsking(null);
      setToast({ msg: t('Plan saved'), ok: true });
      setTimeout(() => setToast(null), 3500);
      refreshUser();
    } catch (err: any) {
      const data = err?.response?.data;
      if (data?.code === 'CONFIRM') setAsking({ plan, message: (data.reasons ?? [data.error]).map(tServer).join(' ') });
      else {
        setAsking(null);
        setError(apiErrorMessage(err, t('The plan was not saved.')));
        if (data?.small_pos) setInfo((i) => i && { ...i, small_pos: data.small_pos });
      }
    } finally {
      setSaving(false);
    }
  };

  const small = info?.small_pos;
  return (
    <Layout title={t('Plan')}>
      <PageBody>
        <Toast toast={toast} />
        <PageHeader icon={RectangleStackIcon} title={t('Plan')} subtitle={info ? t('What {hotel} uses', { hotel: info.property.name }) : t('What the hotel uses')} />
        {error && <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
        {!info && !error && <LoadingState />}
        {info && small && <>
          {!info.plan && (
            <p className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
              {t('No plan is chosen yet. Nothing has changed for this hotel. Choosing a plan hides the small restaurant part of this system (menu POS).')}
            </p>
          )}
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {info.plans.map((p) => {
              const current = p.value === info.plan;
              return (
                <button key={p.value} type="button" disabled={saving || current} aria-pressed={current}
                  onClick={() => choose(p.value)}
                  className={clsx('rounded-2xl border bg-white p-5 text-left transition-colors',
                    current ? 'border-brand-500 ring-2 ring-brand-100' : 'border-slate-200 hover:border-brand-300')}>
                  <span className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-800">{tServer(p.label)}</span>
                    {current && <span className="rounded-full bg-brand-100 px-2 py-0.5 text-xs font-bold text-brand-700">{t('Current plan')}</span>}
                  </span>
                  <span className="mt-1 block text-sm text-slate-500">{t(ABOUT[p.value] ?? '')}</span>
                </button>
              );
            })}
          </div>
          {info.plan === 'all_in_one' && (
            <p className="text-sm text-slate-600">
              {info.connected ? t('Connected restaurants: {count}.', { count: info.connected }) : t('No restaurant is connected yet.')}{' '}
              <Link href="/restaurant" className="font-semibold text-brand-600 hover:underline">{t('Open room charges')}</Link>
            </p>
          )}
          {small.on && (small.orders > 0 || small.open_count > 0) && (
            <section className="rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
              <p className="font-semibold">{t('This hotel uses the small restaurant part of this system')}</p>
              <p className="mt-1">
                {t('Orders in it: {count}. Choosing a plan hides it; nothing is deleted.', { count: small.orders })}
                {small.open_count > 0 && ` ${t('Still open: {count}. They must be paid or put on the bill first:', { count: small.open_count })}`}
              </p>
              {small.open_orders.length > 0 && (
                <ul className="mt-2 space-y-1">
                  {small.open_orders.map((o) => (
                    <li key={o.id} className="flex justify-between gap-3">
                      <span className="break-all">{o.order_number}{o.room && ` · ${t('Room {number}', { number: o.room })}`}</span>
                      <span className="whitespace-nowrap font-medium">{formatMoney(o.total)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}
        </>}
      </PageBody>
      <ConfirmDialog open={!!asking} title={t('Change the plan?')} message={asking?.message} confirmLabel={t('Change plan')} danger={false}
        busy={saving} onCancel={() => setAsking(null)} onConfirm={() => asking && choose(asking.plan, true)} />
    </Layout>
  );
}
