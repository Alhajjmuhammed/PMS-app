'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import Layout from '@/components/Layout';
import { formatMoney } from '@/lib/format';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { parseLocalDate, hotelTime, showDate } from '@/lib/dates';
import { format, subDays } from 'date-fns';
import clsx from 'clsx';
import { CurrencyDollarIcon, ArrowLeftIcon } from '@heroicons/react/24/outline';
import {
  PageHeader, StatGrid, StatCard, TableCard, LoadingState, EmptyState, Toast, btnPrimary, btnSecondary,
  thClass, theadRowClass, tbodyClass, trClass, tdClass, labelClass, inputClass,
} from '@/components/ui';
import { RestaurantCard, RestaurantFigures, receivedNote } from '@/components/billing/RestaurantFigures';
import { t } from '@/lib/i18n';

interface RevenueRow {
  date: string;
  room_revenue: number;
  fb_revenue: number;
  other_revenue: number;
  total: number;
  money_received: number;
}
interface RevenueTotals extends RestaurantFigures {
  room_revenue: number;
  fb_revenue: number;
  other_revenue: number;
  total: number;
  money_received: number;
}

export default function RevenueReportPage() {
  const router = useRouter();
  const [loading, setLoading] = useState(false);
  const [hasGenerated, setHasGenerated] = useState(false);
  const [rows, setRows] = useState<RevenueRow[]>([]);
  const [totals, setTotals] = useState<RevenueTotals | null>(null);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);
  const [dates, setDates] = useState({
    start: format(subDays(hotelTime(), 30), 'yyyy-MM-dd'),
    end: format(hotelTime(), 'yyyy-MM-dd'),
  });

  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  };

  const generate = async () => {
    setLoading(true);
    try {
      const resp = await api.get('/api/v1/reports/revenue/', {
        params: { start: dates.start, end: dates.end },
      });
      setRows(resp.data.data ?? []);
      setTotals(resp.data.totals ?? null);
    } catch (err) {
      showToast(apiErrorMessage(err, t('Failed to generate revenue report')), false);
    } finally {
      setLoading(false);
      setHasGenerated(true);
    }
  };

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">

        <Toast toast={toast} />

        <PageHeader
          icon={CurrencyDollarIcon}
          title={t('Revenue Report')}
          subtitle={t('Daily revenue breakdown by category')}
          crumbs={[{ label: t('Reports'), href: '/reports' }]}
          actions={
            <button onClick={() => router.push('/reports')} className={btnSecondary}>
              <ArrowLeftIcon className="w-4 h-4" /> {t('Back')}
            </button>
          }
        />

        <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-5">
          <div className="flex flex-wrap gap-3 items-end">
            <div>
              <label className={labelClass}>{t('From')}</label>
              <input type="date" value={dates.start}
                onChange={e => setDates(d => ({ ...d, start: e.target.value }))}
                className={inputClass} />
            </div>
            <div>
              <label className={labelClass}>{t('To')}</label>
              <input type="date" value={dates.end}
                onChange={e => setDates(d => ({ ...d, end: e.target.value }))}
                className={inputClass} />
            </div>
            <button onClick={generate} disabled={loading} className={btnPrimary}>
              {loading ? t('Loading…') : t('Generate Report')}
            </button>
          </div>
        </div>

        {rows.length > 0 && totals && (
          <StatGrid>
            <StatCard label={t('Total Revenue')} value={formatMoney(totals.total)} tone="violet" />
            <StatCard label={t('Room Revenue')} value={formatMoney(totals.room_revenue)} tone="brand" />
            <StatCard label={t('F&B Revenue')} value={formatMoney(totals.fb_revenue)} tone="amber" />
            <StatCard label={t('Other Revenue')} value={formatMoney(totals.other_revenue)} />
            <RestaurantCard figures={totals} />
          </StatGrid>
        )}

        {rows.length > 0 && (
          <TableCard>
            <div className="px-5 py-4 border-b border-slate-100">
              <h2 className="font-semibold text-slate-800">{t('Daily Breakdown')}</h2>
            </div>
            <table className="w-full text-sm">
              <thead>
                <tr className={theadRowClass}>
                  {[t('Date'), t('Room Revenue'), t('F&B Revenue'), t('Other'), t('Total Revenue'), t('Money received')].map(h => (
                    <th key={h} className={thClass}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody className={tbodyClass}>
                {rows.map((r, i) => (
                  <tr key={i} className={trClass}>
                    <td className={clsx(tdClass, 'font-medium text-slate-700')}>{showDate(parseLocalDate(r.date))}</td>
                    <td className={clsx(tdClass, 'text-blue-600')}>{formatMoney(r.room_revenue)}</td>
                    <td className={clsx(tdClass, 'text-amber-600')}>{formatMoney(r.fb_revenue)}</td>
                    <td className={clsx(tdClass, 'text-slate-600')}>{formatMoney(r.other_revenue)}</td>
                    <td className={clsx(tdClass, 'font-bold text-violet-700')}>{formatMoney(r.total)}</td>
                    <td className={clsx(tdClass, 'text-emerald-700')}>{formatMoney(r.money_received)}</td>
                  </tr>
                ))}
              </tbody>
              {rows.length > 0 && totals && (
                <tfoot>
                  <tr className="border-t-2 border-slate-200 bg-slate-50/60">
                    <td className={clsx(tdClass, 'font-bold text-slate-700')}>{t('Totals')}</td>
                    <td className={clsx(tdClass, 'font-bold text-blue-600')}>{formatMoney(totals.room_revenue)}</td>
                    <td className={clsx(tdClass, 'font-bold text-amber-600')}>{formatMoney(totals.fb_revenue)}</td>
                    <td className={clsx(tdClass, 'font-bold text-slate-700')}>{formatMoney(totals.other_revenue)}</td>
                    <td className={clsx(tdClass, 'font-bold text-violet-700')}>{formatMoney(totals.total)}</td>
                    <td className={clsx(tdClass, 'font-bold text-emerald-700')}>{formatMoney(totals.money_received)}</td>
                  </tr>
                </tfoot>
              )}
            </table>
            {receivedNote(totals) && <p className="px-5 py-3 text-xs text-slate-500">{t('Money received')}: {receivedNote(totals)}</p>}
          </TableCard>
        )}

        {loading && rows.length === 0 && <LoadingState />}

        {!loading && rows.length === 0 && (
          <TableCard>
            <EmptyState
              icon={CurrencyDollarIcon}
              title={hasGenerated ? t('No revenue data for this period') : t('Select a date range and click Generate Report')}
            />
          </TableCard>
        )}

      </div>
    </Layout>
  );
}
