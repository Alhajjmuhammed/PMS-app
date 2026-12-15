'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import Layout from '@/components/Layout';
import { formatMoney } from '@/lib/format';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { parseLocalDate, hotelTime } from '@/lib/dates';
import { format, subDays } from 'date-fns';
import clsx from 'clsx';
import { CurrencyDollarIcon, ArrowLeftIcon } from '@heroicons/react/24/outline';
import {
  PageHeader, StatGrid, StatCard, TableCard, LoadingState, EmptyState, Toast, btnPrimary, btnSecondary,
  thClass, theadRowClass, tbodyClass, trClass, tdClass, labelClass, inputClass,
} from '@/components/ui';

interface RevenueRow {
  date: string;
  room_revenue: number;
  fb_revenue: number;
  other_revenue: number;
  total: number;
}
interface RevenueTotals {
  room_revenue: number;
  fb_revenue: number;
  other_revenue: number;
  total: number;
  /** Charged by a connected restaurant; missing when there is nothing. */
  restaurant_charged?: number | string;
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
      showToast(apiErrorMessage(err, 'Failed to generate revenue report'), false);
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
          title="Revenue Report"
          subtitle="Daily revenue breakdown by category"
          crumbs={[{ label: 'Reports', href: '/reports' }]}
          actions={
            <button onClick={() => router.push('/reports')} className={btnSecondary}>
              <ArrowLeftIcon className="w-4 h-4" /> Back
            </button>
          }
        />

        <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-5">
          <div className="flex flex-wrap gap-3 items-end">
            <div>
              <label className={labelClass}>From</label>
              <input type="date" value={dates.start}
                onChange={e => setDates(d => ({ ...d, start: e.target.value }))}
                className={inputClass} />
            </div>
            <div>
              <label className={labelClass}>To</label>
              <input type="date" value={dates.end}
                onChange={e => setDates(d => ({ ...d, end: e.target.value }))}
                className={inputClass} />
            </div>
            <button onClick={generate} disabled={loading} className={btnPrimary}>
              {loading ? 'Loading…' : 'Generate Report'}
            </button>
          </div>
        </div>

        {rows.length > 0 && totals && (
          <StatGrid>
            <StatCard label="Total Revenue" value={formatMoney(totals.total)} tone="violet" />
            <StatCard label="Room Revenue" value={formatMoney(totals.room_revenue)} tone="brand" />
            <StatCard label="F&B Revenue" value={formatMoney(totals.fb_revenue)} tone="amber" />
            <StatCard label="Other Revenue" value={formatMoney(totals.other_revenue)} />
            {totals.restaurant_charged != null && (
              <StatCard label="Restaurant, charged to room" value={formatMoney(totals.restaurant_charged)} hint="Not part of the hotel's revenue" />
            )}
          </StatGrid>
        )}

        {rows.length > 0 && (
          <TableCard>
            <div className="px-5 py-4 border-b border-slate-100">
              <h2 className="font-semibold text-slate-800">Daily Breakdown</h2>
            </div>
            <table className="w-full text-sm">
              <thead>
                <tr className={theadRowClass}>
                  {['Date', 'Room Revenue', 'F&B Revenue', 'Other', 'Total'].map(h => (
                    <th key={h} className={thClass}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody className={tbodyClass}>
                {rows.map((r, i) => (
                  <tr key={i} className={trClass}>
                    <td className={clsx(tdClass, 'font-medium text-slate-700')}>{format(parseLocalDate(r.date), 'MMM d, yyyy')}</td>
                    <td className={clsx(tdClass, 'text-blue-600')}>{formatMoney(r.room_revenue)}</td>
                    <td className={clsx(tdClass, 'text-amber-600')}>{formatMoney(r.fb_revenue)}</td>
                    <td className={clsx(tdClass, 'text-slate-600')}>{formatMoney(r.other_revenue)}</td>
                    <td className={clsx(tdClass, 'font-bold text-violet-700')}>{formatMoney(r.total)}</td>
                  </tr>
                ))}
              </tbody>
              {rows.length > 0 && totals && (
                <tfoot>
                  <tr className="border-t-2 border-slate-200 bg-slate-50/60">
                    <td className={clsx(tdClass, 'font-bold text-slate-700')}>Totals</td>
                    <td className={clsx(tdClass, 'font-bold text-blue-600')}>{formatMoney(totals.room_revenue)}</td>
                    <td className={clsx(tdClass, 'font-bold text-amber-600')}>{formatMoney(totals.fb_revenue)}</td>
                    <td className={clsx(tdClass, 'font-bold text-slate-700')}>{formatMoney(totals.other_revenue)}</td>
                    <td className={clsx(tdClass, 'font-bold text-violet-700')}>{formatMoney(totals.total)}</td>
                  </tr>
                </tfoot>
              )}
            </table>
          </TableCard>
        )}

        {loading && rows.length === 0 && <LoadingState />}

        {!loading && rows.length === 0 && (
          <TableCard>
            <EmptyState
              icon={CurrencyDollarIcon}
              title={hasGenerated ? 'No revenue data for this period' : 'Select a date range and click Generate Report'}
            />
          </TableCard>
        )}

      </div>
    </Layout>
  );
}
