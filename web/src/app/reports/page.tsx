'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import Layout from '@/components/Layout';
import api from '@/lib/api';
import { useAuth } from '@/contexts/AuthContext';
import { apiErrorMessage } from '@/lib/apiErrors';
import { moneyOrDash, numberOrDash } from '@/lib/format';
import { isRouteAllowed } from '@/lib/routes';
import { format, subDays } from 'date-fns';
import clsx from 'clsx';
import {
  ChartBarIcon, CurrencyDollarIcon, UsersIcon, BuildingOfficeIcon, TableCellsIcon,
} from '@heroicons/react/24/outline';
import ReceivedByCurrency from '@/components/billing/ReceivedByCurrency';
import { RestaurantCard, receivedHint, receivedNote } from '@/components/billing/RestaurantFigures';
import { PageHeader, StatGrid, StatCard, LoadingState, Toast, inputClass } from '@/components/ui';
import { hotelTime, parseLocalDate, showDate } from '@/lib/dates';
import { t } from '@/lib/i18n';
import { useLatest } from '@/lib/useLatest';

export default function ReportsPage() {
  const router = useRouter();
  const { user, permissions, can } = useAuth();
  const financial = can('reports.financial');
  const [summary, setSummary] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);
  const [dateRange, setDateRange] = useState({
    start: format(subDays(hotelTime(), 30), 'yyyy-MM-dd'),
    end: format(hotelTime(), 'yyyy-MM-dd'),
  });

  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  };

  useEffect(() => { load(); }, [dateRange]);

  const asking = useLatest();
  const load = async () => {
    const current = asking();
    try {
      setLoading(true);
      const resp = await api.get('/api/v1/reports/summary/', {
        params: { start: dateRange.start, end: dateRange.end },
      });
      if (current()) setSummary(resp.data);
    } catch (err) {
      if (!current()) return;
      setSummary(null);   // not the numbers of other dates
      showToast(apiErrorMessage(err, t('Failed to load summary')), false);
    } finally {
      if (current()) setLoading(false);
    }
  };

  const today = summary?.today ?? {};
  const period = summary?.period ?? {};

  const reportLinks = [
    { href: '/reports/revenue',   icon: CurrencyDollarIcon,   label: t('Revenue Report'),   desc: t('Daily revenue by category'), color: 'bg-violet-100 text-violet-600' },
    { href: '/reports/occupancy', icon: BuildingOfficeIcon,    label: t('Occupancy Report'), desc: t('Room occupancy & ADR trends'), color: 'bg-blue-100 text-blue-600' },
    { href: '/reports/guests',    icon: UsersIcon,             label: t('Guest Analytics'),  desc: t('Guest behaviour & demographics'), color: 'bg-emerald-100 text-emerald-600' },
    { href: '/reports/export',    icon: TableCellsIcon,        label: t('Export Center'),    desc: t('Download report data as CSV files'), color: 'bg-amber-100 text-amber-700' },
  ].filter((l) => isRouteAllowed(l.href, user, permissions));

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">

        <Toast toast={toast} />

        <PageHeader
          icon={ChartBarIcon}
          title={t('Reports & Analytics')}
          subtitle={t('Overview for selected period')}
          actions={<>
            <div className="flex items-center gap-2">
              <label className="text-sm text-slate-500 font-medium">{t('From')}</label>
              <input type="date" value={dateRange.start}
                onChange={e => setDateRange(d => ({ ...d, start: e.target.value }))}
                className={inputClass} />
            </div>
            <div className="flex items-center gap-2">
              <label className="text-sm text-slate-500 font-medium">{t('To')}</label>
              <input type="date" value={dateRange.end}
                onChange={e => setDateRange(d => ({ ...d, end: e.target.value }))}
                className={inputClass} />
            </div>
          </>}
        />

        {loading ? (
          <LoadingState />
        ) : (
          <>
            {/* Today snapshot */}
            <section>
              <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-3">{t('Today — {date}', { date: showDate(hotelTime()) })}</p>
              <StatGrid>
                <StatCard label={t('Total Rooms')} value={today.total_rooms ?? '—'} />
                <StatCard label={t('Occupied')} value={today.occupied ?? '—'} tone="brand" />
                <StatCard label={t('Available')} value={today.available ?? '—'} tone="green" />
                <StatCard label={t('Occupancy')} value={numberOrDash(today.occupancy_percent, 1, '%')} tone="violet" />
                <StatCard label={t('Arrivals')} value={today.arrivals ?? 0} tone="amber" />
                <StatCard label={t('Departures')} value={today.departures ?? 0} tone="red" />
                {financial && <StatCard label={t("Today's Rev")} value={moneyOrDash(today.revenue)} hint={receivedHint(moneyOrDash(today.money_received), today)} tone="violet" />}
              </StatGrid>
            </section>

            {/* Period summary */}
            <section>
              <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-3">
                {t('Period — {start} → {end}', { start: showDate(parseLocalDate(period.start)), end: showDate(parseLocalDate(period.end)) })}
              </p>
              <p className="text-xs text-slate-500 -mt-2 mb-3">{t('Revenue and occupancy count only the days closed by the night audit.')}</p>
              <StatGrid>
                {financial && <>
                  <StatCard label={t('Total Revenue')} value={moneyOrDash(period.total_revenue)} tone="violet" />
                  <StatCard label={t('Room Revenue')} value={moneyOrDash(period.room_revenue)} tone="brand" />
                  <StatCard label={t('F&B Revenue')} value={moneyOrDash(period.fb_revenue)} tone="amber" />
                  <StatCard label={t('Other Revenue')} value={moneyOrDash(period.other_revenue)} />
                  <RestaurantCard figures={period} />
                  <StatCard label={t('Money received')} value={moneyOrDash(period.money_received)} hint={receivedNote(period)} tone="green" />
                </>}
                <StatCard label={t('Reservations')} value={period.total_reservations ?? 0} tone="green" />
                <StatCard label={t('Avg Occupancy')} value={numberOrDash(period.avg_occupancy, 1, '%')} tone="violet" />
                {financial && <StatCard label={t('Avg ADR')} value={moneyOrDash(period.avg_adr)} tone="brand" />}
              </StatGrid>
            </section>

            {financial && <ReceivedByCurrency rows={period.received_by_currency} note={receivedNote(period)} />}

            {/* Report links */}
            {reportLinks.length > 0 && <section>
              <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-3">{t('Detailed Reports')}</p>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                {reportLinks.map(({ href, icon: Icon, label, desc, color }) => (
                  <button key={href} onClick={() => router.push(href)}
                    className="bg-white rounded-2xl border border-slate-100 shadow-sm p-5 text-left hover:shadow-md hover:border-slate-200 transition-all group">
                    <div className={clsx('w-10 h-10 rounded-xl flex items-center justify-center mb-3', color)}>
                      <Icon className="w-5 h-5" />
                    </div>
                    <p className="font-semibold text-slate-800 group-hover:text-brand-700">{label}</p>
                    <p className="text-slate-400 text-xs mt-1">{desc}</p>
                  </button>
                ))}
              </div>
            </section>}
          </>
        )}

      </div>
    </Layout>
  );
}
